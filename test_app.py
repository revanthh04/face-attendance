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

    def send(self, ids, name=None, when="2026-12-19 09:00:00", action="scan", sid="A", yaw=0, **fields):
        faces = [([0,0,1,1],np.eye(4,dtype=np.float32)[i],yaw) for i in ids]
        with patch("app.extract", return_value=faces), patch("app.datetime") as clock:
            clock.now.return_value = datetime.fromisoformat(when)
            return self.client.post("/enroll" if name else "/"+action, headers=self.headers,
                data={"photo":(io.BytesIO(self.image),"face.jpg"),"name":name or "", "id":name or sid, "day":when[:10],**fields})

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

    def post_admin(self, path, **fields):
        return self.client.post('/admin/'+path, data=fields, headers=self.headers)

    def test_station(self):
        self.send([0],"A")
        code=self.client.get("/admin/employee-code/A").json["code"]
        other=app.test_client()
        other.post("/login",headers=self.headers,data=dict(role='employee',password=code))
        self.assertEqual(self.post_admin("station",action="register").json['station'],"here")
        self.assertEqual(self.client.get('/admin/checks').json['station'],'here')
        self.client.post('/logout',headers=self.headers)
        self.login('employee',code)
        self.assertEqual(self.send([0],action="check-in").status_code,200)
        for action in ('scan','check-in','check-out'):
            self.assertEqual(other.post('/'+action,headers=self.headers).status_code,403)
        self.assertEqual(self.post_admin('station',action='disable').status_code,403)
        self.login('admin','fixture')
        self.post_admin('station',action='disable')
        self.assertEqual(self.client.get('/admin/checks').json['station'],'off')

    def test_rotation(self):
        self.send([0],"A")
        original=self.client.get('/admin/employee-code/A').json['code']
        admin=app.test_client()
        admin.post('/login',headers=self.headers,data=dict(role='admin',username='Test Admin',password='fixture'))
        self.login('employee',original)
        self.assertEqual(self.send([0],action='check-in').status_code,200)
        endpoint='/admin/employee-code/A/reset'
        self.assertEqual(self.client.post(endpoint,headers=self.headers).status_code,403)
        self.assertEqual(admin.post(endpoint,headers=self.headers).status_code,200)
        self.assertEqual(self.send([0]).status_code,401)
        self.assertEqual(self.client.post('/login',headers=self.headers,data=dict(role='employee',password=original)).status_code,401)
        self.login('employee',admin.get('/admin/employee-code/A').json['code'])
        self.assertEqual(self.send([0],action='check-out').status_code,200)

    def test_location(self):
        import time
        self.send([0],"A")
        self.assertEqual(self.post_admin('checks',gps='on',latitude='nan',longitude=0,radius=100).status_code,400)
        self.assertEqual(self.post_admin('checks',gps='on',latitude=12,longitude=77,radius=100).status_code,200)
        self.switch('A')
        self.assertEqual(self.client.get('/admin/checks').status_code,403)
        point=dict(latitude=12,longitude=77,accuracy=15,timestamp=int(time.time()*1000))
        for action in ('check-in','check-out'):
            for location in ({},dict(point,latitude=13),dict(point,accuracy=200),dict(point,timestamp=100)):
                self.assertEqual(self.send([0],action=action,**location).status_code,409)
            self.assertEqual(self.send([0],action=action,**point).status_code,200)

    @patch('checks.secrets.choice',return_value=1)
    def test_head_turn(self, choice):
        self.send([0],"A")
        self.send([1],"B")
        self.post_admin('checks',motion='on',radius=100)
        self.switch('A')
        def pose(yaw,token='',mode='attendance'):
            return self.send([0],yaw=yaw,movement=mode,token=token).json['faces'][0]['challenge']
        practice=pose(.32,pose(0,mode='practice')['token'],'practice')['token']
        self.assertEqual(self.send([0],action='check-in',token=practice).status_code,409)
        first=pose(0)['token']
        self.switch('B')
        self.assertEqual(self.send([1],sid='B',action='check-in',token=first).status_code,409)
        self.switch('A')
        for action in ('check-in','check-out'):
            challenge=pose(0)['token']
            for wrong in ('','invalid',challenge,pose(0,challenge)['token'],pose(-.3,challenge)['token']):
                self.assertEqual(self.send([0],action=action,token=wrong).status_code,409)
            proof=pose(.32,challenge)['token']
            self.assertTrue(pose(0,proof)['done'])
            self.assertEqual(self.send([0],action=action,token=proof).status_code,200)
            if action=='check-in':
                old=proof
        self.assertEqual(self.send([0],action='check-in',token=old).status_code,409)

    def test_hours_privacy_totals_and_month_export(self):
        self.send([0],"A")
        self.send([1],"B")
        for person,face in [('A',0),('B',1)]:
            self.switch(person)
            self.assertEqual(self.client.get('/hours').status_code,403)
            for hour,action in [(8,'check-in'),(10,'check-out'),(11,'check-in'),(14,'check-out'),(15,'check-in')]:
                self.assertEqual(self.send([face],sid=person,action=action,
                                 when=f'2026-12-19 {hour:02}:00:00').status_code,200)
        result=self.client.get('/hours?month=2026-12&id=A').json
        self.assertEqual([r['id'] for r in result['rows']],['B'])
        self.assertEqual(result['seconds'],18000)
        self.assertIsNone(result['rows'][0]['departure'])
        self.assertEqual(self.client.get('/export?month=2026-12').status_code,403)
        with self.client.session_transaction() as sess:
            sess['verified_until']=0
        self.assertEqual(self.client.get('/hours').status_code,403)
        self.login('admin','fixture')
        self.assertEqual(self.client.get('/hours?month=2026-12').json['seconds'],36000)
        self.assertEqual(self.client.get('/hours?month=2026-11').json['rows'],[])
        book=load_workbook(io.BytesIO(self.client.get('/export?month=2026-12&id=A').data))
        self.assertEqual(book.active.max_row,4)
        self.assertEqual(book['Daily totals'].max_row,2)
        self.assertEqual(book['Daily totals']['B2'].value,'A')
        self.assertEqual(book['Daily totals']['G2'].value.total_seconds(),18000)
