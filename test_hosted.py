import os
import unittest
from unittest.mock import patch
from flask import Flask
from access import configure_access, digest


class AccessTest(unittest.TestCase):
    def test_hosted_access(self):
        from hosted import configure
        app = Flask(__name__)
        app.add_url_rule("/roster", "roster", lambda: "private")
        with patch.dict(os.environ, PRESENCE_USERNAME="Test User", PRESENCE_PASSWORD_HASH=digest("fixture"),
                        EMPLOYEE_ACCESS_CODE="scanner", EMPLOYEE_CODE_HASH=digest("scanner"), PRESENCE_SESSION_KEY="test-only"):
            configure(app)
            configure_access(app)
        client = app.test_client()
        url = "https://example.vercel.app"
        self.assertEqual(client.get(url + "/healthz").status_code, 200)
        self.assertEqual(client.get(url + "/roster").status_code, 401)
        self.assertEqual(client.get(url + "/roster", auth=("Test User","fixture")).status_code, 401)
        endpoint = url + "/admin/employee-code"
        self.assertEqual(client.get(endpoint).status_code,401)
        client.post(url+"/login",data=dict(role="employee",password="scanner"))
        self.assertEqual(client.get(endpoint).status_code,403)
        response=client.post(url+"/login",data=dict(role="admin",username="Test User",password="fixture"))
        for attr in ("HttpOnly","Secure","SameSite=Strict"):
            self.assertIn(attr,response.headers["Set-Cookie"])
        self.assertEqual(client.get(url + "/roster").status_code, 200)
        code = client.get(endpoint)
        self.assertEqual(code.json, {"code":"scanner"})
        self.assertEqual(code.headers["Cache-Control"],"no-store")
        with patch.dict(app.config, EMPLOYEE_CODE="outdated"):
            self.assertEqual(client.get(endpoint).status_code,503)
        with client.session_transaction(base_url=url) as session:
            session["expires"]=0
        self.assertEqual(client.get(url+"/roster").status_code,401)
        self.assertEqual(client.get(endpoint).status_code,401)
