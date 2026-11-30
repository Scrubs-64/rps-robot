from common.moves import PAPER, ROCK, SCISSORS

KEYS = {"r": ROCK, "p": PAPER, "s": SCISSORS}


class KeyboardVision:
    """Stands in for the camera in --mock mode: you type your move."""

    def read_gesture(self):
        text = input("Your move (r = rock, p = paper, s = scissors, q = quit): ").strip().lower()
        if text == "q":
            raise KeyboardInterrupt
        return KEYS.get(text)          # anything else counts as "no gesture detected"
