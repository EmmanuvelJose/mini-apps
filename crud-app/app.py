"""Task manager: a CRUD web app with Flask + SQLite.

Run:
    pip install flask
    python app.py
Then open http://127.0.0.1:5000
"""
import sqlite3
from pathlib import Path

from flask import Flask, abort, g, redirect, render_template_string, request, url_for

DB_PATH = Path(__file__).with_name("tasks.db")
STATUSES = ["todo", "doing", "done"]

app = Flask(__name__)


# ---------- Database helpers ----------
def get_db():
    """One connection per request, stored on Flask's `g` object."""
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row  # rows behave like dicts
    return g.db


@app.teardown_appcontext
def close_db(exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    with sqlite3.connect(DB_PATH) as db:
        db.execute(
            """CREATE TABLE IF NOT EXISTS tasks (
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   title TEXT NOT NULL,
                   details TEXT NOT NULL DEFAULT '',
                   status TEXT NOT NULL DEFAULT 'todo',
                   created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
               )"""
        )


def clean_form():
    """Read and validate the form. Returns (title, details, status, error)."""
    title = request.form.get("title", "").strip()
    details = request.form.get("details", "").strip()
    status = request.form.get("status", "todo")
    if not title:
        return title, details, status, "Title is required."
    if status not in STATUSES:
        status = "todo"
    return title, details, status, None


# ---------- Routes: Create, Read, Update, Delete ----------
@app.route("/")
def index():  # READ (list, with optional filter and search)
    status = request.args.get("status", "")
    q = request.args.get("q", "").strip()
    sql, params = "SELECT * FROM tasks WHERE 1=1", []
    if status in STATUSES:
        sql += " AND status = ?"
        params.append(status)
    if q:
        sql += " AND (title LIKE ? OR details LIKE ?)"
        params += [f"%{q}%", f"%{q}%"]
    sql += " ORDER BY id DESC"
    tasks = get_db().execute(sql, params).fetchall()
    return render_template_string(PAGE, tasks=tasks, statuses=STATUSES,
                                  current=status, q=q, task=None, error=None)


@app.route("/add", methods=["POST"])
def add():  # CREATE
    title, details, status, error = clean_form()
    if error:
        tasks = get_db().execute("SELECT * FROM tasks ORDER BY id DESC").fetchall()
        return render_template_string(PAGE, tasks=tasks, statuses=STATUSES,
                                      current="", q="", task=None, error=error), 400
    db = get_db()
    db.execute("INSERT INTO tasks (title, details, status) VALUES (?, ?, ?)",
               (title, details, status))
    db.commit()
    return redirect(url_for("index"))


@app.route("/edit/<int:task_id>", methods=["GET", "POST"])
def edit(task_id):  # UPDATE
    db = get_db()
    task = db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if task is None:
        abort(404)
    if request.method == "POST":
        title, details, status, error = clean_form()
        if error:
            task = {"id": task_id, "title": title, "details": details, "status": status}
            return render_template_string(PAGE, tasks=[], statuses=STATUSES,
                                          current="", q="", task=task, error=error), 400
        db.execute("UPDATE tasks SET title = ?, details = ?, status = ? WHERE id = ?",
                   (title, details, status, task_id))
        db.commit()
        return redirect(url_for("index"))
    return render_template_string(PAGE, tasks=[], statuses=STATUSES,
                                  current="", q="", task=task, error=None)


@app.route("/delete/<int:task_id>", methods=["POST"])
def delete(task_id):  # DELETE (POST so a link click can't delete by accident)
    db = get_db()
    db.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
    db.commit()
    return redirect(url_for("index"))


# ---------- Template (kept inline so the project is one file) ----------
PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Tasks</title>
<style>
  :root { --ink:#1f2933; --muted:#667085; --line:#e3e7ec; --bg:#f6f7f9; --accent:#2457c5; }
  * { box-sizing: border-box; }
  body { margin:0; font:16px/1.5 system-ui, sans-serif; color:var(--ink); background:var(--bg); }
  main { max-width:680px; margin:0 auto; padding:32px 20px 60px; }
  h1 { font-size:1.6rem; margin:0 0 20px; }
  form.card, .task { background:#fff; border:1px solid var(--line); border-radius:10px; padding:16px; }
  label { display:block; font-size:.85rem; color:var(--muted); margin:10px 0 4px; }
  input, textarea, select { width:100%; font:inherit; padding:9px 11px; border:1px solid var(--line); border-radius:8px; background:#fff; }
  textarea { min-height:70px; resize:vertical; }
  button, .btn { font:inherit; cursor:pointer; padding:8px 14px; border-radius:8px; border:1px solid var(--line);
                 background:#fff; color:var(--ink); text-decoration:none; display:inline-block; }
  button.primary { background:var(--accent); border-color:var(--accent); color:#fff; }
  button.danger { color:#b42318; }
  .row { display:flex; gap:10px; align-items:end; }
  .row > * { flex:1; }
  .row > .shrink { flex:0 0 auto; }
  .error { background:#fef3f2; color:#b42318; border:1px solid #fecdca; padding:10px 12px; border-radius:8px; margin-bottom:12px; }
  .filters { display:flex; gap:8px; flex-wrap:wrap; margin:22px 0 12px; align-items:center; }
  .filters a { padding:4px 12px; border-radius:999px; border:1px solid var(--line); background:#fff; color:var(--ink); text-decoration:none; font-size:.9rem; }
  .filters a.on { background:var(--ink); color:#fff; border-color:var(--ink); }
  .task { margin-bottom:10px; display:flex; gap:12px; justify-content:space-between; align-items:flex-start; }
  .task h3 { margin:0; font-size:1.05rem; }
  .task p { margin:4px 0 0; color:var(--muted); white-space:pre-wrap; }
  .badge { font-size:.75rem; padding:2px 8px; border-radius:999px; background:var(--bg); border:1px solid var(--line); margin-left:6px; }
  .badge.done { background:#ecfdf3; border-color:#abefc6; }
  .badge.doing { background:#eff4ff; border-color:#c7d7fe; }
  .actions { display:flex; gap:6px; flex:0 0 auto; }
  .empty { text-align:center; color:var(--muted); padding:30px 0; }
</style>
</head>
<body>
<main>
{% if task %}
  <h1>Edit task</h1>
  {% if error %}<div class="error">{{ error }}</div>{% endif %}
  <form class="card" method="post" action="{{ url_for('edit', task_id=task['id']) }}">
    <label for="title">Title</label>
    <input id="title" name="title" value="{{ task['title'] }}" required>
    <label for="details">Details</label>
    <textarea id="details" name="details">{{ task['details'] }}</textarea>
    <label for="status">Status</label>
    <select id="status" name="status">
      {% for s in statuses %}<option value="{{ s }}" {{ 'selected' if s == task['status'] }}>{{ s }}</option>{% endfor %}
    </select>
    <p><button class="primary">Save changes</button> <a class="btn" href="{{ url_for('index') }}">Cancel</a></p>
  </form>
{% else %}
  <h1>Tasks</h1>
  {% if error %}<div class="error">{{ error }}</div>{% endif %}
  <form class="card" method="post" action="{{ url_for('add') }}">
    <label for="title">Title</label>
    <input id="title" name="title" placeholder="What needs doing?" required>
    <label for="details">Details</label>
    <textarea id="details" name="details" placeholder="Optional notes"></textarea>
    <div class="row">
      <div><label for="status">Status</label>
        <select id="status" name="status">{% for s in statuses %}<option>{{ s }}</option>{% endfor %}</select></div>
      <div class="shrink"><button class="primary">Add task</button></div>
    </div>
  </form>

  <div class="filters">
    <a href="{{ url_for('index', q=q) }}" class="{{ 'on' if not current }}">all</a>
    {% for s in statuses %}<a href="{{ url_for('index', status=s, q=q) }}" class="{{ 'on' if current == s }}">{{ s }}</a>{% endfor %}
    <form method="get" style="margin-left:auto; display:flex; gap:6px">
      <input type="hidden" name="status" value="{{ current }}">
      <input name="q" value="{{ q }}" placeholder="Search" aria-label="Search tasks" style="width:150px">
    </form>
  </div>

  {% for t in tasks %}
  <div class="task">
    <div>
      <h3>{{ t['title'] }}<span class="badge {{ t['status'] }}">{{ t['status'] }}</span></h3>
      {% if t['details'] %}<p>{{ t['details'] }}</p>{% endif %}
    </div>
    <div class="actions">
      <a class="btn" href="{{ url_for('edit', task_id=t['id']) }}">Edit</a>
      <form method="post" action="{{ url_for('delete', task_id=t['id']) }}"
            onsubmit="return confirm('Delete this task?')"><button class="danger">Delete</button></form>
    </div>
  </div>
  {% else %}
  <p class="empty">No tasks yet. Add one above.</p>
  {% endfor %}
{% endif %}
</main>
</body>
</html>"""


init_db()

if __name__ == "__main__":
    app.run(debug=True)
