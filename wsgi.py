from flask import Flask, render_template, request, redirect, url_for, jsonify, session
import sqlite3
import re

from Groq_AI import create_ai_solutions
from UpvotesDownvotes import (
    increment_upvotes, increment_downvotes,
    decrement_upvotes, decrement_downvotes,
    get_upvotes, get_downvotes, cumulative_upvotes
)

app = Flask(__name__)
# Required so Flask can remember each user's vote (sessions)
app.secret_key = 'super_secret_error_ease_key'

def format_steps(steps):
    if not steps:
        return []

    steps = steps.strip()

    # Remove an initial number if present (e.g. "1")
    steps = re.sub(r'^\d+[.)]?\s*', '', steps)

    # Split by semicolons or numbered steps
    parts = re.split(r';|\s+\d+[.)]\s*', steps)

    # Clean and return individual steps
    formatted_steps = [
        step.strip(" \n\t;.")
        for step in parts
        if step.strip(" \n\t;.")
    ]

    return formatted_steps

@app.route("/")
def search():
    return render_template("search.html")


@app.route("/search", methods=["GET", "POST"])
def handle_search():
    if request.method == "POST":
        error_code = request.form.get("error_code", "").strip()
        ids_str = ""
        new_id = None
    else:
        error_code = request.args.get("code", "").strip()
        ids_str = request.args.get("ids", "")
        new_id = request.args.get("new_id", None)

    # Normalize error code
    if error_code and not error_code.lower().startswith('0x'):
        if all(c in "0123456789abcdefABCDEF" for c in error_code):
            error_code = "0x" + error_code

    # Check basic input format
    if not error_code.lower().startswith("0x") or not error_code[2:] or not all(c in "0123456789abcdefABCDEF" for c in error_code[2:]):
        return render_template("no-solution.html")

    conn = sqlite3.connect('errorease.db')
    cursor = conn.cursor()
    cursor.execute('PRAGMA foreign_keys = ON')

    # Fetch all solutions for this error code FIRST
    cursor.execute("""
        SELECT ERRORS.ErrorName, ERRORS.ErrorCode, ERRORS.ErrorDescription,
               SOLUTIONS.PlainEnglishSummary, SOLUTIONS.StepByStepFix,
               SOLUTIONS.SolutionID, SOLUTIONS.Upvotes, SOLUTIONS.Downvotes
        FROM SOLUTIONS
        JOIN ERRORS ON SOLUTIONS.ErrorCode = ERRORS.ErrorCode
        WHERE SOLUTIONS.ErrorCode = ?
    """, (error_code,))

    results = cursor.fetchall()

    # ==========================================
    # IF NO SOLUTIONS EXIST, ASK GROQ AI
    # ==========================================
    if not results:

        print(f"No solutions found for {error_code}. Asking Groq AI...")
        successful_inserts = 0
        target_solutions = 3

        attempts = 0
        max_attempts = 5

        try:
            # Keep asking AI until 3 solutions are successfully inserted
            while successful_inserts < target_solutions and attempts < max_attempts:

                attempts += 1

                print(f"\nGenerating solution attempt {attempts}...")
                print(f"Successfully generated: {successful_inserts}/{target_solutions}")

                result = create_ai_solutions(cursor, error_code)

                if result:
                    successful_inserts += 1
                    print(f"SUCCESS! {successful_inserts}/3 solutions generated.")
                else:
                    print("AI failed to generate a valid new solution. Retrying...")

            # Check how many solutions actually exist
            cursor.execute("""
                SELECT COUNT(*)
                FROM SOLUTIONS
                WHERE ErrorCode = ?
            """, (error_code,))

            solution_count = cursor.fetchone()[0]

            # Only save if all 3 were successfully inserted
            if successful_inserts == 3 and solution_count >= 3:
                conn.commit()
                print(f"Successfully generated 3 solutions for {error_code}!")

            else:
                conn.rollback()
                conn.close()

                print(f"Failed to generate 3 solutions after {attempts} attempts.")

                return render_template("no-solution.html")

        except Exception as e:
            conn.rollback()
            conn.close()

            print(f"Groq AI error: {e}")

            return render_template("no-solution.html")

        # Retrieve the newly generated solutions
        cursor.execute("""
            SELECT ERRORS.ErrorName, ERRORS.ErrorCode, ERRORS.ErrorDescription,
                   SOLUTIONS.PlainEnglishSummary, SOLUTIONS.StepByStepFix,
                   SOLUTIONS.SolutionID, SOLUTIONS.Upvotes, SOLUTIONS.Downvotes
            FROM SOLUTIONS
            JOIN ERRORS ON SOLUTIONS.ErrorCode = ERRORS.ErrorCode
            WHERE SOLUTIONS.ErrorCode = ?
        """, (error_code,))

        results = cursor.fetchall()

        if not results:
            conn.close()
            return render_template("no-solution.html")

    # ==========================================
    # EXISTING FUNCTIONALITY BELOW
    # ==========================================

    # Retrieve cumulative scores from the database
    solution_scores = {}

    for solution in results:
        solution_id = solution[5]
        score = cumulative_upvotes(cursor, solution_id)
        solution_scores[solution_id] = score

    conn.close()

    # Determine which solutions to display
    shown_ids = [int(x) for x in ids_str.split(',') if x]

    # Only show 3 solutions initially, or the specific ones clicked
    if not shown_ids:
        visible_solutions = results[:3]
    else:
        visible_solutions = [s for s in results if s[5] in shown_ids]

    # Create ID string for HTML
    current_ids_str = ",".join([str(s[5]) for s in visible_solutions])

    # Pass data to list.html
    return render_template(
        "list.html",
        error_code=error_code,
        description=results[0][2],
        solutions=visible_solutions,
        ids=current_ids_str,
        solution_scores=solution_scores,
        new_id=new_id
    )

