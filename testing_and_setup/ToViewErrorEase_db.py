import sqlite3

conn = sqlite3.connect('errorease.db')
cursor = conn.cursor()

# --- ORIGINAL TABLES ---
print("\n========== ORIGINAL SOLUTIONS TABLE ==========")
cursor.execute("SELECT * FROM SOLUTIONS")
rows = cursor.fetchall()
for row in rows:
    print(f"Error Code: {row[1]} | Summary: {row[2]} | Solution: {row[3]} | Upvotes: {row[4]} | Downvotes: {row[5]}")
    print("-" * 50)

print("\n========== ORIGINAL ERRORS TABLE ==========")
cursor.execute("SELECT * FROM ERRORS")
errors = cursor.fetchall()
for row in errors:
    print(f"Error Code: {row[0]} | Name: {row[1]} | Desc: {row[2]}")
    print("-" * 50)


conn.close()