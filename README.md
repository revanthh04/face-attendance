# Presence

Double-click **Start Attendance.command** on this Mac, or run `.venv/bin/python app.py` and open http://127.0.0.1:5055. Keep the server running while using the site. Stop a terminal-launched server with Control+C.

Admins open `/admin` and sign in with their username and password. The desktop launcher creates missing admin credentials in `data/Vercel sign-in.txt`. Keep this file private. Under **Employee access codes**, search for a name or ID and select **Show code** or **Copy code**. Codes hide after 30 seconds. Share each code privately with its owner. Admin sessions last 30 minutes.

Each enrollment has a unique random code in the private database. Existing employees receive codes automatically during the upgrade. The old shared code and shared sessions no longer work. Removing an employee invalidates that code and its sessions. Codes are excluded from attendance exports. Local and hosted rosters have separate codes.

1. As an admin, select **Add person**, enter a name and unique ID (letters, digits, hyphens or underscores), then use the camera or a JPG/PNG portrait. Save with only one face visible.
2. Sign out of the dashboard and enter your personal code on the employee page. Choose **Check in** or **Check out** to start the camera, or use the switch for a preview. Allow camera access. Look directly at the camera in good lighting. Check the displayed name. A face must match the owner of the signed-in code. Sign out between employees on a shared device. Switching the camera off stops further capture.
3. Choose **Check in** on arrival or **Check out** before leaving, then confirm your name and ID. Stay in view for a second face check. Camera switches and preview scans never mark attendance. Each person can start another session after checking out. Each session has its own row and elapsed time in the log and Excel. Overnight shifts are not supported.
4. As an admin, select a date to see that day's entries against the current roster. **Excel · all dates** downloads a snapshot. The automatic copy in `data/Attendance.xlsx` is rebuilt on startup, attendance changes, removal and export. Reopen to refresh it. Save edits to a separate copy.

## Attendance settings

Open **Attendance settings** in the admin dashboard. All additional checks start off so existing employees can still sign in.

- **Approved device only** restricts scans to one browser profile. Register a dedicated, supervised device inside the building, then sign out of admin. Registration takes effect immediately. Do not use private browsing. The cookie lasts 180 days and survives sign-out. Registering a replacement revokes the previous browser. If the cookie is lost, sign in as admin to register again or disable the restriction. This controls the browser used, not its physical location.
- **Require a head turn** asks for a forward pose, a random left or right turn, then a forward pose with the same identity. Employees can try **Practice head turn** without recording attendance. Try this with real users and lighting before requiring it. This basic movement check cannot establish liveness against sophisticated replays.
- **Require location** checks the browser's current coordinates and reported accuracy against the saved office and radius. Use the location button only at the office, check its accuracy and save. Browser location can be inaccurate or spoofed. Exact employee coordinates are not stored by the app. Do not use GPS alone for adjacent buildings.
- **Reset code** replaces one person's code and revokes previous employee sessions without deleting attendance. Share the new code privately.

## Hours and reports

**My hours** is available for five minutes after a successful check-in, checkout or practice head turn. The employee view hides the displayed results after one minute. Sign out between people. Admins can filter **Monthly report** by month and employee and download the session list and daily totals. Completed hours sum closed sessions, excluding gaps and sessions still open.

## Privacy and limits

Enroll only consenting people. Camera frames go to the local Python process. The app keeps face descriptors, names, IDs and records in `data/attendance.sqlite` and does not archive photos. Protect the data directory and any exported copies. Remove permanently deletes the person's template and attendance history from the app. Previously downloaded copies remain.

This is a local prototype for a trusted Mac. Only admins can access the roster, enrollment, removal and export. A photograph can trigger a face match. Keep the station supervised even when the movement check is enabled. Verify important attendance decisions manually.

## Development

Use Python 3.9–3.12. Create an environment with `python3 -m venv .venv`, install with `.venv/bin/python -m pip install -r requirements.txt` and test with `.venv/bin/python -m unittest -v`.

The project follows the webcam attendance workflow from [Vatshayan's example](https://github.com/Vatshayan/Face-recognition-Attendance-System-Project). It uses Flask, SQLite and OpenCV with [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) and [SFace](https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface). Model licenses are in models/. The similarity threshold and ambiguity margin in recognition.py are initial settings and need testing with the intended people and lighting.

## Hosted version

Vercel production runs Python 3.12 in Mumbai. The employee scanner and administrator dashboard use separate logins. Use a supervised device and close the private browser window when finished. It processes uploaded camera frames on the server and keeps a separate SQLite snapshot in private Vercel Blob. Excel downloads are generated on demand. Times use Asia/Kolkata. The hosted and desktop rosters are independent.

The project needs a private store connected via BLOB_READ_WRITE_TOKEN, a PRESENCE_USERNAME login name and a PRESENCE_PASSWORD_HASH secret containing the SHA-256 digest of a randomly generated high-entropy administrator password. Set PRESENCE_SESSION_KEY to an independent random secret for session signing. Use the matching store hostname in hosted.py. Never commit passwords, tokens, or data. Concurrent writes use the snapshot ETag. Refresh and check the log if a write conflicts. This implementation is intended for a small demonstration kiosk. Each scan reads the snapshot, so turn the camera off between users.
