ROCK = "rock"
PAPER = "paper"
SCISSORS = "scissors"
GUN = "gun"
DEVIL = "devil"

# A rule set says, for every move, which moves it beats.
NORMAL_RULES = {
    ROCK: (SCISSORS,),
    PAPER: (ROCK,),
    SCISSORS: (PAPER,),
}

ADVANCED_RULES = {
    ROCK: (SCISSORS, DEVIL),
    PAPER: (ROCK, GUN),
    SCISSORS: (PAPER, GUN),
    GUN: (ROCK, DEVIL),
    DEVIL: (SCISSORS, PAPER),
}

# The names the UI sends to the engine
RULES_BY_MODE = {
    "Normal": NORMAL_RULES,
    "Advanced": ADVANCED_RULES,
}


def get_rules(mode):
    """Return the rule set for a game mode name: "Normal" or "Advanced"."""
    if mode not in RULES_BY_MODE:
        raise ValueError(f"Unknown game mode: {mode!r} (expected 'Normal' or 'Advanced')")
    return RULES_BY_MODE[mode]


def moves_in(rules):
    """All moves allowed in this rule set."""
    return tuple(rules)


def counters_to(move, rules):
    """Every move in the rule set that beats `move` (one in normal mode, two in advanced)."""
    return tuple(m for m, beaten in rules.items() if move in beaten)