from flask import Flask, render_template, request, redirect, url_for
import sqlite3

from Groq_AI import create_ai_solutions
from UpvotesDownvotes import increment_upvotes, increment_downvotes

app = Flask(__name__)

# Used to keep track of solutions to make displaying details a bit easier
current_solutions = []

@app.route("/")
def search():
    return render_template("search.html")

@app.route("/search", methods=["GET", "POST"])
def handle_search():
    if request.method == "POST":
        error_code = request.form.get("error_code", "").strip()
        ids_str = "" # Initial search has no shown IDs
    else:
        error_code = request.args.get("code", "").strip()
        ids_str = request.args.get("ids", "")

    if error_code and not error_code.lower().startswith('0x'):
        if all(c in "0123456789abcdefABCDEF" for c in error_code):
            error_code = "0x" + error_code

    conn = sqlite3.connect('errorease.db')
    cursor = conn.cursor()
    cursor.execute('PRAGMA foreign_keys = ON')

    # Fetch ALL solutions for this error code from the database
    cursor.execute("""
        SELECT ERRORS.ErrorName, ERRORS.ErrorDescription, SOLUTIONS.PlainEnglishSummary, SOLUTIONS.StepByStepFix, SOLUTIONS.SolutionID, SOLUTIONS.Upvotes, SOLUTIONS.Downvotes
        FROM SOLUTIONS
        JOIN ERRORS ON SOLUTIONS.ErrorCode = ERRORS.ErrorCode
        WHERE SOLUTIONS.ErrorCode = ?
    """, (error_code,))
    results = cursor.fetchall()
    conn.close()

    if not results:
        return render_template("no-solution.html")

    # Store all results globally so "View Details" works for any of them
    global current_solutions
    current_solutions = results

    # Determine which solutions to actually display on the page
    shown_ids = [int(x) for x in ids_str.split(',') if x]
    
    if not shown_ids:
        # Initial search: Only show the first 3
        visible_solutions = results[:3]
    else:
        # Subsequent searches: Only show the specific IDs requested
        visible_solutions = [s for s in results if s[4] in shown_ids]

    # Create the ID string to pass to the HTML
    current_ids_str = ",".join([str(s[4]) for s in visible_solutions])

    return render_template("list.html", error_code=error_code, solutions=visible_solutions, ids=current_ids_str)

@app.route("/no-solution")
def no_solution():
    return render_template("no-solution.html")

@app.route("/solutions")
def solutions():
    return render_template("list.html")

@app.route("/solution/<int:item_id>")
def solution(item_id):
    found_solutions = [s for s in current_solutions if s[4] == item_id]
    
    if not found_solutions:
        return render_template("solution-empty.html")
    else:
        solution = found_solutions[0]
        return render_template(
            "solution-valid.html", 
            error_code=solution[0], 
            description=solution[1], 
            solution=solution[2], 
            steps=solution[3], 
            solution_id=solution[4], 
            upvotes=solution[5], 
            downvotes=solution[6]
        )

@app.route("/upvote/<int:solution_id>")
def upvote(solution_id):
    code = request.args.get("code", "")
    conn = sqlite3.connect('errorease.db')
    cursor = conn.cursor()
    increment_upvotes(cursor, solution_id)
    conn.close()
    return redirect(url_for("handle_search", code=code))

@app.route("/downvote/<int:solution_id>")
def downvote(solution_id):
    code = request.args.get("code", "")
    conn = sqlite3.connect('errorease.db')
    cursor = conn.cursor()
    increment_downvotes(cursor, solution_id)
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