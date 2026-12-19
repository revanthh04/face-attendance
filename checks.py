"""Optional attendance checks. No employee coordinates or camera frames are saved."""
import math
import secrets
import time

from flask import current_app, session
from itsdangerous import BadData, URLSafeTimedSerializer

DEFAULTS = dict(motion=False, gps=False, latitude=None, longitude=None, radius=150)


def settings(conn):
    row = conn.execute("SELECT * FROM rules WHERE singleton=1").fetchone()
    if not row:
        return DEFAULTS.copy()
    return {key: row[key] for key in DEFAULTS}


def number(data, key, low, high):
    try:
        value = float(data[key])
        if low <= value <= high:
            return value
    except (ValueError, TypeError, KeyError, OverflowError):
        pass
    raise ValueError(f"Enter a valid {key} between {low} and {high}.")


def update_settings(conn, data):
    gps = data.get("gps") == "on"
    lat = lon = None
    if gps or data.get("latitude") or data.get("longitude"):
        lat = number(data, "latitude", -90, 90)
        lon = number(data, "longitude", -180, 180)
    radius = number(data, "radius", 10, 100000)
    conn.execute("INSERT OR REPLACE INTO rules VALUES(1,?,?,?,?,?)",
                 (data.get("motion") == "on", gps, lat, lon, radius))


def location_error(rules, data):
    if not rules["gps"]:
        return None
    try:
        lat = number(data, "latitude", -90, 90)
        lon = number(data, "longitude", -180, 180)
        accuracy = number(data, "accuracy", 0, 100000)
        recorded = number(data, "timestamp", 1, 1e15) / 1000
    except ValueError:
        return "A valid office location check is required."
    if not -15 <= time.time() - recorded <= 60:
        return "Location expired. Try again."
    if accuracy > rules["radius"]:
        return "Location is too imprecise. Enable precise location and retry."
    a, b = map(math.radians, (lat, rules["latitude"]))
    d = math.radians(lon - rules["longitude"])
    hav = math.sin((a-b)/2)**2 + math.cos(a)*math.cos(b)*math.sin(d/2)**2
    distance = 12742000 * math.asin(math.sqrt(min(1, hav)))
    if distance > rules["radius"]:
        return "Outside the office radius. No attendance recorded."


def signer():
    return URLSafeTimedSerializer(current_app.secret_key, salt="presence-motion-v1")


def context(conn, sid, day, action):
    # A completed attendance action invalidates challenges for the previous state.
    latest = conn.execute("SELECT max(session_id) FROM attendance WHERE student=? AND day=?",
                          (sid, day)).fetchone()[0]
    return [session["binding"], day, action, latest]


def movement(conn, sid, day, action, yaw, token, practice):
    ctx = context(conn, sid, day, action) + [practice]
    if not token:
        if abs(yaw) > 0.15:
            return dict(prompt="Look straight at the camera.")
        direction = secrets.choice([-1, 1])
        token = signer().dumps([ctx, yaw, direction, False])
        return dict(token=token, prompt=turn_prompt(direction))
    try:
        previous, start, direction, turned = signer().loads(token, max_age=40)
        if previous != ctx:
            raise BadData("Different session")
    except BadData:
        return dict(error="The movement check expired. Please try again.")
    if not turned:
        if direction * (yaw-start) < 0.20 or direction * yaw < 0.16:
            return dict(token=token, prompt=turn_prompt(direction))
        token = signer().dumps([ctx, start, direction, True])
    if abs(yaw) > 0.15 or abs(yaw-start) > 0.13:
        return dict(token=token, prompt="Now look straight at the camera.")
    return dict(done=True, token=token)


def turn_prompt(direction):
    # Unmirrored camera frames show the user's right on the left.
    return "Turn your head slightly to your " + ("right." if direction < 0 else "left.")
