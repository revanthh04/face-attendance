# Presence

Double-click **Start Attendance.command** on this Mac, or run `.venv/bin/python app.py` and open http://127.0.0.1:5055. Keep the server running while using the site. Stop a terminal-launched server with Control+C.

1. Select **Add person**, enter a name and unique ID (letters, digits, hyphens or underscores), then use the camera or a JPG/PNG portrait. Save with only one face visible.
2. Choose **Check in** or **Check out** to start the camera, or use the switch for a preview. Allow camera access. Look directly at the camera in good lighting. Check the displayed name. Unknown faces are ignored. Switching the camera off stops further capture.
3. Choose **Check in** on arrival or **Check out** before leaving, then confirm your name and ID. Stay in view for a second face check. Camera switches and preview scans never mark attendance. Each person can start another session after checking out. Each session has its own row and elapsed time in the log and Excel. Overnight shifts are not supported.
4. Select a date to see that day's entries against the current roster. **Excel · all dates** downloads a snapshot. The automatic copy in `data/Attendance.xlsx` is rebuilt on startup, attendance changes, removal and export. Reopen to refresh it. Save edits to a separate copy.

## Privacy and limits

Enroll only consenting people. Camera frames go to the local Python process. The app keeps face descriptors, names, IDs and records in `data/attendance.sqlite` and does not archive photos. Protect the data directory and any exported copies. Remove permanently deletes the person's template and attendance history from the app. Previously downloaded copies remain.

This is a local prototype for a trusted Mac. Anyone with access to the page can view and change records. There is no anti-spoofing or administrator login. A photograph can trigger a match. Verify important attendance decisions manually.

## Development

Use Python 3.9–3.12. Create an environment with `python3 -m venv .venv`, install with `.venv/bin/python -m pip install -r requirements.txt` and test with `.venv/bin/python -m unittest -v`.

The project follows the webcam attendance workflow from [Vatshayan's example](https://github.com/Vatshayan/Face-recognition-Attendance-System-Project). It uses Flask, SQLite and OpenCV with [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) and [SFace](https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface). Model licenses are in models/. The similarity threshold and ambiguity margin in recognition.py are initial settings and need testing with the intended people and lighting.
