# Presence

Double-click **Start Attendance.command** on this Mac, or run `.venv/bin/python app.py` and open http://127.0.0.1:5055. Keep the server running while using the site. Stop a terminal-launched server with Control+C.

Employees open the home page and enter the shared scanner code. Admins open `/admin` and sign in with their username and password. The desktop launcher creates missing credentials in `data/Employee access.txt` and `data/Vercel sign-in.txt`. Under **Today’s overview**, admins can show the employee code for 30 seconds or copy it directly while hidden. Keep the admin file private. Sign out before handing a device to employees. Admin sessions last 30 minutes.

1. As an admin, select **Add person**, enter a name and unique ID (letters, digits, hyphens or underscores), then use the camera or a JPG/PNG portrait. Save with only one face visible.
2. Choose **Check in** or **Check out** to start the camera, or use the switch for a preview. Allow camera access. Look directly at the camera in good lighting. Check the displayed name. Unknown faces are ignored. Switching the camera off stops further capture.
3. Choose **Check in** on arrival or **Check out** before leaving, then confirm your name and ID. Stay in view for a second face check. Camera switches and preview scans never mark attendance. Each person can start another session after checking out. Each session has its own row and elapsed time in the log and Excel. Overnight shifts are not supported.
4. As an admin, select a date to see that day's entries against the current roster. **Excel · all dates** downloads a snapshot. The automatic copy in `data/Attendance.xlsx` is rebuilt on startup, attendance changes, removal and export. Reopen to refresh it. Save edits to a separate copy.

## Privacy and limits

Enroll only consenting people. Camera frames go to the local Python process. The app keeps face descriptors, names, IDs and records in `data/attendance.sqlite` and does not archive photos. Protect the data directory and any exported copies. Remove permanently deletes the person's template and attendance history from the app. Previously downloaded copies remain.

This is a local prototype for a trusted Mac. Only admins can access the roster, enrollment, removal and export. The scanner lacks anti-spoofing. A photograph can trigger a match. Verify important attendance decisions manually.

## Development

Use Python 3.9–3.12. Create an environment with `python3 -m venv .venv`, install with `.venv/bin/python -m pip install -r requirements.txt` and test with `.venv/bin/python -m unittest -v`.

The project follows the webcam attendance workflow from [Vatshayan's example](https://github.com/Vatshayan/Face-recognition-Attendance-System-Project). It uses Flask, SQLite and OpenCV with [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) and [SFace](https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface). Model licenses are in models/. The similarity threshold and ambiguity margin in recognition.py are initial settings and need testing with the intended people and lighting.

## Hosted version

Vercel production runs Python 3.12 in Mumbai. The employee scanner and administrator dashboard use separate logins. Use a supervised device and close the private browser window when finished. It processes uploaded camera frames on the server and keeps a separate SQLite snapshot in private Vercel Blob. Excel downloads are generated on demand. Times use Asia/Kolkata. The hosted and desktop rosters are independent.

The project needs a private store connected via BLOB_READ_WRITE_TOKEN, a PRESENCE_USERNAME login name and a PRESENCE_PASSWORD_HASH secret containing the SHA-256 digest of a randomly generated high-entropy administrator password. Store the current scanner code in the production secret EMPLOYEE_ACCESS_CODE for admin retrieval. Set EMPLOYEE_CODE_HASH to the SHA-256 digest of the random employee code and PRESENCE_SESSION_KEY to an independent random secret for session signing. Use the matching store hostname in hosted.py. Never commit passwords, tokens, or data. Concurrent writes use the snapshot ETag. Refresh and check the log if a write conflicts. This implementation is intended for a small demonstration kiosk. Each scan reads the snapshot, so turn the camera off between users.
