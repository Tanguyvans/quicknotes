import os
import sqlite3
from functools import wraps
from datetime import datetime

from flask import (
    Flask, render_template_string, request, redirect,
    url_for, session, flash, g
)
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.urandom(24)
DATABASE = os.path.join(os.path.dirname(__file__), "quicknotes.db")

# ── Database helpers ──────────────────────────────────────────────────

def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = get_db()
    db.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            content TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );
    """)
    db.commit()


def seed_db():
    db = get_db()
    if db.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0:
        return
    now = datetime.now().isoformat(timespec="seconds")
    # Demo user 1
    db.execute(
        "INSERT INTO users (username, password_hash) VALUES (?, ?)",
        ("alice", generate_password_hash("alice123")),
    )
    # Demo user 2
    db.execute(
        "INSERT INTO users (username, password_hash) VALUES (?, ?)",
        ("bob", generate_password_hash("bob123")),
    )
    # Alice's notes
    db.execute(
        "INSERT INTO notes (user_id, title, content, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
        (1, "Welcome Note", "Hello! This is Alice's first note.", now, now),
    )
    db.execute(
        "INSERT INTO notes (user_id, title, content, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
        (1, "Shopping List", "Milk, eggs, bread, coffee.", now, now),
    )
    # Bob's notes
    db.execute(
        "INSERT INTO notes (user_id, title, content, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
        (2, "Project Ideas", "Build a weather dashboard.\nTry out HTMX.", now, now),
    )
    db.commit()


with app.app_context():
    init_db()
    seed_db()

# ── Auth decorator ────────────────────────────────────────────────────

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in first.", "warning")
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated

# ── Routes ────────────────────────────────────────────────────────────

@app.route("/")
def index():
    if "user_id" in session:
        return redirect(url_for("notes"))
    return redirect(url_for("login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"]
        if not username or not password:
            flash("Username and password are required.", "error")
            return redirect(url_for("register"))
        db = get_db()
        if db.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone():
            flash("Username already taken.", "error")
            return redirect(url_for("register"))
        db.execute(
            "INSERT INTO users (username, password_hash) VALUES (?, ?)",
            (username, generate_password_hash(password)),
        )
        db.commit()
        flash("Account created! Please log in.", "success")
        return redirect(url_for("login"))
    return render_template_string(REGISTER_PAGE)


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"]
        db = get_db()
        user = db.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            return redirect(url_for("notes"))
        flash("Invalid username or password.", "error")
    return render_template_string(LOGIN_PAGE)


@app.route("/logout")
def logout():
    session.clear()
    flash("Logged out.", "success")
    return redirect(url_for("login"))


@app.route("/notes")
@login_required
def notes():
    db = get_db()
    user_notes = db.execute(
        "SELECT * FROM notes WHERE user_id = ? ORDER BY updated_at DESC",
        (session["user_id"],),
    ).fetchall()
    return render_template_string(NOTES_PAGE, notes=user_notes)


@app.route("/notes/new", methods=["GET", "POST"])
@login_required
def new_note():
    if request.method == "POST":
        title = request.form["title"].strip()
        content = request.form["content"]
        if not title:
            flash("Title is required.", "error")
            return render_template_string(NOTE_FORM, note=None, action="New")
        now = datetime.now().isoformat(timespec="seconds")
        db = get_db()
        db.execute(
            "INSERT INTO notes (user_id, title, content, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (session["user_id"], title, content, now, now),
        )
        db.commit()
        flash("Note created.", "success")
        return redirect(url_for("notes"))
    return render_template_string(NOTE_FORM, note=None, action="New")


@app.route("/notes/<int:note_id>/edit", methods=["GET", "POST"])
@login_required
def edit_note(note_id):
    db = get_db()
    note = db.execute(
        "SELECT * FROM notes WHERE id = ? AND user_id = ?",
        (note_id, session["user_id"]),
    ).fetchone()
    if not note:
        flash("Note not found.", "error")
        return redirect(url_for("notes"))
    if request.method == "POST":
        title = request.form["title"].strip()
        content = request.form["content"]
        if not title:
            flash("Title is required.", "error")
            return render_template_string(NOTE_FORM, note=note, action="Edit")
        now = datetime.now().isoformat(timespec="seconds")
        db.execute(
            "UPDATE notes SET title = ?, content = ?, updated_at = ? WHERE id = ?",
            (title, content, now, note_id),
        )
        db.commit()
        flash("Note updated.", "success")
        return redirect(url_for("notes"))
    return render_template_string(NOTE_FORM, note=note, action="Edit")


@app.route("/notes/<int:note_id>/delete", methods=["POST"])
@login_required
def delete_note(note_id):
    db = get_db()
    db.execute(
        "DELETE FROM notes WHERE id = ? AND user_id = ?",
        (note_id, session["user_id"]),
    )
    db.commit()
    flash("Note deleted.", "success")
    return redirect(url_for("notes"))

# ── Templates ─────────────────────────────────────────────────────────

BASE_STYLE = """
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
         background: #f5f5f5; color: #333; line-height: 1.6; }
  .container { max-width: 700px; margin: 0 auto; padding: 20px; }
  nav { background: #2c3e50; padding: 12px 20px; display: flex; align-items: center;
        justify-content: space-between; }
  nav a { color: #ecf0f1; text-decoration: none; margin-left: 16px; font-size: 14px; }
  nav a:hover { text-decoration: underline; }
  nav .brand { font-weight: 700; font-size: 18px; color: #fff; text-decoration: none; }
  .card { background: #fff; border-radius: 8px; padding: 20px; margin-bottom: 16px;
          box-shadow: 0 1px 3px rgba(0,0,0,0.1); }
  .card h3 { margin-bottom: 6px; }
  .card .meta { font-size: 12px; color: #888; margin-bottom: 8px; }
  .card .content { white-space: pre-wrap; }
  .card .actions { margin-top: 12px; display: flex; gap: 8px; }
  input[type=text], input[type=password], textarea {
    width: 100%; padding: 10px; border: 1px solid #ddd; border-radius: 6px;
    font-size: 14px; margin-bottom: 12px; }
  textarea { min-height: 150px; resize: vertical; font-family: inherit; }
  .btn { display: inline-block; padding: 8px 18px; border: none; border-radius: 6px;
         font-size: 14px; cursor: pointer; text-decoration: none; text-align: center; }
  .btn-primary { background: #3498db; color: #fff; }
  .btn-primary:hover { background: #2980b9; }
  .btn-danger { background: #e74c3c; color: #fff; }
  .btn-danger:hover { background: #c0392b; }
  .btn-secondary { background: #95a5a6; color: #fff; }
  .btn-secondary:hover { background: #7f8c8d; }
  .flash { padding: 10px 16px; border-radius: 6px; margin-bottom: 14px; font-size: 14px; }
  .flash.success { background: #d4edda; color: #155724; }
  .flash.error { background: #f8d7da; color: #721c24; }
  .flash.warning { background: #fff3cd; color: #856404; }
  h2 { margin-bottom: 16px; }
  .empty { text-align: center; color: #888; padding: 40px 0; }
  label { font-weight: 600; display: block; margin-bottom: 4px; font-size: 14px; }
  form.inline { display: inline; }
</style>
"""

FLASH_BLOCK = """
{% with messages = get_flashed_messages(with_categories=true) %}
  {% for cat, msg in messages %}
    <div class="flash {{ cat }}">{{ msg }}</div>
  {% endfor %}
{% endwith %}
"""

LOGIN_PAGE = (
    "<!DOCTYPE html><html><head><title>QuickNotes - Login</title>"
    + BASE_STYLE
    + "</head><body>"
    + '<nav><a class="brand" href="/">QuickNotes</a><div><a href="/register">Register</a></div></nav>'
    + '<div class="container" style="margin-top:60px;">'
    + FLASH_BLOCK
    + '<div class="card"><h2>Log In</h2>'
    + '<form method="post">'
    + '<label>Username</label><input type="text" name="username" required autofocus>'
    + '<label>Password</label><input type="password" name="password" required>'
    + '<button class="btn btn-primary" style="width:100%">Log In</button>'
    + '</form>'
    + '<p style="margin-top:12px;font-size:14px;text-align:center;">'
    + 'No account? <a href="/register">Register here</a></p>'
    + "</div></div></body></html>"
)

REGISTER_PAGE = (
    "<!DOCTYPE html><html><head><title>QuickNotes - Register</title>"
    + BASE_STYLE
    + "</head><body>"
    + '<nav><a class="brand" href="/">QuickNotes</a><div><a href="/login">Log In</a></div></nav>'
    + '<div class="container" style="margin-top:60px;">'
    + FLASH_BLOCK
    + '<div class="card"><h2>Register</h2>'
    + '<form method="post">'
    + '<label>Username</label><input type="text" name="username" required autofocus>'
    + '<label>Password</label><input type="password" name="password" required>'
    + '<button class="btn btn-primary" style="width:100%">Create Account</button>'
    + '</form>'
    + '<p style="margin-top:12px;font-size:14px;text-align:center;">'
    + 'Already have an account? <a href="/login">Log in</a></p>'
    + "</div></div></body></html>"
)

NOTES_PAGE = (
    '<!DOCTYPE html><html><head><title>QuickNotes</title>'
    + BASE_STYLE
    + '</head><body>'
    + '<nav><a class="brand" href="/">QuickNotes</a>'
    + '<div><span style="color:#ecf0f1;font-size:14px;">{{ session.username }}</span>'
    + '<a href="/logout">Logout</a></div></nav>'
    + '<div class="container" style="margin-top:20px;">'
    + FLASH_BLOCK
    + '<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:16px;">'
    + '<h2>My Notes</h2><a href="/notes/new" class="btn btn-primary">+ New Note</a></div>'
    + '{% if notes %}'
    + '{% for note in notes %}'
    + '<div class="card">'
    + '<h3>{{ note.title }}</h3>'
    + '<div class="meta">Updated {{ note.updated_at }}</div>'
    + '<div class="content">{{ note.content }}</div>'
    + '<div class="actions">'
    + '<a href="/notes/{{ note.id }}/edit" class="btn btn-secondary">Edit</a>'
    + '<form class="inline" method="post" action="/notes/{{ note.id }}/delete"'
    + ' onsubmit="return confirm(\'Delete this note?\')">'
    + '<button class="btn btn-danger">Delete</button></form>'
    + '</div></div>'
    + '{% endfor %}'
    + '{% else %}'
    + '<div class="empty"><p>No notes yet. Create your first one!</p></div>'
    + '{% endif %}'
    + '</div></body></html>'
)

NOTE_FORM = (
    '<!DOCTYPE html><html><head><title>QuickNotes - {{ action }} Note</title>'
    + BASE_STYLE
    + '</head><body>'
    + '<nav><a class="brand" href="/">QuickNotes</a>'
    + '<div><a href="/notes">My Notes</a><a href="/logout">Logout</a></div></nav>'
    + '<div class="container" style="margin-top:20px;">'
    + FLASH_BLOCK
    + '<div class="card"><h2>{{ action }} Note</h2>'
    + '<form method="post">'
    + '<label>Title</label><input type="text" name="title" value="{{ note.title if note else \'\' }}" required autofocus>'
    + '<label>Content</label><textarea name="content">{{ note.content if note else \'\' }}</textarea>'
    + '<div style="display:flex;gap:8px;">'
    + '<button class="btn btn-primary">Save</button>'
    + '<a href="/notes" class="btn btn-secondary">Cancel</a>'
    + '</div></form></div></div></body></html>'
)

# ── Entry point ───────────────────────────────────────────────────────

if __name__ == "__main__":
    app.run(debug=True, port=5000)
