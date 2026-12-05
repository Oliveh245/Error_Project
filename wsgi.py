from flask import Flask, render_template, request, redirect, url_for
import sqlite3

from Groq_AI import create_ai_solutions
from UpvotesDownvotes import increment_upvotes, increment_downvotes, get_upvotes, get_downvotes, cumulative_upvotes

app = Flask(__name__)

import re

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

# Used to keep track of solutions to make displaying details a bit easier
current_solutions = []

@app.route("/")
def search():
    return render_template("search.html")

import sys
@app.route("/search", methods=["GET", "POST"])
def handle_search():
    if request.method == "POST":
        error_code = request.form.get("error_code", "").strip()
        ids_str = ""
    else:
        error_code = request.args.get("code", "").strip()
        ids_str = request.args.get("ids", "")
    if error_code and not error_code.lower().startswith('0x'):
        if all(c in "0123456789abcdefABCDEF" for c in error_code):
            error_code = "0x" + error_code

    conn = sqlite3.connect('errorease.db')
    cursor = conn.cursor()
    cursor.execute('PRAGMA foreign_keys = ON')

    # Fetch all solutions for this error code
    cursor.execute("""
        SELECT ERRORS.ErrorName,
               ERRORS.ErrorCode,
               ERRORS.ErrorDescription,
               SOLUTIONS.PlainEnglishSummary,
               SOLUTIONS.StepByStepFix,
               SOLUTIONS.SolutionID,
               SOLUTIONS.Upvotes,
               SOLUTIONS.Downvotes
        FROM SOLUTIONS
        JOIN ERRORS ON SOLUTIONS.ErrorCode = ERRORS.ErrorCode
        WHERE SOLUTIONS.ErrorCode = ?
    """, (error_code,))

    results = cursor.fetchall()

    if not results:
        conn.close()
        return render_template("no-solution.html")

    # Retrieve cumulative scores from the database
    solution_scores = {}

    for solution in results:
        solution_id = solution[5]

        score = cumulative_upvotes(cursor, solution_id)

        solution_scores[solution_id] = score

    conn.close()

    # Store all results globally so View Details works
    global current_solutions
    current_solutions = results

    # Determine which solutions to display
    shown_ids = [int(x) for x in ids_str.split(',') if x]

    visible_solutions = results

    # Create ID string for HTML
    current_ids_str = ",".join(
        [str(s[5]) for s in visible_solutions]
    )

    return render_template(
        "list.html",
        error_code=error_code,
        description=results[0][2],
        solutions=visible_solutions,
        ids=current_ids_str,
        solution_scores=solution_scores
    )

@app.route("/no-solution")
def no_solution():
    return render_template("no-solution.html")

@app.route("/solutions")
def solutions():
    return render_template("list.html")

@app.route("/solution/<int:item_id>")
def solution(item_id):
    found_solutions = [s for s in current_solutions if s[5] == item_id]

    if not found_solutions:
        return render_template("solution-empty.html")
    else:
        solution = found_solutions[0]
        # Format the steps into a separate list
        formatted_steps = format_steps(solution[4])

        return render_template(
            "solution-valid.html",
            error_name=solution[0],
            error_code=solution[1],
            description=solution[2], 
            solution=solution[3], 
            steps=formatted_steps, 
            solution_id=solution[5], 
            upvotes=solution[6], 
            downvotes=solution[7] 
            )

@app.route("/upvote/<int:solution_id>")
def upvote(solution_id):
    code = request.args.get("code", "")
    conn = sqlite3.connect('errorease.db')
    cursor = conn.cursor()
    increment_upvotes(cursor, solution_id)
    conn.commit()
    conn.close()
    return redirect(url_for("handle_search", code=code))

@app.route("/downvote/<int:solution_id>")
def downvote(solution_id):
    code = request.args.get("code", "")
    conn = sqlite3.connect('errorease.db')
    cursor = conn.cursor()
    increment_downvotes(cursor, solution_id)
    conn.commit()
    conn.close()
    return redirect(url_for("handle_search", code=code))

@app.route("/more-solutions/<error_code>")
def more_solutions(error_code):
    ids_str = request.args.get("ids", "")
    shown_ids = [int(x) for x in ids_str.split(',') if x]

    conn = sqlite3.connect('errorease.db')
    cursor = conn.cursor()
    cursor.execute('PRAGMA foreign_keys = ON')
    
    # 1. Check if there are any existing solutions in the DB that we haven't shown yet
    cursor.execute("SELECT SolutionID FROM SOLUTIONS WHERE ErrorCode = ?", (error_code,))
    all_db_ids = [row[0] for row in cursor.fetchall()]
    unused_ids = [id for id in all_db_ids if id not in shown_ids]

    new_id = None

    if unused_ids:
        # We found an existing solution in the database! Use it.
        new_id = unused_ids[0]
        print(f"Found existing unused solution {new_id} for {error_code}.")
    else:
        # No unused solutions in DB. Ask the AI to generate a new one.
        print(f"No unused solutions in DB for {error_code}. Asking AI...")
        create_ai_solutions(cursor, error_code)
        conn.commit()
        
        # Get the ID of the newly generated solution
        cursor.execute("SELECT SolutionID FROM SOLUTIONS WHERE ErrorCode = ? ORDER BY SolutionID DESC LIMIT 1", (error_code,))
        new_row = cursor.fetchone()
        if new_row:
            new_id = new_row[0]

    conn.close()

    # Redirect back to the search page with the updated list of IDs
    if new_id:
        new_ids_list = shown_ids + [new_id]
        new_ids_str = ",".join(map(str, new_ids_list))
        return redirect(url_for("handle_search", code=error_code, ids=new_ids_str, new_id=new_id))
    else:
        # If AI failed to generate, just go back with the same IDs
        return redirect(url_for("handle_search", code=error_code, ids=ids_str))

if __name__ == "__main__":
    app.run(debug=True)