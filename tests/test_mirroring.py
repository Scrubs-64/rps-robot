"""Tests for the live pump-following round (no camera or arm needed)."""
import config
from game_engine import GameEngine, Scoreboard
from vision.hand_tracker import PumpDetector, pick_throw


# ---------- pump detection ----------

def events_for(heights, delta=0.08):
    det = PumpDetector(delta)
    return [e for e in (det.update(y) for y in heights) if e]


def test_three_pumps_give_down_up_pattern():
    # wrist y: 0.3 = high, 0.5 = low (image y grows downward)
    heights = [0.30, 0.35, 0.42, 0.50, 0.45, 0.38, 0.30,
               0.40, 0.50, 0.40, 0.30, 0.40, 0.50]
    assert events_for(heights) == ["down", "up", "down", "up", "down"]


def test_small_jitter_is_ignored():
    assert events_for([0.40, 0.42, 0.39, 0.43, 0.41, 0.40]) == []


def test_missing_hand_frames_do_not_break_tracking():
    assert events_for([0.30, None, None, 0.45]) == ["down"]


# ---------- reading the throw ----------

def test_throw_is_last_stable_gesture():
    # fist during the pump, then the hand opens into paper
    assert pick_throw(["rock"] * 4 + [None, "paper", "paper", "paper"]) == "paper"


def test_throw_falls_back_to_most_common():
    assert pick_throw(["scissors", None, "scissors", "rock"]) == "scissors"


def test_no_gesture_gives_none():
    assert pick_throw([None, None]) is None


# ---------- engine with a fake tracker ----------

class LogArm:
    def __init__(self, log): self.log = log
    def ready(self): self.log.append("ready")
    def pump(self): self.log.append("timed-pump")
    def pump_down(self): self.log.append("down")
    def pump_up(self): self.log.append("up")
    def show(self, move): self.log.append(f"show:{move}")
    def stop(self): self.log.append("stop")


class FakeTracker:
    """Plays back a scripted countdown, calling the engine's callbacks like the real tracker."""
    def __init__(self, log, rounds):
        self.log, self.rounds = log, list(rounds)   # each: (completes_countdown, throw)

    def wait_for_pumps(self, pumps, on_down=None, on_up=None, timeout=None):
        completes, self._throw = self.rounds.pop(0)
        if not completes:
            on_down(1)                  # player started but stopped
            return None
        for n in range(1, pumps + 1):
            self.log.append("player-down")
            on_down(n)
            if n < pumps:
                self.log.append("player-up")
                on_up(n)
        return 123.0

    def gesture_after(self, start, window=None):
        self.log.append("capture")
        return self._throw


class FixedPicker:
    def __init__(self, log): self.log = log
    def choose_move(self, history):
        self.log.append("commit")
        return "rock"


def make_engine(log, rounds):
    return GameEngine(LogArm(log), FakeTracker(log, rounds), FixedPicker(log), Scoreboard(3))


def test_arm_follows_each_pump_and_throws_on_the_third():
    log = []
    engine = make_engine(log, [(True, "paper")])
    engine.start_game()
    log.clear()
    engine.play_round()

    assert log == ["commit", "up",
                   "player-down", "down", "player-up", "up",
                   "player-down", "down", "player-up", "up",
                   "player-down", "down",
                   "show:rock", "capture", "ready"]
    status = engine.get_status()
    assert status["last_result"] == "player"
    assert status["state"] == "READY"


def test_unfinished_countdown_retries_without_revealing():
    log = []
    engine = make_engine(log, [(False, None), (True, "scissors")])
    engine.start_game()
    engine.play_round()
    assert log.count("commit") == 1
    assert log.index("commit") < log.index("show:rock")
    assert engine.get_status()["last_result"] == "arm"


def test_unreadable_throw_voids_round_after_reveal():
    log = []
    engine = make_engine(log, [(True, None)])
    engine.start_game()
    engine.play_round()
    status = engine.get_status()
    assert status["last_result"] is None
    assert status["state"] == "READY"
    assert status["round"] == 0
    assert (status["player_score"], status["arm_score"], status["draws"]) == (0, 0, 0)


def test_countdown_never_done_voids_round():
    log = []
    engine = make_engine(log, [(False, None)] * (config.MAX_RETRIES + 1))
    engine.start_game()
    engine.play_round()
    assert engine.get_status()["state"] == "READY"
    assert not any(e.startswith("show") for e in log)
