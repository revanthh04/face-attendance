from pathlib import Path
from threading import Lock

import cv2
import numpy as np

MODELS = Path(__file__).parent / "models"
detector = cv2.FaceDetectorYN.create(str(MODELS / "yunet.onnx"), "", (320, 320), 0.85)
recognizer = cv2.FaceRecognizerSF.create(str(MODELS / "sface.onnx"), "")
lock = Lock()


def head_offset(face):
    # Project nose displacement onto the eye line, independent of scale and roll.
    eye_a, eye_b, nose = face[4:10].reshape(3, 2)
    axis = eye_b - eye_a
    return float((nose - (eye_a + eye_b)/2) @ axis / max(float(axis @ axis), 1))


def extract(image):
    """Return normalized bounding boxes and unit-length face descriptors."""
    height, width = image.shape[:2]
    scale = min(1, 960 / max(width, height))
    if scale < 1:
        image = cv2.resize(image, None, fx=scale, fy=scale)
    height, width = image.shape[:2]
    results = []
    with lock:
        detector.setInputSize((width, height))
        _, faces = detector.detect(image)
        if faces is None:
            return []
        for face in faces:
            if min(face[2:4]) < 60:
                continue
            crop = recognizer.alignCrop(image, face)
            vector = recognizer.feature(crop).flatten()
            vector /= max(np.linalg.norm(vector), 1e-8)
            box = (face[:4] / [width, height, width, height]).tolist()
            results.append((box, vector, head_offset(face)))
    return results


def identify(vector, students):
    scores = sorted(((float(vector @ np.frombuffer(s["face"], np.float32)), s)
                     for s in students), key=lambda pair: pair[0], reverse=True)
    if not scores or scores[0][0] < 0.48:
        return None
    if len(scores) > 1 and scores[0][0] - scores[1][0] < 0.06:
        return None
    return scores[0][1]
