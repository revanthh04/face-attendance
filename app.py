from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from threading import Lock
import io
import os
import re
import sqlite3
from time import time as timestamp
import secrets
from datetime import date, datetime, time
from pathlib import Path

import cv2
import numpy as np
from flask import Flask, send_file, abort, g, jsonify, request, session

from access import digest, assign_code, configure_access, local_credentials
from checks import location_error, movement, settings, update_settings
from recognition import extract, identify

app = Flask(__name__)
app.config.update(MAX_CONTENT_LENGTH=6_000_000, TRUSTED_HOSTS=["localhost", "127.0.0.1"],
                  DATABASE=Path(__file__).parent / "data" / "attendance.sqlite")
os.umask(0o077)


def db():
    if "db" not in g:
        if app.config.get("HOSTED"):
            from hosted import load_snapshot
            g.db = sqlite3.connect(":memory:")
            load_snapshot(g.db)
        else:
            path = app.config["DATABASE"]
            path.parent.mkdir(exist_ok=True)
            g.db = sqlite3.connect(path)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys=ON")
        if g.db.execute("PRAGMA user_version").fetchone()[0] == 0:
            initialize(g.db)
        if g.db.execute("PRAGMA user_version").fetchone()[0] == 1:
            migrate_codes(g.db)
            if app.config.get("HOSTED"):
                # Persist the migration even when the first request is a read.
                from hosted import save_snapshot
                save_snapshot()
        g.db.execute("""CREATE TABLE IF NOT EXISTS station(
            singleton INTEGER PRIMARY KEY, token_hash TEXT NOT NULL)""")
        g.db.execute("""CREATE TABLE IF NOT EXISTS rules(
            singleton INTEGER PRIMARY KEY, motion INTEGER, gps INTEGER,
            latitude REAL, longitude REAL, radius REAL)""")
    return g.db


def migrate_codes(conn):
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("PRAGMA user_version").fetchone()[0] != 1:
            return
        conn.execute("""CREATE TABLE employee_codes(
            student TEXT PRIMARY KEY REFERENCES students(id) ON DELETE CASCADE,
            code TEXT NOT NULL UNIQUE, binding TEXT NOT NULL UNIQUE)""")
        for row in conn.execute("SELECT id FROM students").fetchall():
            assign_code(conn, row["id"])
        conn.execute("PRAGMA user_version=2")


def initialize(conn):
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("PRAGMA user_version").fetchone()[0]:
            return
        conn.execute("""CREATE TABLE IF NOT EXISTS students(
            id TEXT PRIMARY KEY, name TEXT NOT NULL, face BLOB NOT NULL)""")
        legacy = conn.execute("PRAGMA table_info(attendance)").fetchall()
        if legacy:
            conn.execute("ALTER TABLE attendance RENAME TO daily_attendance")
        conn.execute("""CREATE TABLE attendance(
            session_id INTEGER PRIMARY KEY,
            student TEXT NOT NULL REFERENCES students(id) ON DELETE CASCADE,
            day TEXT NOT NULL, time TEXT NOT NULL, logout TEXT)""")
        conn.execute("""CREATE UNIQUE INDEX one_open_session
            ON attendance(student,day) WHERE logout IS NULL""")
        if legacy:
            conn.execute("""INSERT INTO attendance(student,day,time,logout)
                SELECT student,day,time,logout FROM daily_attendance""")
            conn.execute("DROP TABLE daily_attendance")
        conn.execute("PRAGMA user_version=1")



@app.teardown_appcontext
def close_db(error):
    if "db" in g:
        g.db.close()


@app.before_request
def local_only():
    if request.method in ("POST", "DELETE") and request.headers.get("X-Attendance") != "1":
        abort(403)


