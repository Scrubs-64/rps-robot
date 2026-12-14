import random

from common.moves import moves_in
from game_engine.pickers.base import MovePicker


class RandomPicker(MovePicker):
    def choose_move(self, history, rules):
        return random.choice(moves_in(rules))