import os
from flask import Flask, render_template, request, redirect, session, abort
from functools import wraps
import oracledb # <-- changed from cx_Oracle

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'your_secret_key_here')

def get_db_connection():
    return oracledb.connect(
        user=os.environ['DB_USER'],
        password=os.environ['DB_PASSWORD'],
        host=os.environ['DB_HOST'],
        port=int(os.environ['DB_PORT']),
        service_name=os.environ['DB_SERVICE']
    )
    
def role_required(roles):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not session.get("logged_in"):
                return redirect("/login")
            if session.get("role") not in roles:
                abort(403) # 403 Forbidden
            return f(*args, **kwargs)
        return decorated_function
    return decorator



@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]

        conn = get_db_connection()
        cur = conn.cursor()
        # oracledb also uses :1 bind var
        cur.execute("SELECT user_id, full_name, email, username, role, password FROM users WHERE username = :1", [username])
        user = cur.fetchone()
        cur.close()
        conn.close()

        if user and user[5] == password: # password is at index 5, correct
            session["logged_in"] = True # <- ADD THIS LINE
            session["user_id"] = user[0]
            session["full_name"] = user[1]
            session["username"] = user[3]
            session["role"] = user[4] # role is at index 4, correct
            return redirect("/dashboard")
        else:
            return render_template("login.html", error="Invalid username or password")

    return render_template("login.html")
@app.route("/logout")
def logout():

    session.clear()

    return redirect("/login")
@app.route("/")
def root():

    if not session.get("logged_in"):
        return redirect("/dashboard")

    return redirect("/login")

# ============== HOME PAGE ==============
@app.route("/")
def home():
    return "<h1>Library Management System is Running 🪶</h1>"

# ============== TEST DB CONNECTION ==============
@app.route("/test-db")
def test_db():
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT 'Connection Successful' FROM dual")
        result = cur.fetchone()
        conn.close()
        return f"<h2>{result[0]}</h2>"
    except Exception as e:
        return f"<h2>Error: {str(e)}</h2>"

# ============== ADD BOOK ==============
from flask import flash, redirect, url_for

@app.route("/add-book", methods=["GET", "POST"])
def add_book():

    if not session.get("logged_in"):
        return redirect("/login")
    
    if session.get("role") == "Student":
        return render_template("403.html", message="Only Librarians can add books"),403

    if request.method == "POST":
        try:
            title = request.form.get("title")
            isbn = request.form.get("isbn")
            category = request.form.get("category")
            total_copies = int(request.form.get("total_copies", 0))  # Changed "total" -> "total_copies"
            author = request.form.get("author")

            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute("""
                INSERT INTO books (title, isbn, category, total_copies, available_copies, author)
                VALUES ( :1, :2, :3, :4, :4, :5)
            """, (title, isbn, category, total_copies, total_copies, author))
            conn.commit()
            cur.close()
            conn.close()
            
            flash("Book added successfully!", "success")
            return redirect(url_for("add_book"))
        except Exception as e:
            flash(f"Error: {e}", "danger")
    return render_template("add_book.html")


@app.route('/view-books')
def view_books():
    if not session.get("logged_in"):
        return redirect("/login")

    q = request.args.get('q', '').strip()
    conn = get_db_connection()
    cur = conn.cursor()

    if q:
        cur.execute("""
            SELECT book_id, title, isbn, NVL(category, 'Uncategorized'),
                   NVL(available_copies, 0), NVL(total_copies, 0), author
            FROM books
            WHERE title LIKE :q OR author LIKE :q OR isbn LIKE :q
            ORDER BY title
        """, q=f'%{q}%')
    else:
        cur.execute("""
            SELECT book_id, title, isbn, NVL(category, 'Uncategorized'),
                   NVL(available_copies, 0), NVL(total_copies, 0), author
            FROM books
            ORDER BY book_id DESC
        """)

    books = cur.fetchall()
    cur.close()
    conn.close()
    return render_template('view_books.html', books=books, q=q)

from flask import Flask, render_template, request, redirect, session, abort, flash, url_for
    
@app.route('/borrow', methods=['POST'])
def borrow_book():
    if not session.get("logged_in"):
        flash("Please login first", "warning")
        return redirect("/login")

    user_id = session.get('user_id')
    book_id = request.form.get('book_id')

    if not user_id:
        flash("Session expired. Login again", "danger")
        return redirect("/login")

    conn = get_db_connection() # ✅ add this
    cur = conn.cursor() # ✅ add this

    try:
        cur.execute("SELECT NVL(available_copies, 0) FROM books WHERE book_id = :1 FOR UPDATE", [book_id])
        result = cur.fetchone()

        if not result or result[0] < 1:
            flash("Book not available", "danger")
            return redirect("/view-books")

        cur.execute("INSERT INTO BORROW_RECORDS (user_id, book_id, borrow_date, status) VALUES (:1, :2, SYSDATE, 'BORROWED')", [user_id, book_id])
        cur.execute("UPDATE books SET available_copies = available_copies - 1 WHERE book_id = :1", [book_id])

        conn.commit()
        flash("Book borrowed successfully!", "success")

    except Exception as e:
        conn.rollback()
        flash(f"Error: {e}", "danger")
    finally:
        cur.close() # ✅ always close
        conn.close()

    return redirect("/view-books")
        


