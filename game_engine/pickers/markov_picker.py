import random
from collections import Counter

from common.moves import counters_to, moves_in
from game_engine.pickers.base import MovePicker


class MarkovPicker(MovePicker):
    """Predicts the player's next move from their LAST move and plays a move that beats it."""

    def __init__(self, min_history=4):
        self.min_history = min_history  # rounds to watch before trusting the pattern

    def choose_move(self, history, rules):
        if len(history) < self.min_history:
            return random.choice(moves_in(rules))

        last_move = history[-1]

        # What did the player throw right after `last_move` in earlier rounds?
        followers = Counter()
        for before, after in zip(history, history[1:]):
            if before == last_move:
                followers[after] += 1

        if not followers:                       # never seen this situation before
            return random.choice(moves_in(rules))

        top_count = max(followers.values())
        likely = [move for move, n in followers.items() if n == top_count]
        predicted = random.choice(likely)

        return random.choice(counters_to(predicted, rules))