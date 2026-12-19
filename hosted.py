"""Vercel-only authentication and private storage for the small attendance kiosk."""
import hashlib
import os
import secrets
import time

import cv2
import httpx
from flask import Response, g, jsonify, request

STORE = "https://k0ne1qorshctppbh.private.blob.vercel-storage.com"
KEY = "presence.sqlite"
client = httpx.Client(timeout=15)


def credentials():
    return {"Authorization": "Bearer " + os.environ["BLOB_READ_WRITE_TOKEN"]}


def load_snapshot(conn):
    response = client.get(f"{STORE}/{KEY}", headers=credentials(),
                          params={"cache": "0"})
    if response.status_code == 404:
        g.version = None
        return
    response.raise_for_status()
    g.version = response.headers["etag"].removeprefix("W/").strip('"')
    conn.deserialize(response.content)


def save_snapshot():
    headers = {**credentials(), "x-api-version": "12", "x-vercel-blob-access": "private",
               "x-add-random-suffix": "0", "x-content-type": "application/octet-stream",
               "x-cache-control-max-age": "60"}
    if g.version:
        headers.update({"x-if-match": g.version, "x-allow-overwrite": "1"})
    response = client.put("https://vercel.com/api/blob", params={"pathname": KEY},
                          headers=headers, content=g.db.serialize())
    response.raise_for_status()


def configure(app):
    os.environ["TZ"] = "Asia/Kolkata"
    time.tzset()
    cv2.setNumThreads(1)
    app.config.update(HOSTED=True, TRUSTED_HOSTS=[".vercel.app"], MAX_CONTENT_LENGTH=4_400_000)
    username = os.environ.get("PRESENCE_USERNAME", "admin")
    password_hash = os.environ.get("PRESENCE_PASSWORD_HASH", "")

    @app.get("/healthz")
    def health():
        return "ok"

    @app.before_request
    def authenticate():
        if request.endpoint == "health":
            return
        auth = request.authorization
        if (password_hash and auth and auth.type == "basic" and auth.username == username
                and auth.password and secrets.compare_digest(
                    hashlib.sha256(auth.password.encode()).hexdigest(), password_hash)):
            return
        return Response("Sign in to Presence", 401, {"WWW-Authenticate": 'Basic realm="Presence"'})

    @app.errorhandler(httpx.HTTPError)
    def storage_error(error):
        app.logger.error("Storage read failed: %s", type(error).__name__)
        return jsonify(error="Cannot read attendance. Please retry."), 503

    @app.after_request
    def persist(response):
        if (response.status_code == 200 and "db" in g and
                (request.endpoint == "remove" or (request.endpoint == "process"
                 and request.view_args["action"] != "scan"))):
            try:
                save_snapshot()
            except httpx.HTTPError as error:
                app.logger.error("Storage write failed: %s", getattr(getattr(error, "response", None), "status_code", None))
                response = jsonify(error="Save could not be confirmed. Refresh the log before retrying.")
                response.status_code = 503
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(self), microphone=()"
        response.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        return response