@app.after_request
def private(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Frame-Options"] = "DENY"
    return response


def selected_day():
    try:
        return date.fromisoformat(request.args.get("date", date.today().isoformat())).isoformat()
    except ValueError:
        abort(400)


def roster(day):
    rows = db().execute("""SELECT id,name,time,logout FROM students LEFT JOIN attendance
        ON student=id AND day=? ORDER BY time DESC, session_id DESC, name COLLATE NOCASE""", (day,))
    return [dict(row) for row in rows]


@app.get("/roster")
def students():
    day = selected_day()
    return jsonify(day=day, today=date.today().isoformat(), students=roster(day))


def report_month():
    value = request.args.get("month", date.today().strftime("%Y-%m"))
    if not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", value):
        abort(400)
    return value


def daily_totals(conn, month, employee):
    rows = conn.execute("""SELECT day,id,name,MIN(time) AS arrival,
        CASE WHEN COUNT(logout)=COUNT(*) THEN MAX(logout) END AS departure,
        COUNT(*) AS sessions, SUM(COALESCE(strftime('%s',logout)-strftime('%s',time),0)) AS seconds
        FROM attendance JOIN students ON id=student
        WHERE day LIKE ? AND (? IS NULL OR student=?)
        GROUP BY day,id ORDER BY day DESC,name,id""", (month+"-%", employee, employee))
    return [dict(row) for row in rows]


@app.get("/hours")
def hours():
    month = report_month()
    conn = db()
    if session.get("role") == "employee":
        owner = conn.execute("SELECT student FROM employee_codes WHERE binding=?",
                             (session.get("binding"),)).fetchone()
        if not owner:
            session.clear()
            return jsonify(error="Sign in again."), 401
        if session.get("verified_until", 0) <= timestamp():
            return jsonify(error="Check in, check out or complete a practice head turn to view your hours."), 403
        sid = owner["student"]
    else:
        sid = request.args.get("id") or None
    rows = daily_totals(conn, month, sid)
    return jsonify(month=month, rows=rows, seconds=sum(row["seconds"] for row in rows))


def build_sheet(month=None, employee=None):
    book = Workbook()
    sheet = book.active
    sheet.title = "Attendance"
    sheet.append(["Date", "Person ID", "Name", "Check-in", "Check-out", "Elapsed"])
    for col, width in zip("ABCDEF", [17, 22, 32, 18, 18, 18]):
        sheet.column_dimensions[col].width = width
        cell = sheet[col+"1"]
        cell.fill = PatternFill("solid", fgColor="142942")
        cell.font = Font(bold=True, color="FFFFFF")
    sheet.row_dimensions[1].height = 24
    sheet.freeze_panes = "A2"
    for i, row in enumerate(db().execute("""SELECT day,id,name,time,logout FROM attendance
            JOIN students ON student=id WHERE (? IS NULL OR day LIKE ?)
            AND (? IS NULL OR student=?) ORDER BY day DESC,time,session_id""",
            (month, (month or "")+"-%", employee, employee)), 2):
        day, sid, name, login, logout = row
        sheet.append([date.fromisoformat(day), sid, name, time.fromisoformat(login),
                      time.fromisoformat(logout) if logout else None,
                      f'=IF(E{i}="","",E{i}-D{i})'])
        sheet[f"F{i}"].number_format = "[h]:mm:ss"
    sheet.auto_filter.ref = sheet.dimensions
    if month:
        summary = book.create_sheet("Daily totals")
        summary.append(["Day", "Person ID", "Name", "First in", "Last out", "Sessions", "Completed hours"])
        for col, width in zip("ABCDEFG", [17, 22, 32, 16, 16, 14, 24]):
            summary.column_dimensions[col].width = width
            summary[col+"1"].fill = PatternFill("solid", fgColor="142942")
            summary[col+"1"].font = Font(bold=True, color="FFFFFF")
        for i, row in enumerate(daily_totals(db(), month, employee), 2):
            summary.append([row["day"], row["id"], row["name"], row["arrival"],
                            row["departure"] or "Open", row["sessions"], row["seconds"]/86400])
            summary[f"G{i}"].number_format = "[h]:mm:ss"
        summary.freeze_panes = "A2"
        summary.auto_filter.ref = summary.dimensions
    return book


sheet_lock = Lock()


def write_sheet():
    if app.config.get("HOSTED"):
        return
    path = app.config["DATABASE"].with_name("Attendance.xlsx")
    with sheet_lock:
        temp = path.with_suffix(".tmp")
        build_sheet().save(temp)
        temp.replace(path)
    return path


@app.get("/export")
def export():
    month = report_month() if "month" in request.args else None
    if month or app.config.get("HOSTED"):
        output = io.BytesIO()
        build_sheet(month, request.args.get("id") or None).save(output)
        output.seek(0)
        return send_file(output, download_name=f"Attendance-{month}.xlsx" if month else "Attendance.xlsx", as_attachment=True)
    return send_file(write_sheet(), as_attachment=True)


def next_action(conn, sid, day):
    active = conn.execute("""SELECT 1 FROM attendance
        WHERE student=? AND day=? AND logout IS NULL""", (sid, day)).fetchone()
    return "check-out" if active else "check-in"


def station_status(conn):
    row = conn.execute("SELECT token_hash FROM station WHERE singleton=1").fetchone()
    if not row:
        return "off"
    token = request.cookies.get("presence_station", "")
    return "here" if secrets.compare_digest(row[0], digest(token)) else "elsewhere"


@app.post("/admin/station")
def change_station():
    action = request.form.get("action")
    if action not in ("register", "disable"):
        return jsonify(error="Choose a station action."), 400
    response = jsonify(station="here" if action == "register" else "off")
    with db() as conn:
        if action == "register":
            token = secrets.token_urlsafe(32)
            conn.execute("INSERT OR REPLACE INTO station VALUES (1,?)", (digest(token),))
            response.set_cookie("presence_station", token, max_age=180*86400,
                                httponly=True, secure=bool(app.config.get("HOSTED")), samesite="Strict")
        else:
            conn.execute("DELETE FROM station")
            response.delete_cookie("presence_station")
    return response


@app.route("/admin/checks", methods=["GET", "POST"])
def attendance_checks():
    with db() as conn:
        if request.method == "POST":
            try:
                update_settings(conn, request.form)
            except ValueError as error:
                return jsonify(error=str(error)), 400
        return jsonify(**settings(conn), station=station_status(conn))


@app.post("/admin/employee-code/<sid>/reset")
def reset_code(sid):
    with db() as conn:
        deleted = conn.execute("DELETE FROM employee_codes WHERE student=?", (sid,))
        if not deleted.rowcount:
            return jsonify(error="Employee no longer registered."), 404
        assign_code(conn, sid)
    return jsonify(ok=True)


@app.delete("/students/<student_id>")
def remove(student_id):
    with db() as conn:
        conn.execute("DELETE FROM students WHERE id=?", (student_id,))
    write_sheet()
    return jsonify(ok=True)


@app.post("/<any(enroll,scan,'check-in','check-out'):action>")
def process(action):
    if action != "enroll" and station_status(db()) == "elsewhere":
        return jsonify(error="Use the approved on-site browser to record attendance."), 403
    photo = request.files.get("photo")
    raw = photo.read() if photo else b""
    try:
        image = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR) if raw else None
        if image is None or min(image.shape[:2]) < 80:
            raise ValueError
        faces = extract(image)
    except (cv2.error, ValueError):
        return jsonify(error="Choose a clear JPG or PNG photo."), 400
    with db() as conn:
        if action != "scan":
            conn.execute("BEGIN IMMEDIATE")
        known = conn.execute("SELECT * FROM students").fetchall()
        if action == "enroll":
            name = request.form.get("name", "").strip()
            sid = request.form.get("id", "").strip().upper()
            if not re.fullmatch("[A-Z0-9][A-Z0-9_-]{0,31}", sid):
                return jsonify(error="Use a person ID with letters, numbers, _ or -."), 400
            if not name or not name[0].isalpha() or not name.isprintable() or len(name)>80:
                return jsonify(error="Enter a name beginning with a letter."), 400
            if len(faces) != 1:
                return jsonify(error="Show one face clearly and move closer."), 400
            vector = faces[0][1]
            if any(s["id"] == sid or identify(vector, [s]) for s in known):
                return jsonify(error="That ID or face is already registered."), 409
            conn.execute("INSERT INTO students VALUES (?,?,?)", (sid, name, vector.tobytes()))
            assign_code(conn, sid)
            return jsonify(ok=True)
        owner = conn.execute("SELECT student FROM employee_codes WHERE binding=?",
                             (session.get("binding"),)).fetchone()
        if not owner:
            session.clear()
            return jsonify(error="Please sign in with your current employee code."), 401
        now = datetime.now()
        day = now.date().isoformat()
        if station_status(conn) == "elsewhere":
            return jsonify(error="Use the approved on-site browser to record attendance."), 403
        rules = settings(conn)
        if action == "scan":
            results = []
            for box, vector, yaw in faces:
                match = identify(vector, known)
                item = dict(box=box, name=None)
                if match and match["id"] == owner["student"] and len(faces) == 1:
                    sid = match["id"]
                    next_step = next_action(conn, sid, day)
                    item.update(name=match["name"], id=sid, next=next_step,
                                gps=bool(rules["gps"]), motion=bool(rules["motion"]))
                    mode = request.form.get("movement")
                    if mode in ("practice", "attendance"):
                        item["challenge"] = movement(conn, sid, day, next_step, yaw,
                            request.form.get("token"), mode == "practice")
                        if item["challenge"].get("done") and mode == "practice":
                            session["verified_until"] = timestamp() + 300
                results.append(item)
            return jsonify(faces=results, day=day)

        if len(faces) != 1:
            return jsonify(error="Show just one face and try again."), 400
        match = identify(faces[0][1], known)
        if not match or match["id"] != owner["student"] or match["id"] != request.form.get("id"):
            return jsonify(error="Face does not match this employee code. No attendance recorded."), 409
        sid = match["id"]
        if request.form.get("day") != day or action != next_action(conn, sid, day):
            return jsonify(error="Check today’s log. This action is no longer available."), 409
        if rules["motion"]:
            result = movement(conn, sid, day, action, faces[0][2], request.form.get("token"), False)
            if not result.get("done"):
                return jsonify(error="Complete the head-turn check before recording attendance."), 409
        error = location_error(rules, request.form)
        if error:
            return jsonify(error=error), 409
        clock = now.strftime("%H:%M:%S")
        if action == "check-in":
            conn.execute("INSERT INTO attendance(student,day,time) VALUES (?,?,?)",
                         (sid, day, clock))
        else:
            conn.execute("UPDATE attendance SET logout=? WHERE student=? AND day=? AND logout IS NULL",
                         (clock, sid, day))
    write_sheet()
    session["verified_until"] = timestamp() + 300
    return jsonify(time=clock, day=day)


if os.getenv("VERCEL") == "1":
    from hosted import configure
    configure(app)

configure_access(app, db)


if __name__ == "__main__":
    app.config.update(local_credentials(app.config["DATABASE"].parent))
    with app.app_context():
        write_sheet()
    app.run(host="127.0.0.1", port=5055)
