"""
============================================================
SCHOOL'S BEST FRIEND — Standalone CV Monitor
============================================================
Run this separately from the Flask server.
Opens your webcam, calibrates, and beeps when it detects
suspicious behavior (head turning, face gone, multiple faces).
 
SETUP:
    pip install opencv-python mediapipe numpy
 
    curl -o face_landmarker.task https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/latest/face_landmarker.task
 
RUN:
    python run_monitor.py
 
CONTROLS:
    'c' = calibrate (look straight at camera)
    's' = start monitoring
    'p' = pause
    'r' = show report
    'q' = quit
============================================================
"""
 
import cv2
import mediapipe as mp
from mediapipe.tasks import python
from mediapipe.tasks.python import vision
import numpy as np
import time
import os
import platform
import threading
from datetime import datetime
 
 
# ==================== CONFIG ====================
 
CAMERA_INDEX = 0
CALIBRATION_DURATION = 3.0
 
# Thresholds (degrees of head turn from baseline)
# Yaw = left/right turning (very sensitive — catch even quick peeks)
YAW_WARNING = 12
YAW_ALERT = 20
# Pitch = up/down tilt (very high threshold — students look down to write)
PITCH_WARNING = 45
PITCH_ALERT = 60
 
# Timing (seconds)
GLANCE_IGNORE = 0.5    # only ignore turns under half a second
WARNING_TIME = 1.0      # 1 second of turning = warning + beep
ALERT_TIME = 2.5        # 2.5 seconds = red alert + urgent beep
FACE_GONE_TIME = 8.0    # face missing this long = flag (higher for paper tests)
 
 
# ==================== BEEP ====================
 
def beep(times=1, urgent=False):
    """
    Play a beep sound. Works on Mac, Windows, and Linux.
    urgent=True plays a louder/longer beep.
    """
    system = platform.system()
 
    for i in range(times):
        if system == "Darwin":  # Mac
            if urgent:
                os.system("afplay /System/Library/Sounds/Sosumi.aiff &")
            else:
                os.system("afplay /System/Library/Sounds/Ping.aiff &")
        elif system == "Windows":
            import winsound
            if urgent:
                winsound.Beep(1500, 500)
            else:
                winsound.Beep(800, 300)
        else:  # Linux
            print("\a", end="", flush=True)
 
        if i < times - 1:
            time.sleep(0.3)
 
 
def beep_async(times=1, urgent=False):
    """Beep without blocking the main loop."""
    t = threading.Thread(target=beep, args=(times, urgent), daemon=True)
    t.start()
 
 
# ==================== HEAD POSE ====================
 
def get_head_angles(face_landmarks, w, h):
    """Calculate yaw and pitch from face landmarks using solvePnP."""
    indices = [1, 33, 263, 61, 291, 199]
 
    image_points = []
    for idx in indices:
        lm = face_landmarks[idx]
        image_points.append([lm.x * w, lm.y * h])
    image_points = np.array(image_points, dtype=np.float64)
 
    model_points = np.array([
        [0.0, 0.0, 0.0],
        [-30.0, -30.0, -30.0],
        [30.0, -30.0, -30.0],
        [-25.0, 30.0, -20.0],
        [25.0, 30.0, -20.0],
        [0.0, 55.0, -10.0]
    ], dtype=np.float64)
 
    focal = float(w)
    cam_matrix = np.array([
        [focal, 0, w / 2],
        [0, focal, h / 2],
        [0, 0, 1]
    ], dtype=np.float64)
 
    ok, rvec, tvec = cv2.solvePnP(
        model_points, image_points, cam_matrix, np.zeros((4, 1))
    )
    if not ok:
        return None, None
 
    rmat, _ = cv2.Rodrigues(rvec)
    proj = np.hstack((rmat, tvec))
    _, _, _, _, _, _, angles = cv2.decomposeProjectionMatrix(proj)
 
    return angles[1][0], angles[0][0]  # yaw, pitch
 
 
# ==================== MAIN ====================
 
