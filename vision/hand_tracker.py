"""Continuous hand tracking for the game.

The camera runs in its own thread for the whole session, so it never misses
what the hand does while the arm is moving. Every frame it records:

  * the wrist height, which is turned into "down" / "up" pump events
  * the gesture (rock / paper / scissors), stored with a timestamp

The game engine then asks two questions:

  wait_for_pumps(...)   "tell me each time the player pumps, until the 3rd one"
  gesture_after(t, w)   "what did the player throw in the w seconds after t?"

Because the gestures are timestamped, the answer is the same no matter how
long the arm took to move in between: the camera and the arm run side by side.
"""
import queue
import sys
import threading
import time
from collections import Counter, deque
from pathlib import Path
import winsound

if __package__ in (None, ""):          # run directly: make the project root importable
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config
from common.moves import PAPER, ROCK, SCISSORS, GUN, DEVIL

# MediaPipe category names -> the game's move names
GESTURE_TO_MOVE = {
    "Closed_Fist": ROCK,
    "Open_Palm": PAPER,
    "Victory": SCISSORS,
    "Pointing_Up": GUN,
    "ILoveYou": DEVIL,
}


class PumpDetector:
    """Turns a stream of wrist heights into "down" and "up" events.

    It works relative to the hand's own movement, not fixed screen lines: a
    "down" fires once the wrist has dropped `delta` below the highest point it
    reached, an "up" once it has risen `delta` above the lowest point. So it
    works wherever the hand is in the picture, and small jitter is ignored.

    Heights are MediaPipe's normalized image y (0 = top of frame, 1 = bottom),
    so moving the hand DOWN makes y bigger.
    """

    def __init__(self, delta):
        self.delta = delta
        self.reset()

    def reset(self):
        self.phase = "up"        # "up": waiting for the hand to go down
        self.extreme = None      # highest point while up, lowest point while down

    def update(self, y):
        """Feed one wrist height (or None if no hand). Returns "down", "up" or None."""
        if y is None:
            return None
        if self.extreme is None:
            self.extreme = y
            return None

        if self.phase == "up":
            self.extreme = min(self.extreme, y)
            if y - self.extreme >= self.delta:
                self.phase, self.extreme = "down", y
                return "down"
        else:
            self.extreme = max(self.extreme, y)
            if self.extreme - y >= self.delta:
                self.phase, self.extreme = "up", y
                return "up"
        return None


def pick_throw(samples, min_run=3):
    """Decide which move the player threw from the gestures seen in a short window.

    During the last pump the hand is usually still a fist and only then opens
    into paper or scissors, so the FINAL stable gesture is what counts: the
    last move seen in at least `min_run` frames in a row. If nothing was that
    stable, fall back to the most common move. None if no move was seen at all.
    """
    last_stable, run_move, run_len = None, None, 0
    for move in samples:
        if move is not None and move == run_move:
            run_len += 1
        else:
            run_move, run_len = move, 1
        if run_move is not None and run_len >= min_run:
            last_stable = run_move
    if last_stable is not None:
        return last_stable

    counts = Counter(m for m in samples if m is not None)
    return counts.most_common(1)[0][0] if counts else None


def find_cameras(max_index=5):
    """Return the camera indexes that actually deliver a frame."""
    import cv2
    working = []
    for i in range(max_index):
        cap = cv2.VideoCapture(i)
        if cap.isOpened() and cap.read()[0]:
            working.append(i)
        cap.release()
    return working


