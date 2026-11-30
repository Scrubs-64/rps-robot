ROUNDS_TO_WIN = None      # None = ask at start
COUNTDOWN_PUMPS = 3
CAPTURE_TIMEOUT_S = 3.0   # old hold-to-lock capture only
MAX_RETRIES = 3
DEFAULT_MODE = "random"

# Arm
ARM_HOST = "192.168.4.1"
ARM_USE_SERIAL = True     # True for USB-C
SERIAL_PORT = "COM3"      # arm's port

# Camera
CAMERA_INDEX = 1          # 0 = first webcam; run python vision/hand_tracker.py to test
CAMERA_FLIP = None        # None = camera looks at the hand from the side (needed for pumping);
                          # 0 = flip upside-down (camera lying on the table facing up)
SHOW_PREVIEW = True       # show the camera window with the detected move and pump phase

# Following the player's pumps
PUMP_DELTA = 0.08         # how far the wrist must move (fraction of frame height) to count as down/up
PUMP_TIMEOUT_S = 8.0      # give up on the countdown if the hand doesn't move for this long
CAPTURE_WINDOW_S = 0.5    # after the 3rd "down", look at this many seconds of frames to read the throw.
                          # Longer = more forgiving of a late throw, but more time to react to the arm
MIN_GESTURE_SCORE = 0.5   # ignore MediaPipe guesses below this confidence
HOLD_TO_LOCK_S = 1.0      # old hold-to-lock capture only

ARM_USE_SERIAL = False
ARM_HOST = "192.168.4.1"