@app.route("/no-solution")
def no_solution():
    return render_template("no-solution.html")

@app.route("/solutions")
def solutions():
    return render_template("list.html")

@app.route("/solution/<int:item_id>")
def solution(item_id):
    # Clear the vote memory for this solution so the user can vote again
    session.pop(f'vote_{item_id}', None)

    # FIX 3: Ask the database directly for this specific solution (No global variable needed!)
    conn = sqlite3.connect('errorease.db')
    cursor = conn.cursor()
    cursor.execute("""
        SELECT ERRORS.ErrorName, ERRORS.ErrorCode, ERRORS.ErrorDescription,
               SOLUTIONS.PlainEnglishSummary, SOLUTIONS.StepByStepFix,
               SOLUTIONS.SolutionID, SOLUTIONS.Upvotes, SOLUTIONS.Downvotes
        FROM SOLUTIONS
        JOIN ERRORS ON SOLUTIONS.ErrorCode = ERRORS.ErrorCode
        WHERE SOLUTIONS.SolutionID = ?
    """, (item_id,))
    
    found_solution = cursor.fetchone()
    conn.close()

    if not found_solution:
        return render_template("solution-empty.html")
    else:
        formatted_steps = format_steps(found_solution[4])
        ids_str = request.args.get("ids", "")

        return render_template(
            "solution-valid.html",
            error_name=found_solution[0],
            error_code=found_solution[1],
            description=found_solution[2], 
            solution=found_solution[3], 
            steps=formatted_steps, 
            solution_id=found_solution[5], 
            upvotes=found_solution[6], 
            downvotes=found_solution[7],
            ids=ids_str
        )

# --- UPDATED VOTING LOGIC (no refresh + vote switching) ---
@app.route("/upvote/<int:solution_id>")
def upvote(solution_id):
    conn = sqlite3.connect('errorease.db')
    cursor = conn.cursor()

    previous_vote = session.get(f'vote_{solution_id}')

    if previous_vote == 'up':
        pass # Already upvoted, do nothing
    elif previous_vote == 'down':
        decrement_downvotes(cursor, solution_id)
        increment_upvotes(cursor, solution_id)
        session[f'vote_{solution_id}'] = 'up'
    else:
        increment_upvotes(cursor, solution_id)
        session[f'vote_{solution_id}'] = 'up'

    new_up = get_upvotes(cursor, solution_id)
    new_down = get_downvotes(cursor, solution_id)
    conn.close()

    return jsonify({'upvotes': new_up, 'downvotes': new_down})

@app.route("/downvote/<int:solution_id>")
def downvote(solution_id):
    conn = sqlite3.connect('errorease.db')
    cursor = conn.cursor()

    previous_vote = session.get(f'vote_{solution_id}')

    if previous_vote == 'down':
        pass # Already downvoted, do nothing
    elif previous_vote == 'up':
        decrement_upvotes(cursor, solution_id)
        increment_downvotes(cursor, solution_id)
        session[f'vote_{solution_id}'] = 'down'
    else:
        increment_downvotes(cursor, solution_id)
        session[f'vote_{solution_id}'] = 'down'

    new_up = get_upvotes(cursor, solution_id)
    new_down = get_downvotes(cursor, solution_id)
    conn.close()

    return jsonify({'upvotes': new_up, 'downvotes': new_down})

@app.route("/more-solutions/<error_code>")
def more_solutions(error_code):
    ids_str = request.args.get("ids", "")
    shown_ids = [int(x) for x in ids_str.split(',') if x]

    conn = sqlite3.connect('errorease.db')
    cursor = conn.cursor()
    cursor.execute('PRAGMA foreign_keys = ON')
    
    cursor.execute("SELECT SolutionID FROM SOLUTIONS WHERE ErrorCode = ?", (error_code,))
    all_db_ids = [row[0] for row in cursor.fetchall()]
    unused_ids = [id for id in all_db_ids if id not in shown_ids]

    new_id = None

    if unused_ids:
        new_id = unused_ids[0]
        print(f"Found existing unused solution {new_id} for {error_code}.")
    else:
        print(f"No unused solutions in DB for {error_code}. Asking AI...")
        create_ai_solutions(cursor, error_code)
        conn.commit()
        
        cursor.execute("SELECT SolutionID FROM SOLUTIONS WHERE ErrorCode = ? ORDER BY SolutionID DESC LIMIT 1", (error_code,))
        new_row = cursor.fetchone()
        if new_row:
            new_id = new_row[0]

    conn.close()

    if new_id:
        new_ids_list = shown_ids + [new_id]
        new_ids_str = ",".join(map(str, new_ids_list))
        return redirect(url_for("handle_search", code=error_code, ids=new_ids_str, new_id=new_id))
    else:
        return redirect(url_for("handle_search", code=error_code, ids=ids_str))

if __name__ == "__main__":
    app.run(debug=True)