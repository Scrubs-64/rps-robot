import time
import config
from game_engine.rules import decide_winner
from game_engine.states import GameState

S = GameState

# Which state is allowed follow which (ERROR is handled by _fail)
ALLOWED = {
    S.IDLE:      {S.READY},
    S.READY:     {S.COMMIT, S.IDLE},
    S.COMMIT:    {S.COUNTDOWN},
    S.COUNTDOWN: {S.CAPTURE, S.RETRY, S.READY},  # RETRY/READY = player never finished pumping
    S.CAPTURE:   {S.REVEAL, S.RETRY, S.READY},   # READY = round voided
    S.RETRY:     {S.COUNTDOWN},
    S.REVEAL:    {S.RESULT, S.READY},            # READY = arm already showed, throw unreadable
    S.RESULT:    {S.READY, S.GAME_OVER},
    S.GAME_OVER: {S.IDLE},
    S.ERROR:     {S.IDLE},
}


class GameEngine:
    def __init__(self, arm, vision, picker, mode, scoreboard, logger=None):
        self.arm = arm
        self.vision = vision
        self.picker = picker
        self.scoreboard = scoreboard
        self.logger = logger
        self.mode = mode

        self.state = S.IDLE
        self.history = []             #player's moves, oldest first
        self.round_number = 0
        self._committed_move = None   #private: hidden until the reveal
        self.last_player_move = None
        self.last_arm_move = None     #filled only AFTER the reveal
        self.last_result = None
        self.error = None

    #public API
    def start_game(self):
        self.scoreboard.reset()
        self.history.clear()
        self.round_number = 0
        self._committed_move = None
        self.last_player_move = None
        self.last_arm_move = None
        self.last_result = None
        self.error = None
        self.state = S.IDLE            #allow restarting from any state (smart)
        self.arm.ready()
        self._set_state(S.READY)

    def play_round(self):
        if self.state != S.READY:
            raise RuntimeError(f"Cannot play a round in state {self.state.name}")
        try:
            self._play_round()
        except Exception as exc:       #device failure, illegal stuff...
            self._fail(f"{type(exc).__name__}: {exc}")

    def reset(self):
        self._committed_move = None
        self.error = None
        self.state = S.IDLE

    def get_status(self):
        return {
            "state": self.state.name,
            "round": self.round_number,
            "player_score": self.scoreboard.player_score,
            "arm_score": self.scoreboard.arm_score,
            "draws": self.scoreboard.draws,
            "last_player_move": self.last_player_move,
            "last_arm_move": self.last_arm_move,   #never the committed move!!
            "last_result": self.last_result,
            "match_winner": self.scoreboard.match_winner(),
            "error": self.error,
        }

    #internals
    def _set_state(self, new_state):
        if new_state not in ALLOWED[self.state]:
            raise RuntimeError(f"Illegal transition {self.state.name} -> {new_state.name}")
        self.state = new_state

    def _fail(self, message):
        self.error = message
        self._committed_move = None
        self.state = S.ERROR
        try:
            self.arm.stop()
        except Exception:
            pass                       #there is nothing we can do...

    def _play_round(self):
        self.round_number += 1
        self.last_player_move = None
        self.last_arm_move = None
        self.last_result = None
        self.error = None

        #1. COMMIT:the arm decides BEFORE the camera is ever read
        self._set_state(S.COMMIT)
        self._committed_move = self.picker.choose_move(self.history)
        commit_time = time.time()

        if hasattr(self.vision, "wait_for_pumps"):
            self._mirrored_round(commit_time)
        else:
            self._timed_round(commit_time)

    def _mirrored_round(self, commit_time):
        """The arm copies the player's pumps live and throws on the same beat.

        The camera keeps running in its own thread the whole time, so the arm
        moving never makes it miss a frame.
        """
        for attempt in range(config.MAX_RETRIES + 1):
            if attempt > 0:
                self._set_state(S.RETRY)
            self._set_state(S.COUNTDOWN)
            self.arm.pump_up()                              # start from the top, like the player
            throw_time = self.vision.wait_for_pumps(
                config.COUNTDOWN_PUMPS,
                on_down=lambda n: self.arm.pump_down(),
                on_up=lambda n: self.arm.pump_up(),
                timeout=config.PUMP_TIMEOUT_S,
            )
            if throw_time is None:                          # player stopped pumping; nothing shown yet
                print("Pump with your hand to start the countdown...")
                continue                                    # next attempt goes COUNTDOWN -> RETRY

            #3rd pump down: player throws now, so does the arm
            self._set_state(S.CAPTURE)
            capture_time = time.time()
            self._set_state(S.REVEAL)
            self.arm.show(self._committed_move)
            arm_move = self._detect_actual_arm_move()
            player_move = self.vision.gesture_after(throw_time, config.CAPTURE_WINDOW_S)
            latency = time.monotonic() - throw_time

            if player_move is None or arm_move is None:
                # The move is already visible; do not score an unreadable gesture.
                reason = "Couldn't read your hand, round cancelled" if player_move is None else "Couldn't identify the arm's measured pose; round cancelled"
                self._void_round(reason)
                return
            self._finish_round(player_move, arm_move, commit_time, capture_time, latency)
            return

        self._void_round("No countdown detected, round cancelled")

    def _timed_round(self, commit_time):
        """Old flow: the arm pumps on a timer, then the camera / keyboard is read."""
        player_move = None
        for attempt in range(config.MAX_RETRIES + 1):
            if attempt > 0:
                self._set_state(S.RETRY)
            self._set_state(S.COUNTDOWN)
            self.arm.pump()
            countdown_end = time.time()
            self._set_state(S.CAPTURE)
            capture_time = time.time()
            player_move = self.vision.read_gesture()
            if player_move is not None:
                break

        if player_move is None:
            self._void_round("No gesture detected, round cancelled")
            return

        self._set_state(S.REVEAL)
        self.arm.show(self._committed_move)
        arm_move = self._detect_actual_arm_move()
        latency = time.time() - countdown_end
        if arm_move is None:
            self._void_round("Couldn't identify the arm's measured pose; round cancelled")
            return
        self._finish_round(player_move, arm_move, commit_time, capture_time, latency)

    def _void_round(self, message):
        """Nothing is scored; the next round gets a fresh commit."""
        self._committed_move = None
        self.round_number -= 1
        self.error = message
        self.arm.ready()
        self._set_state(S.READY)

    def _detect_actual_arm_move(self):
        """Use measured encoder feedback when the hardware supports it.

        Mock/legacy arm implementations fall back to their reported command so
        the existing mock game remains usable; real RoArmController implements
        detect_displayed_move() and never uses that fallback.
        """
        detector = getattr(self.arm, "detect_displayed_move", None)
        if callable(detector):
            return detector()
        return self._committed_move

    def _finish_round(self, player_move, arm_move, commit_time, capture_time, latency):
        self.last_arm_move = arm_move   # measured move, not the intended command

        #5. RESULT
        self._set_state(S.RESULT)
        result = decide_winner(player_move, arm_move)
        self.scoreboard.record(result)
        self.history.append(player_move)
        self.last_player_move = player_move
        self.last_result = result
        if self.logger:
            self.logger.log_round(self.round_number, type(self.picker).__name__,
                                  player_move, arm_move, result,
                                  commit_time, capture_time, latency)
        self._committed_move = None

        #6. Next in line
        if self.scoreboard.match_winner() is not None:
            self._set_state(S.GAME_OVER)
        else:
            self.arm.ready()
            self._set_state(S.READY)
