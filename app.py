from flask import Flask, render_template, request, redirect, url_for, session, flash, abort
from werkzeug.security import generate_password_hash, check_password_hash
import sqlite3
from datetime import datetime, date
from functools import wraps
from pathlib import Path

app = Flask(__name__)
app.secret_key = "change-this-secret-key-before-deployment"
DB_PATH = Path(__file__).with_name("approvals.db")

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

def init_db():
    conn = db()
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        username TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        role TEXT NOT NULL CHECK(role IN ('Employee','Manager','Admin'))
    );
    CREATE TABLE IF NOT EXISTS approval_requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        category TEXT NOT NULL,
        description TEXT NOT NULL,
        deadline TEXT NOT NULL,
        created_by INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'Pending',
        current_level INTEGER NOT NULL DEFAULT 1,
        escalated INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        FOREIGN KEY(created_by) REFERENCES users(id)
    );
    CREATE TABLE IF NOT EXISTS approval_steps (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        request_id INTEGER NOT NULL,
        level INTEGER NOT NULL,
        approver_role TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'Waiting',
        comment TEXT DEFAULT '',
        acted_at TEXT DEFAULT '',
        FOREIGN KEY(request_id) REFERENCES approval_requests(id)
    );
    CREATE TABLE IF NOT EXISTS audit_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        request_id INTEGER NOT NULL,
        actor_id INTEGER NOT NULL,
        action TEXT NOT NULL,
        details TEXT DEFAULT '',
        created_at TEXT NOT NULL,
        FOREIGN KEY(request_id) REFERENCES approval_requests(id),
        FOREIGN KEY(actor_id) REFERENCES users(id)
    );
    """)
    count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    if count == 0:
        demo = [
            ("Employee One", "employee", "emp123", "Employee"),
            ("Manager One", "manager", "mgr123", "Manager"),
            ("System Admin", "admin", "admin123", "Admin"),
        ]
        for name, username, password, role in demo:
            conn.execute("INSERT INTO users(name,username,password,role) VALUES(?,?,?,?)",
                         (name, username, generate_password_hash(password), role))
    conn.commit()
    conn.close()

def current_user():
    if "user_id" not in session:
        return None
    conn = db()
    user = conn.execute("SELECT id,name,username,role FROM users WHERE id=?", (session["user_id"],)).fetchone()
    conn.close()
    return user

def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not current_user():
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper

def add_log(conn, request_id, actor_id, action, details=""):
    conn.execute("INSERT INTO audit_logs(request_id,actor_id,action,details,created_at) VALUES(?,?,?,?,?)",
                 (request_id, actor_id, action, details, now()))

def check_escalations():
    """Escalate overdue active requests to Admin and record each escalation once."""
    conn = db()
    rows = conn.execute("""
        SELECT * FROM approval_requests
        WHERE status IN ('Pending','Clarification') AND escalated=0 AND deadline < ?
    """, (date.today().isoformat(),)).fetchall()
    admin = conn.execute("SELECT id FROM users WHERE role='Admin' ORDER BY id LIMIT 1").fetchone()
    for row in rows:
        conn.execute("UPDATE approval_requests SET escalated=1 WHERE id=?", (row["id"],))
        if admin:
            add_log(conn, row["id"], admin["id"], "Escalated", "Deadline exceeded. Request flagged for administrator attention.")
    conn.commit()
    conn.close()

@app.context_processor
def inject_user():
    return {"logged_user": current_user(), "today": date.today().isoformat()}

@app.route("/")
def home():
    if current_user():
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        conn = db()
        user = conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        conn.close()
        if user and check_password_hash(user["password"], password):
            session["user_id"] = user["id"]
            flash("Welcome back, " + user["name"] + "!", "success")
            return redirect(url_for("dashboard"))
        flash("Invalid username or password.", "danger")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("login"))

@app.route("/dashboard")
@login_required
def dashboard():
    check_escalations()
    user = current_user()
    conn = db()
    if user["role"] == "Employee":
        requests_list = conn.execute("""
            SELECT r.*, u.name AS creator FROM approval_requests r
            JOIN users u ON u.id=r.created_by WHERE r.created_by=? ORDER BY r.id DESC
        """, (user["id"],)).fetchall()
    elif user["role"] == "Manager":
        requests_list = conn.execute("""
            SELECT r.*, u.name AS creator FROM approval_requests r
            JOIN users u ON u.id=r.created_by
            WHERE (r.current_level=1 AND r.status IN ('Pending','Clarification')) OR r.escalated=1
            ORDER BY r.id DESC
        """).fetchall()
    else:
        requests_list = conn.execute("""
            SELECT r.*, u.name AS creator FROM approval_requests r
            JOIN users u ON u.id=r.created_by ORDER BY r.id DESC
        """).fetchall()
    stats = {
        "total": conn.execute("SELECT COUNT(*) FROM approval_requests").fetchone()[0],
        "pending": conn.execute("SELECT COUNT(*) FROM approval_requests WHERE status IN ('Pending','Clarification')").fetchone()[0],
        "approved": conn.execute("SELECT COUNT(*) FROM approval_requests WHERE status='Approved'").fetchone()[0],
        "escalated": conn.execute("SELECT COUNT(*) FROM approval_requests WHERE escalated=1").fetchone()[0],
    }
    conn.close()
    return render_template("dashboard.html", requests_list=requests_list, stats=stats)

@app.route("/request/new", methods=["GET", "POST"])
@login_required
def new_request():
    user = current_user()
    if user["role"] != "Employee":
        abort(403)
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        category = request.form.get("category", "").strip()
        description = request.form.get("description", "").strip()
        deadline = request.form.get("deadline", "").strip()
        if not all([title, category, description, deadline]):
            flash("Please complete all fields.", "danger")
        elif deadline < date.today().isoformat():
            flash("Deadline cannot be in the past.", "danger")
        else:
            conn = db()
            cur = conn.execute("""
                INSERT INTO approval_requests(title,category,description,deadline,created_by,status,current_level,created_at)
                VALUES(?,?,?,?,?,'Pending',1,?)
            """, (title, category, description, deadline, user["id"], now()))
            rid = cur.lastrowid
            conn.execute("INSERT INTO approval_steps(request_id,level,approver_role,status) VALUES(?,1,'Manager','Pending')", (rid,))
            conn.execute("INSERT INTO approval_steps(request_id,level,approver_role,status) VALUES(?,2,'Admin','Waiting')", (rid,))
            add_log(conn, rid, user["id"], "Submitted", "Request submitted for Level 1 Manager approval.")
            conn.commit()
            conn.close()
            flash("Request submitted successfully.", "success")
            return redirect(url_for("request_detail", request_id=rid))
    return render_template("new_request.html")

@app.route("/request/<int:request_id>")
@login_required
def request_detail(request_id):
    check_escalations()
    user = current_user()
    conn = db()
    item = conn.execute("""
        SELECT r.*, u.name AS creator FROM approval_requests r
        JOIN users u ON u.id=r.created_by WHERE r.id=?
    """, (request_id,)).fetchone()
    if not item:
        conn.close()
        abort(404)
    if user["role"] == "Employee" and item["created_by"] != user["id"]:
        conn.close()
        abort(403)
    steps = conn.execute("SELECT * FROM approval_steps WHERE request_id=? ORDER BY level", (request_id,)).fetchall()
    logs = conn.execute("""
        SELECT a.*,u.name AS actor,u.role FROM audit_logs a
        JOIN users u ON u.id=a.actor_id WHERE a.request_id=? ORDER BY a.id DESC
    """, (request_id,)).fetchall()
    conn.close()
    can_act = (
        item["status"] in ("Pending", "Clarification") and
        ((user["role"] == "Manager" and item["current_level"] == 1) or
         (user["role"] == "Admin" and (item["current_level"] == 2 or item["escalated"] == 1)))
    )
    return render_template("detail.html", item=item, steps=steps, logs=logs, can_act=can_act)

@app.route("/request/<int:request_id>/action", methods=["POST"])
@login_required
def take_action(request_id):
    user = current_user()
    action = request.form.get("action")
    comment = request.form.get("comment", "").strip()
    if action not in ("Approve", "Reject", "Clarification"):
        abort(400)
    conn = db()
    item = conn.execute("SELECT * FROM approval_requests WHERE id=?", (request_id,)).fetchone()
    if not item:
        conn.close()
        abort(404)
    allowed = ((user["role"] == "Manager" and item["current_level"] == 1) or
               (user["role"] == "Admin" and (item["current_level"] == 2 or item["escalated"] == 1)))
    if not allowed or item["status"] not in ("Pending", "Clarification"):
        conn.close()
        abort(403)
    step = conn.execute("SELECT * FROM approval_steps WHERE request_id=? AND level=?", (request_id, item["current_level"])).fetchone()
    if action == "Approve" and item["current_level"] == 1 and not item["escalated"]:
        conn.execute("UPDATE approval_steps SET status='Approved',comment=?,acted_at=? WHERE id=?", (comment, now(), step["id"]))
        conn.execute("UPDATE approval_steps SET status='Pending' WHERE request_id=? AND level=2", (request_id,))
        conn.execute("UPDATE approval_requests SET current_level=2,status='Pending' WHERE id=?", (request_id,))
        details = "Level 1 approved. Forwarded to Level 2 Admin."
    elif action == "Approve":
        conn.execute("UPDATE approval_steps SET status='Approved',comment=?,acted_at=? WHERE id=?", (comment, now(), step["id"]))
        conn.execute("UPDATE approval_requests SET status='Approved' WHERE id=?", (request_id,))
        details = "Final approval completed."
    elif action == "Reject":
        conn.execute("UPDATE approval_steps SET status='Rejected',comment=?,acted_at=? WHERE id=?", (comment, now(), step["id"]))
        conn.execute("UPDATE approval_requests SET status='Rejected' WHERE id=?", (request_id,))
        details = "Request rejected."
    else:
        conn.execute("UPDATE approval_steps SET status='Clarification',comment=?,acted_at=? WHERE id=?", (comment or "Clarification requested.", now(), step["id"]))
        conn.execute("UPDATE approval_requests SET status='Clarification' WHERE id=?", (request_id,))
        details = "Clarification requested from employee."
    add_log(conn, request_id, user["id"], action, details + ((" Comment: " + comment) if comment else ""))
    conn.commit()
    conn.close()
    flash(details, "success" if action == "Approve" else "warning")
    return redirect(url_for("request_detail", request_id=request_id))

@app.route("/request/<int:request_id>/resubmit", methods=["POST"])
@login_required
def resubmit(request_id):
    user = current_user()
    conn = db()
    item = conn.execute("SELECT * FROM approval_requests WHERE id=?", (request_id,)).fetchone()
    if not item or item["created_by"] != user["id"] or user["role"] != "Employee" or item["status"] != "Clarification":
        conn.close()
        abort(403)
    new_description = request.form.get("description", "").strip()
    if not new_description:
        conn.close()
        flash("Please provide the updated details.", "danger")
        return redirect(url_for("request_detail", request_id=request_id))
    conn.execute("UPDATE approval_requests SET description=?,status='Pending',escalated=0 WHERE id=?", (new_description, request_id))
    conn.execute("UPDATE approval_steps SET status='Pending',comment='',acted_at='' WHERE request_id=? AND level=?", (request_id, item["current_level"]))
    add_log(conn, request_id, user["id"], "Resubmitted", "Employee provided clarification and resubmitted the request.")
    conn.commit()
    conn.close()
    flash("Clarification submitted. The request is back in the approval queue.", "success")
    return redirect(url_for("request_detail", request_id=request_id))

@app.errorhandler(403)
def forbidden(error):
    return render_template("message.html", heading="Access denied", message="You do not have permission to view or perform this action."), 403

@app.errorhandler(404)
def not_found(error):
    return render_template("message.html", heading="Not found", message="The requested page or approval request does not exist."), 404

if __name__ == "__main__":
    init_db()
    app.run(debug=True)
