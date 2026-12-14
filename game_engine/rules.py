def decide_winner(player_move, arm_move, rules):
    """Return 'player', 'arm' or 'draw'. Raise ValueError if a move is not part of this mode."""
    if player_move not in rules:
        raise ValueError(f"Invalid player move: {player_move}")
    if arm_move not in rules:
        raise ValueError(f"Invalid arm move: {arm_move}")

    if player_move == arm_move:
        return "draw"
    if arm_move in rules[player_move]:
        return "player"
    return "arm"