def main():
    # Load model
    script_dir = os.path.dirname(os.path.abspath(__file__))
    model_path = os.path.join(script_dir, "face_landmarker.task")
 
    if not os.path.exists(model_path):
        print("ERROR: face_landmarker.task not found!")
        print("Download it with:")
        print("  curl -o face_landmarker.task https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/latest/face_landmarker.task")
        return
 
    base_options = python.BaseOptions(model_asset_path=model_path)
    options = vision.FaceLandmarkerOptions(
        base_options=base_options,
        running_mode=vision.RunningMode.VIDEO,
        num_faces=3,
        min_face_detection_confidence=0.5,
        min_tracking_confidence=0.5,
        output_face_blendshapes=False,
        output_facial_transformation_matrixes=False,
    )
    landmarker = vision.FaceLandmarker.create_from_options(options)
 
    # Open camera
    cap = cv2.VideoCapture(CAMERA_INDEX)
    if not cap.isOpened():
        print("ERROR: Could not open webcam")
        return
 
    print("\n=== SCHOOL'S BEST FRIEND — CV Monitor ===")
    print("Press 'c' to calibrate, then 's' to start monitoring\n")
 
    # State
    frame_count = 0
    calibrated = False
    monitoring = False
    cal_readings = []
    baseline_yaw = 0.0
    baseline_pitch = 0.0
 
    # Calibration timer
    cal_active = False
    cal_start = 0
 
    # Head turn tracking
    turn_start = None
    turn_warned = False
    turn_alerted = False
 
    # Face gone tracking
    gone_start = None
    gone_beeped = False
 
    # Multi-face cooldown
    multi_face_last_beep = 0
 
    # Incident log
    incidents = []
    session_start = None
    status = "Press 'c' to calibrate"
    status_color = (200, 200, 200)
 
    while True:
        ret, frame = cap.read()
        if not ret:
            continue
 
        frame = cv2.flip(frame, 1)
        h, w = frame.shape[:2]
        now = time.time()
 
        # Detect faces
        frame_count = frame_count + 1
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        result = landmarker.detect_for_video(mp_img, frame_count * 33)
        face_count = len(result.face_landmarks)
 
        # --- CALIBRATION ---
        if cal_active:
            elapsed = now - cal_start
            if elapsed < CALIBRATION_DURATION:
                if face_count >= 1:
                    yaw, pitch = get_head_angles(result.face_landmarks[0], w, h)
                    if yaw is not None:
                        cal_readings.append((yaw, pitch))
                remaining = round(CALIBRATION_DURATION - elapsed, 1)
                status = "Calibrating... " + str(remaining) + "s"
                status_color = (255, 200, 0)
                cv2.putText(frame, "Look down at your paper",
                            (100, 240), cv2.FONT_HERSHEY_SIMPLEX,
                            0.8, (255, 200, 0), 2)
            else:
                cal_active = False
                if len(cal_readings) >= 5:
                    yaw_sum = 0
                    pitch_sum = 0
                    for y, p in cal_readings:
                        yaw_sum = yaw_sum + y
                        pitch_sum = pitch_sum + p
                    baseline_yaw = yaw_sum / len(cal_readings)
                    baseline_pitch = pitch_sum / len(cal_readings)
                    calibrated = True
                    beep_async(1)
                    status = "Calibrated! Press 's' to start"
                    status_color = (0, 255, 0)
                    print("Calibration done! Press 's' to start monitoring.")
                else:
                    status = "Calibration failed — try again"
                    status_color = (0, 0, 255)
                    print("Failed — not enough face data. Press 'c' to retry.")
                cal_readings = []
 
        # --- MONITORING ---
        elif monitoring:
 
            # CHECK 1: No face
            if face_count == 0:
                if gone_start is None:
                    gone_start = now
                    gone_beeped = False
                gone_dur = now - gone_start
 
                if gone_dur > FACE_GONE_TIME and not gone_beeped:
                    beep_async(2, urgent=True)
                    gone_beeped = True
                    incidents.append({
                        "time": datetime.now().strftime("%H:%M:%S"),
                        "type": "face_gone",
                        "detail": str(round(gone_dur, 1)) + "s"
                    })
                    status = "ALERT: Face not visible!"
                    status_color = (0, 0, 255)
                    print("ALERT: Face gone for " + str(round(gone_dur, 1)) + "s")
                elif gone_dur > GLANCE_IGNORE:
                    status = "WARNING: Face missing..."
                    status_color = (0, 165, 255)
 
                turn_start = None
                turn_warned = False
                turn_alerted = False
 
            else:
                gone_start = None
                gone_beeped = False
 
                # CHECK 2: Multiple faces
                if face_count > 1:
                    if (now - multi_face_last_beep) > 10.0:
                        beep_async(3, urgent=True)
                        multi_face_last_beep = now
                        incidents.append({
                            "time": datetime.now().strftime("%H:%M:%S"),
                            "type": "multi_face",
                            "detail": str(face_count) + " faces"
                        })
                        print("ALERT: " + str(face_count) + " faces detected!")
 
                    status = "ALERT: " + str(face_count) + " faces!"
                    status_color = (0, 0, 255)
 
                    for fl in result.face_landmarks:
                        draw_box(frame, fl, w, h, (0, 0, 255))
 
                # CHECK 3: Head pose
                else:
                    face = result.face_landmarks[0]
                    yaw, pitch = get_head_angles(face, w, h)
 
                    if yaw is not None:
                        yaw_dev = abs(yaw - baseline_yaw)
                        pitch_dev = abs(pitch - baseline_pitch)
 
                        direction = ""
                        if yaw - baseline_yaw > YAW_WARNING:
                            direction = "RIGHT"
                        elif baseline_yaw - yaw > YAW_WARNING:
                            direction = "LEFT"
                        elif pitch - baseline_pitch > PITCH_WARNING:
                            direction = "DOWN"
                        elif baseline_pitch - pitch > PITCH_WARNING:
                            direction = "UP"
 
                        is_turned = (yaw_dev > YAW_WARNING or
                                     pitch_dev > PITCH_WARNING)
 
                        if is_turned:
                            if turn_start is None:
                                turn_start = now
                                turn_warned = False
                                turn_alerted = False
 
                            dur = now - turn_start
 
                            if dur < GLANCE_IGNORE:
                                status = "OK"
                                status_color = (0, 255, 0)
                                draw_box(frame, face, w, h, (0, 255, 0))
 
                            elif dur < WARNING_TIME:
                                status = "Looking " + direction + "..."
                                status_color = (0, 200, 255)
                                draw_box(frame, face, w, h, (0, 200, 255))
 
                            elif dur < ALERT_TIME:
                                if not turn_warned:
                                    beep_async(1)
                                    turn_warned = True
                                    incidents.append({
                                        "time": datetime.now().strftime("%H:%M:%S"),
                                        "type": "head_turn",
                                        "detail": direction + " " + str(round(yaw_dev, 1)) + " deg"
                                    })
                                    print("WARNING: Head turned " + direction)
 
                                status = "WARNING: Turned " + direction
                                status_color = (0, 165, 255)
                                draw_box(frame, face, w, h, (0, 165, 255))
 
                            else:
                                if not turn_alerted:
                                    beep_async(2, urgent=True)
                                    turn_alerted = True
                                    incidents.append({
                                        "time": datetime.now().strftime("%H:%M:%S"),
                                        "type": "head_turn_alert",
                                        "detail": direction + " " + str(round(yaw_dev, 1)) + " deg, " + str(round(dur, 1)) + "s"
                                    })
                                    print("ALERT: Sustained turn " + direction + "!")
 
                                status = "ALERT: Sustained turn!"
                                status_color = (0, 0, 255)
                                draw_box(frame, face, w, h, (0, 0, 255))
 
                        else:
                            # Facing forward — all good
                            turn_start = None
                            turn_warned = False
                            turn_alerted = False
                            status = "FOCUSED"
                            status_color = (0, 255, 0)
                            draw_box(frame, face, w, h, (0, 255, 0))
 
                        # Show angles
                        angle_txt = "Yaw: " + str(round(yaw_dev, 1)) + "  Pitch: " + str(round(pitch_dev, 1))
                        cv2.putText(frame, angle_txt, (10, h - 20),
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
        else:
            # Not monitoring, not calibrating
            if calibrated:
                status = "Calibrated — press 's' to start"
                status_color = (0, 255, 0)
 
        # --- DRAW OVERLAY ---
        overlay = frame.copy()
        cv2.rectangle(overlay, (0, 0), (w, 60), (30, 30, 30), -1)
        cv2.addWeighted(overlay, 0.7, frame, 0.3, 0, frame)
 
        cv2.putText(frame, status, (10, 25),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, status_color, 2)
 
        # Score
        if monitoring:
            score = max(0, 100 - len(incidents) * 5)
            score_txt = "Integrity: " + str(score) + "%"
            sc = (0, 255, 0)
            if score < 80:
                sc = (0, 165, 255)
            if score < 60:
                sc = (0, 0, 255)
            sz = cv2.getTextSize(score_txt, cv2.FONT_HERSHEY_SIMPLEX, 0.7, 2)[0]
            cv2.putText(frame, score_txt, (w - sz[0] - 15, 25),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, sc, 2)
 
        # Controls
        controls = "C=calibrate  S=start  P=pause  R=report  Q=quit"
        cv2.putText(frame, controls, (10, h - 5),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.35, (150, 150, 150), 1)
 
        cv2.imshow("School's Best Friend — Monitor", frame)
 
        # --- KEYS ---
        key = cv2.waitKey(1) & 0xFF
 
        if key == ord('q'):
            break
 
        elif key == ord('c'):
            print("Calibrating... look down at your paper in writing position.")
            cal_active = True
            cal_start = time.time()
            cal_readings = []
            calibrated = False
 
        elif key == ord('s'):
            if not calibrated:
                print("Calibrate first! Press 'c'.")
            elif not monitoring:
                monitoring = True
                session_start = time.time()
                incidents = []
                print("Monitoring STARTED.")
 
        elif key == ord('p'):
            if monitoring:
                monitoring = False
                print("Monitoring PAUSED.")
 
        elif key == ord('r'):
            print("\n" + "=" * 40)
            print("  INTEGRITY REPORT")
            print("=" * 40)
            score = max(0, 100 - len(incidents) * 5)
            print("  Score: " + str(score) + "%")
            print("  Incidents: " + str(len(incidents)))
            for i, inc in enumerate(incidents):
                print("  " + str(i + 1) + ". [" + inc["time"] + "] " +
                      inc["type"] + " — " + inc["detail"])
            print("=" * 40 + "\n")
 
    cap.release()
    cv2.destroyAllWindows()
    print("Monitor closed.")
 
 
def draw_box(frame, landmarks, w, h, color):
    """Draw rectangle around face."""
    xs = [int(lm.x * w) for lm in landmarks]
    ys = [int(lm.y * h) for lm in landmarks]
    pad = 15
    cv2.rectangle(frame,
                  (min(xs) - pad, min(ys) - pad),
                  (max(xs) + pad, max(ys) + pad),
                  color, 2)
 
 
if __name__ == "__main__":
    main()