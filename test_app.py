import io
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np
from openpyxl import load_workbook

from app import app
from access import digest


class AttendanceTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        config = patch.dict(app.config, DATABASE=Path(directory.name)/"test.sqlite", TESTING=True, ADMIN_USER="Test Admin",
                            ADMIN_HASH=digest("fixture"))
        config.start()
        self.addCleanup(config.stop)
        self.client = app.test_client()
        self.headers = {"X-Attendance": "1"}
        self.login("admin","fixture")
        self.image = cv2.imencode(".jpg", np.zeros((100,100,3), np.uint8))[1].tobytes()

    def login(self,role,password):
        result=self.client.post("/login",headers=self.headers,
            data={"role":role,"username":"Test Admin","password":password})
        self.assertEqual(result.status_code,200)

    def test_employee_permissions(self):
        self.assertEqual(self.send([0],"A").status_code,200)
        code=self.client.get("/admin/employee-code/A").json["code"]
        self.login("employee",code)
        self.assertEqual(self.client.get("/admin/employee-code/A").status_code,403)
        home=self.client.get("/")
        self.assertIn(b'id="check-in"',home.data)
        for hidden in (b'id="add"', b'/export', b'id="rows"', b'id="modal"'):
            self.assertNotIn(hidden,home.data)
        self.assertIn(b'Admin sign in',self.client.get("/admin").data)
        for path in ("/roster","/export"):
            self.assertEqual(self.client.get(path).status_code,403)
        self.assertEqual(self.send([1],"B").status_code,403)
        self.assertEqual(self.client.delete("/students/A",headers=self.headers).status_code,403)
        self.assertEqual(self.send([0]).json["faces"][0]["id"],"A")
        for action in ("check-in","check-out"):
            self.assertEqual(self.send([0],action=action).status_code,200)
        self.client.post("/logout",headers=self.headers)
        self.assertEqual(self.send([0]).status_code,401)
        self.assertEqual(self.client.get("/roster").status_code,401)
        self.assertEqual(self.client.post("/login",headers=self.headers,data={
            "role":"admin","username":"Test Admin","password":"scanner"}).status_code,401)
        self.login("admin","fixture")
        self.assertIn(b'id="add"',self.client.get("/admin").data)
        self.assertEqual(len(self.client.get("/roster").json["students"]),1)

    def send(self, ids, name=None, when="2026-12-19 09:00:00", action="scan", sid="A"):
        faces = [([0,0,1,1],np.eye(4,dtype=np.float32)[i]) for i in ids]
        with patch("app.extract", return_value=faces), patch("app.datetime") as clock:
            clock.now.return_value = datetime.fromisoformat(when)
            return self.client.post("/enroll" if name else "/"+action, headers=self.headers,
                data={"photo":(io.BytesIO(self.image),"face.jpg"),"name":name or "", "id":name or sid, "day":when[:10]})

    def switch(self,sid):
        self.login("admin","fixture")
        self.login("employee", self.client.get("/admin/employee-code/"+sid).json["code"])

    def test_binding(self):
        self.send([0],"A")
        self.send([1],"B")
        a,b=[self.client.get("/admin/employee-code/"+sid).json["code"] for sid in "AB"]
        self.assertNotEqual(a,b)
        self.assertNotIn(a,self.client.get("/roster").text)
        self.assertEqual(self.send([0],action="check-in").status_code,403)
        self.assertEqual(self.client.post("/login",headers=self.headers,data=dict(role="employee",password="scanner")).status_code,401)
        self.login("employee",a)
        self.assertIsNone(self.send([1]).json["faces"][0]["name"])
        for action in ["check-in","check-out"]:
            self.assertEqual(self.send([1],action=action,sid="B").status_code,409)
            self.assertEqual(self.send([1],action=action,sid="A").status_code,409)
            self.assertEqual(self.send([0],action=action,sid="A").status_code,200)
            self.switch("B")
            self.assertEqual(self.send([1],action=action,sid="B").status_code,200)
            self.switch("A")
        admin=app.test_client()
        admin.post("/login",headers=self.headers,data=dict(role="admin",username="Test Admin",password="fixture"))
        admin.delete("/students/A",headers=self.headers)
        self.assertEqual(self.send([0]).status_code,401)
        self.assertEqual(self.client.post("/login",headers=self.headers,data=dict(role="employee",password=a)).status_code,401)
        with self.client.session_transaction() as session:
            session["role"]="employee"
        self.assertEqual(self.send([1]).status_code,401)

    def test_migration(self):
        import sqlite3
        self.send([0],"A")
        self.switch("A")
        self.send([0],action="check-in")
        with sqlite3.connect(app.config["DATABASE"]) as conn:
            conn.executescript("DROP TABLE employee_codes; PRAGMA user_version=1;")
        self.login("admin","fixture")
        endpoint="/admin/employee-code/A"
        code=self.client.get(endpoint).json["code"]
        self.assertEqual(code,self.client.get(endpoint).json["code"])
        self.login("employee",code)
        self.assertEqual(self.send([0]).json["faces"][0]["next"],"check-out")

    def test_day(self):
        self.assertEqual(self.send([0],"A").status_code,200)
        self.assertEqual(self.send([1],"B").status_code,200)
        self.assertEqual(self.send([0],"C").status_code,409)
        self.assertEqual(self.send([2,3],"D").status_code,400)
        self.switch("A")
        result=self.send([0,1,2]).json["faces"]
        self.assertEqual([f["name"] for f in result],[None,None,None])
        self.assertEqual(self.send([0]).json["faces"][0]["next"], "check-in")
        self.assertEqual(self.send([0], when="2026-12-19 10:00:00").json["faces"][0]["next"], "check-in")
        self.assertEqual(self.send([0], action="check-out").status_code, 409)
        self.assertEqual(self.send([1], action="check-in").status_code, 409)
        self.assertEqual(self.send([2], action="check-in").status_code, 409)
        self.assertEqual(self.send([0,1], action="check-in").status_code, 400)
        self.assertEqual(self.send([0], action="check-in").status_code, 200)
        self.switch("B")
        self.assertEqual(self.send([1], sid="B", action="check-in").status_code, 200)
        self.switch("A")
        self.assertEqual(self.send([0], action="check-in").status_code, 409)
        self.assertEqual(self.send([0], when="2026-12-19 16:00:00").json["faces"][0]["next"], "check-out")
        self.assertEqual(self.send([0], action="check-out", when="2026-12-19 18:15:00").status_code, 200)
        self.assertEqual(self.send([0], action="check-out", when="2026-12-19 19:15:00").status_code, 409)
        self.assertEqual(self.send([0], when="2026-12-19 20:00:00").json["faces"][0]["next"], "check-in")
        self.assertEqual(self.send([0], action="check-in", when="2026-12-20 08:30:00").status_code, 200)
        saved=load_workbook(app.config["DATABASE"].with_name("Attendance.xlsx")).active
        self.assertEqual(str(saved["E3"].value),"18:15:00")
        self.login("admin","fixture")
        with self.client.get("/export") as response:
            sheet=load_workbook(io.BytesIO(response.data)).active
        self.assertEqual(sheet.max_row,4)
        self.assertEqual(str(sheet["D3"].value),"09:00:00")
        self.assertEqual(str(sheet["E3"].value),"18:15:00")
        self.assertEqual(sheet["F3"].value,'=IF(E3="","",E3-D3)')
        self.assertIsNone(sheet["E2"].value)
        self.assertIsNone(sheet["E4"].value)
        self.assertEqual(self.client.delete("/students/A").status_code,403)
        self.client.delete("/students/A",headers=self.headers)
        self.assertEqual(len(self.client.get("/roster").json["students"]),1)

    def test_no_face(self):
        self.send([0],"A")
        self.switch("A")
        res=self.client.post("/scan",headers=self.headers,data={"photo":(io.BytesIO(self.image),"test.jpg")})
        self.assertEqual(res.json["faces"],[])

    def test_repeat_sessions(self):
        self.send([0],"A")
        self.send([1],"B")
        for sid, face, action, hour in [
            ("A",0,"check-in",8), ("B",1,"check-in",9), ("A",0,"check-out",10),
            ("A",0,"check-in",11), ("A",0,"check-out",12)]:
            self.switch(sid)
            response=self.send([face], sid=sid, action=action, when=f"2026-12-19 {hour:02}:00:00")
            self.assertEqual(response.status_code,200)
        self.login("admin","fixture")
        rows=self.client.get("/roster?date=2026-12-19").json["students"]
        self.assertEqual([(r["id"],r["logout"]) for r in rows],
                         [("A","12:00:00"),("B",None),("A","10:00:00")])
        sheet=load_workbook(app.config["DATABASE"].with_name("Attendance.xlsx")).active
        self.assertEqual(sheet.max_row,4)
        self.assertEqual(str(sheet["E2"].value),"10:00:00")
        self.assertEqual(str(sheet["E4"].value),"12:00:00")