class HandTracker:
    """Owns the camera and the MediaPipe model; runs until close() is called."""

    def __init__(self, camera_index=None, flip=None, show_preview=None, pump_delta=None, show_window=True):
        import cv2                       # imported here so tests and --mock run without them
        import mediapipe as mp
        self._cv2, self._mp = cv2, mp

        self.camera_index = config.CAMERA_INDEX if camera_index is None else camera_index
        self.flip = config.CAMERA_FLIP if flip is None else flip
        self.show_preview = config.SHOW_PREVIEW if show_preview is None else show_preview
        self.show_window = show_window

        self._cap = cv2.VideoCapture(self.camera_index)
        if not self._cap.isOpened() or not self._cap.read()[0]:
            self._cap.release()
            found = find_cameras()
            hint = (f"Cameras that work: {found}. Set CAMERA_INDEX in config.py to one of them."
                    if found else "No camera found at all. Is the webcam plugged in / free?")
            raise RuntimeError(f"Could not open camera {self.camera_index}. {hint}")

        options = mp.tasks.vision.GestureRecognizerOptions(
            base_options=mp.tasks.BaseOptions(
                model_asset_path=str(Path(__file__).parent / "gesture_recognizer.task")),
            running_mode=mp.tasks.vision.RunningMode.VIDEO,   # one result per frame, in order
            num_hands=1,
        )
        self._recognizer = mp.tasks.vision.GestureRecognizer.create_from_options(options)

        self._lock = threading.Lock()
        self._samples = deque(maxlen=600)       # (time, move or None), about 20 s of frames
        self._events = queue.Queue()            # ("down" | "up", time)
        self._detector = PumpDetector(config.PUMP_DELTA if pump_delta is None else pump_delta)
        self._latest = (None, None)             # (wrist_y, move) for the UI
        self._latest_frame = None

        self._running = True
        self._thread = threading.Thread(target=self._loop, name="hand-tracker", daemon=True)
        self._thread.start()

    # ---------- camera thread ----------

    def _loop(self):
        cv2, mp = self._cv2, self._mp
        last_ts = -1
        while self._running:
            ok, frame = self._cap.read()
            if not ok:
                time.sleep(0.01)
                continue
            now = time.monotonic()
            if self.flip is not None:
                frame = cv2.flip(frame, self.flip)

            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            ts = max(int(now * 1000), last_ts + 1)   # MediaPipe needs increasing timestamps
            last_ts = ts
            result = self._recognizer.recognize_for_video(
                mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), ts)

            wrist_y, move = None, None
            if result.hand_landmarks:
                wrist_y = result.hand_landmarks[0][0].y          # landmark 0 = wrist
            if result.gestures:
                top = result.gestures[0][0]
                if top.score >= config.MIN_GESTURE_SCORE:
                    move = GESTURE_TO_MOVE.get(top.category_name)

            with self._lock:
                self._samples.append((now, move))
                self._latest = (wrist_y, move)
                event = self._detector.update(wrist_y)
            if event:
                self._events.put((event, now))

            if self.show_preview:
                self._draw(frame, wrist_y, move)
            self._latest_frame = frame

    def _draw(self, frame, wrist_y, move):
        cv2 = self._cv2
        h, w = frame.shape[:2]
        if wrist_y is not None:
            cv2.line(frame, (0, int(wrist_y * h)), (w, int(wrist_y * h)), (0, 200, 255), 1)
        cv2.putText(frame, f"{move or '-'}  [{self._detector.phase}]", (10, 30),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 255, 0), 2)
        if self.show_window:
            cv2.imshow("Hand tracker", frame)
            cv2.waitKey(1)

    # ---------- used by the game engine ----------

    def wait_for_pumps(self, pumps, on_down=None, on_up=None, timeout=None):
        """Follow the player's countdown as it happens.

        Calls on_down(n) the moment the hand goes down for the n-th time and
        on_up(n) when it comes back up, so the arm can copy each movement.
        Returns the time of the final "down" (when the player throws), or None
        if the player stopped pumping for `timeout` seconds.
        """
        timeout = config.PUMP_TIMEOUT_S if timeout is None else timeout
        with self._lock:                   # start fresh: forget old pumps
            self._detector.reset()
            while not self._events.empty():
                self._events.get_nowait()

        downs = 0
        while True:
            try:
                kind, t = self._events.get(timeout=timeout)   # timeout restarts after every move
            except queue.Empty:
                return None
            if kind == "down":
                downs += 1
                print(f"Pump {downs}: ding", flush=True)
                sound_path = Path(__file__).with_name("bell.wav")
                winsound.PlaySound(
                    str(sound_path),
                    winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT,
                )
                if on_down:
                    on_down(downs)
                if downs >= pumps:
                    return t
            elif on_up:
                on_up(downs)

    def gesture_after(self, start, window=None):
        """The move the player threw between `start` and `start + window` (monotonic time).

        Waits until that window has been recorded, then decides from the frames
        in it. It doesn't matter if the caller was busy moving the arm meanwhile.
        """
        window = config.CAPTURE_WINDOW_S if window is None else window
        end = start + window
        while time.monotonic() < end + 0.03:
            time.sleep(0.01)
        with self._lock:
            moves = [m for t, m in self._samples if start <= t <= end]
        return pick_throw(moves)

    def read_gesture(self, hold_s=None, timeout=None):
        """Old-style capture: wait until one move is held for `hold_s` seconds."""
        hold_s = config.HOLD_TO_LOCK_S if hold_s is None else hold_s
        timeout = config.CAPTURE_TIMEOUT_S if timeout is None else timeout
        start = time.monotonic()
        while time.monotonic() - start < timeout:
            now = time.monotonic()
            with self._lock:
                recent = [m for t, m in self._samples if t >= max(start, now - hold_s)]
            if (recent and recent[0] is not None and all(m == recent[0] for m in recent)
                    and now - start >= hold_s):
                return recent[0]
            time.sleep(0.02)
        return None

    def latest(self):
        """(wrist_y, move) from the newest frame, for a live display."""
        with self._lock:
            return self._latest

    def latest_frame(self):
        """Newest camera frame (BGR), so the UI can show it without opening the camera again."""
        return self._latest_frame

    def close(self):
        self._running = False
        self._thread.join(timeout=2)
        self._cap.release()
        self._recognizer.close()
        if self.show_preview:
            self._cv2.destroyAllWindows()


if __name__ == "__main__":
    # Quick check without the arm or the game:  python vision/hand_tracker.py
    # Pump your fist: every down/up is printed, and the throw after the 3rd pump.
    tracker = HandTracker(show_preview=True)
    print(f"Camera {tracker.camera_index} open. Pump 3 times, throw on the third (Ctrl+C to quit).")
    try:
        while True:
            t = tracker.wait_for_pumps(
                config.COUNTDOWN_PUMPS,
                on_down=lambda n: print(f"  down {n}"),
                on_up=lambda n: print(f"  up {n}"),
                timeout=30)
            if t is None:
                print("No pumping seen, waiting again...")
                continue
            print("You threw:", tracker.gesture_after(t))
    except KeyboardInterrupt:
        pass
    finally:
        tracker.close()
