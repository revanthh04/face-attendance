"""Run with Python 3.12 and requirements.txt installed."""
import hashlib
import os
import unittest
from unittest.mock import patch

from flask import Flask


class AccessTest(unittest.TestCase):
    def test_hosted_access(self):
        from hosted import configure
        app = Flask(__name__)
        app.add_url_rule("/roster", "roster", lambda: "private")
        with patch.dict(os.environ, PRESENCE_USERNAME="Test User", PRESENCE_PASSWORD_HASH=hashlib.sha256(b"fixture").hexdigest()):
            configure(app)
        client = app.test_client()
        url = "https://example.vercel.app"
        self.assertEqual(client.get(url + "/healthz").status_code, 200)
        self.assertEqual(client.get(url + "/roster").status_code, 401)
        self.assertEqual(client.get(url + "/roster", auth=("Test User","wrong")).status_code, 401)
        self.assertEqual(client.get(url + "/roster", auth=("admin","fixture")).status_code, 401)
        self.assertEqual(client.get(url + "/roster", auth=("Test User","fixture")).status_code, 200)
