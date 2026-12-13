class MovePicker:
    """Base class for every move picker."""

    def choose_move(self, history, rules):
        """Return the arm's next move.

        history: the player's PREVIOUS moves, oldest first (never the current round).
        rules:   the rule set of the current game mode; its keys are the moves that exist.
        """
        raise NotImplementedError("Subclasses must implement choose_move()")