@app.route('/return', methods=['GET', 'POST'])
def return_book():
    if not session.get("logged_in"):
        return redirect("/login")
   
    conn = get_db_connection()
    cur = conn.cursor()

    if request.method == "POST":
        borrow_id = request.form.get("borrow_id")
       
        try:
            # 1. Get book_id only if status is BORROWED. Prevents "already returned" bug
            cur.execute("""
                SELECT book_id FROM borrow_records
                WHERE borrow_id = :1 AND status = 'BORROWED'
                FOR UPDATE
            """, (borrow_id,))
            record = cur.fetchone()

            if record is None:
                flash("Borrow record not found or book already returned", "warning")
                return redirect(url_for('return_book'))

            book_id = record[0]

            # 2. Update borrow record
            cur.execute("""
                UPDATE borrow_records
                SET status = 'RETURNED', return_date = SYSDATE
                WHERE borrow_id = :1
            """, (borrow_id,))

            # 3. FIX: Add copy back to inventory so Total Books increases
            cur.execute("""
                UPDATE books
                SET available_copies = available_copies + 1
                WHERE book_id = :1
            """, (book_id,))

            conn.commit() # <-- you were missing this
            flash("Book returned successfully!", "success")
            return redirect(url_for('return_book')) # redirect keeps styling from base.html

        except Exception as e:
            conn.rollback()
            flash(f"Error: {e}", "danger")
            print("Return error:", e)
        finally:
            cur.close()
            conn.close()

    # GET: Show table of borrowed books
    cur.execute("""
        SELECT br.borrow_id, b.title, u.FULL_name, br.borrow_date
        FROM borrow_records br
        JOIN books b ON br.book_id = b.book_id
        JOIN users u ON br.user_id = u.user_id
        WHERE br.status = 'BORROWED'
        ORDER BY br.borrow_date DESC
    """)
    books = cur.fetchall()
    cur.close()
    conn.close()

    return render_template('return.html', books=books) 

@app.route('/')
def index():
    if session.get('logged_in'):
        return redirect('/dashboard')
    return redirect('/login')
    

@app.route('/dashboard')
def dashboard():
    conn = get_db_connection()
    cur = conn.cursor()
    
    if not session.get("logged_in"):
        return redirect("/login")

    try:
        # Total books
        cur.execute("SELECT COUNT(*) FROM books")
        total_books = cur.fetchone()[0]

        # Total users
        cur.execute("SELECT COUNT(*) FROM users")
        total_users = cur.fetchone()[0]

        # Total borrowed - THIS WAS MISSING
        cur.execute("SELECT COUNT(*) FROM BORROW_RECORDS WHERE status = 'BORROWED'")
        total_borrowed = cur.fetchone()[0] # <-- create the variable

        # Overdue books
        cur.execute("""
            SELECT COUNT(*) FROM BORROW_RECORDS
            WHERE status = 'BORROWED' AND borrow_date < SYSDATE - 14
        """)
        overdue = cur.fetchone()[0]

    except Exception as e:
        print("Dashboard error:", e)
        total_books = total_users = total_borrowed = overdue = 0
    finally:
        cur.close()
        conn.close()

    # Now total_borrowed exists, so this won't crash
    return render_template('dashboard.html',
                         total_books=total_books,
                         total_users=total_users,
                         borrowed=total_borrowed, # matches {{ borrowed }} in HTML
                         overdue=overdue)


@app.route("/add-user", methods=["GET", "POST"])
def add_user():
    if not session.get("logged_in"):
        return redirect("/login")

    if session.get("role") == "Student":
        return render_template("403.html", message="Only Admins can add users"), 403

    if request.method == "POST":
        full_name = request.form["full_name"]  # matches HTML name="full_name"
        email = request.form["email"]
        username = request.form["username"]  # fixed this
        password = (request.form["password"])
        role = request.form["role"]

        conn = get_db_connection()
        cur = conn.cursor()

        cur.execute("""
            INSERT INTO users (user_id, full_name, email, username, password, role)
            VALUES (user_seq.NEXTVAL, :1, :2, :3, :4, :5)
        """, (full_name, email, username, password, role))

        conn.commit()
        cur.close()
        conn.close()

        return redirect("/dashboard")

    return render_template("add_user.html")

@app.route("/fines")
def fines():
    
    if not session.get("logged_in"):
        return redirect("/login")

    try:
        conn = get_db_connection()
        cur = conn.cursor()

        # GET ALL UNRETURNED BOOKS
        cur.execute("""
            SELECT
                borrow_id,
                user_id,
                book_id,
                borrow_date,
                TRUNC(SYSDATE - borrow_date) AS days_borrowed
            FROM borrow_records
            WHERE status = 'BORROWED'
        """)

        records = cur.fetchall()

        fines_data = []

        for row in records:

            borrow_id = row[0]
            user_id = row[1]
            book_id = row[2]
            borrow_date = row[3]
            days_borrowed = row[4]

            fine = 0

            # CALCULATE FINE
            if days_borrowed > 7:
                fine = (days_borrowed - 7) * 100

            fines_data.append((
                borrow_id,
                user_id,
                book_id,
                borrow_date,
                days_borrowed,
                fine
            ))

        conn.close()

        return render_template(
            "fines.html",
            fines=fines_data
        )

    except Exception as e:
        return f"<h3>Error: {str(e)}</h3>"

@app.route("/search", methods=["GET", "POST"])
def search():
    
    if not session.get("logged_in"):
        return redirect("/login")
    
    q = request.form.get('q') or request.args.get('q') or ''
   
    conn = get_db_connection()
    cur = conn.cursor()
   
    if q.strip():  # only search if user typed something
        cur.execute("""
            SELECT book_id, title, author, available_copies
            FROM books
            WHERE UPPER(title) LIKE UPPER(:q)
               OR UPPER(author) LIKE UPPER(:q)
               OR UPPER(isbn) LIKE UPPER(:q)
        """, {'q': '%' + q + '%'})
        books = cur.fetchall()
       
    else:
        books = []  # show empty instead of crashing
   
    conn.close()
    return render_template("search.html", books=books, q=q)

if __name__ == "__main__":
    app.run(debug=True)
    
