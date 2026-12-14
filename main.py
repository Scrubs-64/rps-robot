"""Entry point: connects the arm, the camera, the game engine and the scoreboard, then plays.

Run it from the project root (venv active):

    python main.py --mock                       # fake arm, you type your move
    python main.py --mock-arm                   # real camera, fake arm: test the pump tracking
    python main.py                              # real arm and real camera
    python main.py --mode adaptive --rounds 5   # harder opponent, first to 5 wins

With the real camera the arm follows your hand: pump three times, the arm goes
down and up with you, and on the third pump you both throw at the same moment.

main.py is the ONLY place that knows which arm and which camera are used.
"""

import argparse
import config
from game_engine import GameEngine, Scoreboard
from game_engine.pickers import make_picker
from UI.scoreboard_ui import StartScreen, GameUI
from PySide6.QtWidgets import QApplication

RESULT_TEXT = {
    "player": "You win this round!",
    "arm": "The arm wins this round.",
    "draw": "It's a draw.",
}

def build_devices(mock, mock_arm=False):
    """Return (arm, vision). Imports are inside the function so that a missing
    camera or arm library only matters when that mode is actually used."""
    from arm_controller import MockArm
    if mock:
        from vision import KeyboardVision
        return MockArm(), KeyboardVision()

    from vision.hand_tracker import HandTracker
    vision = HandTracker(show_preview=True, show_window=False)# camera starts now and keeps running
    if mock_arm:
        return MockArm(), vision
    try:
        from arm_controller.roarm_controller import RoArmController
        arm = RoArmController(config.ARM_HOST, config.ARM_USE_SERIAL, config.SERIAL_PORT)
    except Exception:
        vision.close()                         # don't leave the camera open
        raise
    return arm, vision


def play_match(engine, board, report=print, report_score=None):
    """Play rounds until someone wins the match. Returns False if the engine hit an error."""
    report("Getting the arm ready...")
    engine.start_game()
    report(f"First to {board.rounds_to_win} wins.")

    rounds_played = 0
    status = engine.get_status()
    while status["state"] == "READY":
        if QThread.currentThread().isInterruptionRequested():
            return False
        report(f"--- Round {rounds_played + 1} ---")
        if hasattr(engine.vision, "wait_for_pumps"):
            report("Pump your fist 3 times, throw on the third.")
        engine.play_round()
        status = engine.get_status()

        if status["state"] == "ERROR":
            report(f"Stopped because of an error: {status['error']}")
            return False

        if status["last_result"] is None:          #round cancelled, nothing was scored
            report(status["error"] or "Round cancelled.")
            continue

        rounds_played += 1
        if report_score is not None:
            report_score(status["player_score"], status["arm_score"])

        report(
            f"You: {status['last_player_move']}   Arm: {status['last_arm_move']}\n"
            f"{RESULT_TEXT[status['last_result']]}\n"
            f"Score: You {status['player_score']} - Arm {status['arm_score']} "
            f"(draws: {status['draws']})"
        )
        QThread.msleep(1500)

    report("You won the match!" if board.match_winner() == "player" else "The arm won the match.")
    return True

from PySide6.QtCore import QThread, Signal

class MatchWorker(QThread):
    progress = Signal(str)
    score_changed = Signal(int, int)

    def __init__(self, engine, board):
        super().__init__()
        self.engine = engine
        self.board = board

    def run(self):
        self.score_changed.emit(0, 0)
        play_match(
            self.engine,
            self.board,
            report=self.progress.emit,
            report_score=self.score_changed.emit,
        )

def main():
    parser = argparse.ArgumentParser(description="Rock Paper Scissors robot arm")
    parser.add_argument("--mock", action="store_true",
                        help="use a fake arm and keyboard input instead of the real hardware")
    parser.add_argument("--mock-arm", action="store_true",
                        help="use the real camera but a fake arm (test the hand tracking)")
    parser.add_argument("--mode", default=config.DEFAULT_MODE,
                        choices=["random", "frequency", "adaptive"],
                        help="how the arm picks its moves")
    parser.add_argument("--rounds", type=int, default=config.ROUNDS_TO_WIN,
                        help="rounds needed to win a match")
    args = parser.parse_args()

    try:
        arm, vision = build_devices(args.mock, args.mock_arm)
    except Exception as exc:                       # missing library, port busy, stub not written...
        print(f"Could not start the devices: {type(exc).__name__}: {exc}")
        print("Tip: run with --mock to play without the arm and camera.")
        return
    
    match_worker = None
    game_ui = None

    def start_match(rounds_to_win, mode):
        nonlocal match_worker

        if match_worker is not None and match_worker.isRunning():
            return

        board = Scoreboard(rounds_to_win)
        engine = GameEngine(
            arm=arm,
            vision=vision,
            picker=make_picker(args.mode),
            scoreboard=board,
            mode = mode
        )
        match_worker = MatchWorker(engine, board)
        game_ui.playAgainButton.hide()
        game_ui.quit.show()
        match_worker.progress.connect(game_ui.set_game_text)
        match_worker.score_changed.connect(game_ui.set_scores)
        match_worker.finished.connect(game_ui.playAgainButton.show)
        match_worker.start()

    def open_game(rounds_to_win, mode):
        nonlocal game_ui

        game_ui = GameUI(rounds_to_win, mode, vision)
        game_ui.quit.clicked.connect(app.quit)
        game_ui.playAgainButton.clicked.connect(
            lambda checked=False: start_match(rounds_to_win, mode)
        )

        game_ui.show()
        start_screen.startScreen.close()
        start_match(rounds_to_win, mode)

    try:
        app = QApplication([])
        start_screen = StartScreen(vision)
        start_screen.settings_confirmed.connect(open_game)
        start_screen.show()
        app.exec()
    except KeyboardInterrupt:
        print("\nInterrupted.")
    finally:
        if match_worker is not None:
            match_worker.requestInterruption()
            match_worker.wait()
        for device in (vision, arm):
            close = getattr(device, "close", None)
            if close:
                close()

    print("Bye!")


if __name__ == "__main__":
    main()