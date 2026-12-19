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
    employee = folder / "Employee access.txt"
    if not admin.exists():
        with admin.open("x") as f:
            f.write(f"Username: admin\nPassword: {secrets.token_urlsafe(24)}\n")
    if not employee.exists():
        with employee.open("x") as f:
            f.write(f"Employee access code: {secrets.token_hex(6)}\n")
    user, password = admin.read_text().splitlines()
    code = employee.read_text().strip().removeprefix("Employee access code: ")
    return dict(EMPLOYEE_CODE=code, ADMIN_USER=user.removeprefix("Username: "),
                ADMIN_HASH=digest(password.removeprefix("Password: ")),
                EMPLOYEE_HASH=digest(code))


def configure_access(app):
    hosted = app.config.get("HOSTED", False)
    app.config.update(
        SECRET_KEY=os.environ.get("PRESENCE_SESSION_KEY") if hosted else secrets.token_urlsafe(48),
        SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SECURE=hosted,
        SESSION_COOKIE_SAMESITE="Strict", SESSION_COOKIE_NAME="presence",
        SESSION_REFRESH_EACH_REQUEST=False, PERMANENT_SESSION_LIFETIME=timedelta(hours=12))
    if hosted:
        app.config.update(ADMIN_USER=os.getenv("PRESENCE_USERNAME"),
                          ADMIN_HASH=os.getenv("PRESENCE_PASSWORD_HASH"),
                          EMPLOYEE_CODE=os.getenv("EMPLOYEE_ACCESS_CODE"),
                          EMPLOYEE_HASH=os.getenv("EMPLOYEE_CODE_HASH"))

    @app.before_request
    def authorize():
        role = session.get("role")
        if role == "admin" and time.time() >= session.get("expires", 0):
            session.clear()
            role = None
        if request.endpoint in {"health", "static", "home", "admin", "login", "logout"}:
            return
        if not role:
            return jsonify(error="Please sign in again."), 401
        if role == "admin":
            return
        if (role == "employee" and request.endpoint == "process"
                and request.view_args["action"] in {"scan", "check-in", "check-out"}):
            return
        return jsonify(error="Administrator access required."), 403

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

    @app.get("/admin/employee-code")
    def employee_code():
        code = app.config.get("EMPLOYEE_CODE")
        expected = app.config.get("EMPLOYEE_HASH")
        if not code or not expected or not secrets.compare_digest(digest(code), expected):
            return jsonify(error="The current access code is unavailable."), 503
        response = jsonify(code=code)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/login")
    def login():
        if not hosted and not app.config.get("ADMIN_HASH"):
            app.config.update(local_credentials(app.config["DATABASE"].parent))
        role = request.form.get("role")
        if not app.secret_key or role not in ("admin", "employee"):
            return jsonify(error="Sign-in unavailable."), 400
        expected = app.config.get("ADMIN_HASH" if role == "admin" else "EMPLOYEE_HASH")
        password = request.form.get("password", "")
        if (not expected or not password or not secrets.compare_digest(digest(password), expected)
                or (role == "admin" and request.form.get("username") != app.config.get("ADMIN_USER"))):
            return jsonify(error="Sign-in failed. Check your details and try again."), 401
        session.clear()
        session["role"] = role
        if role == "admin":
            session["expires"] = time.time() + 1800
        return jsonify(url="/admin" if role == "admin" else "/")

    @app.post("/logout")
    def logout():
        session.clear()
        return jsonify(ok=True)
