import random
from collections import Counter

from common.moves import counters_to, moves_in
from game_engine.pickers.base import MovePicker


class FrequencyPicker(MovePicker):
    """Predicts that the player repeats their favorite move and plays a move that beats it."""

    def __init__(self, min_history=3, window=10):
        self.min_history = min_history  # rounds to watch before trusting the pattern
        self.window = window            # only the last `window` moves count

    def choose_move(self, history, rules):
        if len(history) < self.min_history:
            return random.choice(moves_in(rules))

        counts = Counter(history[-self.window:])
        top_count = max(counts.values())
        favorites = [move for move, n in counts.items() if n == top_count]   # ties: pick randomly
        predicted = random.choice(favorites)

        # Normal mode: one move beats it. Advanced mode: two do, so pick one of them at random.
        return random.choice(counters_to(predicted, rules))