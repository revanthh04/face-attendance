"""Server-side authorization for the scanner and the admin dashboard."""
import hashlib
import os
import secrets
import time
from datetime import date, timedelta

from flask import jsonify, redirect, render_template, request, session


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def local_credentials(folder):
    folder.mkdir(exist_ok=True)
    admin = folder / "Vercel sign-in.txt"
    if not admin.exists():
        with admin.open("x") as f:
            f.write(f"Username: admin\nPassword: {secrets.token_urlsafe(24)}\n")
    user, password = admin.read_text().splitlines()
    return dict(ADMIN_USER=user.removeprefix("Username: "),
                ADMIN_HASH=digest(password.removeprefix("Password: ")))


def assign_code(conn, sid):
    while True:
        code = secrets.token_hex(8)
        if not conn.execute("SELECT 1 FROM employee_codes WHERE code=?", (code,)).fetchone():
            conn.execute("INSERT INTO employee_codes(student,code,binding) VALUES(?,?,?)",
                         (sid, code, secrets.token_hex(16)))
            return


def configure_access(app, db):
    hosted = app.config.get("HOSTED", False)
    app.config.update(
        SECRET_KEY=os.environ.get("PRESENCE_SESSION_KEY") if hosted else secrets.token_urlsafe(48),
        SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SECURE=hosted,
        SESSION_COOKIE_SAMESITE="Strict", SESSION_COOKIE_NAME="presence",
        SESSION_REFRESH_EACH_REQUEST=False, PERMANENT_SESSION_LIFETIME=timedelta(hours=12))
    if hosted:
        app.config.update(ADMIN_USER=os.getenv("PRESENCE_USERNAME"),
                          ADMIN_HASH=os.getenv("PRESENCE_PASSWORD_HASH"))

    @app.before_request
    def authorize():
        role = session.get("role")
        if ((role == "admin" and time.time() >= session.get("expires", 0))
                or (role == "employee" and not session.get("binding"))):
            session.clear()
            role = None
        if request.endpoint in {"health", "static", "home", "admin", "login", "logout"}:
            return
        if not role:
            return jsonify(error="Please sign in again."), 401
        scanner = (request.endpoint == "process" and
                   request.view_args["action"] in {"scan", "check-in", "check-out"})
        if (scanner or request.endpoint == "hours") and role == "employee":
            return
        if not scanner and role == "admin":
            return
        return jsonify(error="Employee code required." if scanner else "Administrator access required."), 403

    @app.get("/")
    def home():
        if session.get("role") == "admin":
            return redirect("/admin")
        if session.get("role") != "employee":
            return render_template("login.html", admin=False)
        return render_template("index.html", admin=False, today=date.today().isoformat())

    @app.get("/admin")
    def admin():
        if session.get("role") == "admin":
            return render_template("index.html", admin=True, expires=session["expires"])
        return render_template("login.html", admin=True)

    @app.get("/admin/employee-code/<sid>")
    def employee_code(sid):
        row = db().execute("SELECT code FROM employee_codes WHERE student=?", (sid,)).fetchone()
        if not row:
            return jsonify(error="Employee no longer registered."), 404
        return jsonify(code=row["code"])

    @app.post("/login")
    def login():
        if not hosted and not app.config.get("ADMIN_HASH"):
            app.config.update(local_credentials(app.config["DATABASE"].parent))
        role = request.form.get("role")
        if not app.secret_key or role not in ("admin", "employee"):
            return jsonify(error="Sign-in unavailable."), 400
        password = request.form.get("password", "")
        if role == "employee":
            code = password.strip().lower()
            employee = len(code) == 16 and db().execute(
                "SELECT binding FROM employee_codes WHERE code=?", (code,)).fetchone()
            valid = bool(employee)
        else:
            expected = app.config.get("ADMIN_HASH")
            valid = (expected and password and secrets.compare_digest(digest(password), expected)
                     and request.form.get("username") == app.config.get("ADMIN_USER"))
        if not valid:
            return jsonify(error="Sign-in failed. Check your details and try again."), 401
        session.clear()
        session["role"] = role
        if role == "admin":
            session["expires"] = time.time() + 1800
        else:
            session["binding"] = employee["binding"]
        return jsonify(url="/admin" if role == "admin" else "/")

    @app.post("/logout")
    def logout():
        session.clear()
        return jsonify(ok=True)
