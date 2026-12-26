"""BACK END: questions the screens ask about a room. Pure Python, no Streamlit."""

import time

from .models import Card, Suit, legal_cards, trick_winner

# How long each device shows a finished trick (Continue skips it).
TRICK_PAUSE_SECONDS = 10
ROUND_PAUSE_SECONDS = 30


def active_pause(state: dict, seen: str | None = None) -> dict | None:
    """The finished trick still on show, unless it timed out or was skipped."""
    pause = state.get("pause")
    if not pause or pause["id"] == seen or time.time() >= pause["at"] + pause["seconds"]:
        return None
    return pause


def round_label(state: dict) -> str:
    index = state["round_index"]
    up = index < state["end_round"] - state["start_round"] + 1
    cards = state["round_sequence"][index]
    return (
        f"Round {index + 1}/{len(state['round_sequence'])} · "
        f"{cards} card{'s' if cards != 1 else ''} · {'▲ Up' if up else '▼ Down'}"
    )


def sorted_hand(state: dict, index: int) -> list[Card]:
    order = list(Suit)
    hand = [Card(Suit(s), int(r)) for s, r in state["hands"].get(str(index), [])]
    return sorted(hand, key=lambda c: (order.index(c.suit), c.rank))


def playable(state: dict, hand: list[Card]) -> list[tuple[str, int]]:
    led = Suit(state["trick_plays"][0]["suit"]) if state["trick_plays"] else None
    return [(c.suit.value, c.rank) for c in legal_cards(hand, led)] if hand else []


def current_winner(state: dict) -> int | None:
    plays = [(p["player_index"], Card(Suit(p["suit"]), p["rank"])) for p in state["trick_plays"]]
    return trick_winner(plays, Suit(state["trump_suit"])) if plays else None


def forbidden_bid(state: dict, index: int) -> int | None:
    """The total the dealer may not bid, or None."""
    if index != state["dealer_index"]:
        return None
    value = state["round_sequence"][state["round_index"]] - sum(state["bids"].values())
    return value if value >= 0 else None


def call_summary(state: dict) -> str:
    diff = sum(state["bids"].values()) - state["round_sequence"][state["round_index"]]
    return "Exactly called" if not diff else f"{'Over' if diff > 0 else 'Under'}called by {abs(diff)}"


def fix_window(state: dict) -> str | None:
    """What the host may correct now.

    "bids": until everyone has played to the first trick (local: until tricks are saved).
    "tricks": last round, until all of the next round's bids are in.
    """
    status = state["status"]
    if status in ("playing", "manual_tricks") and not state.get("trick_history"):
        return "bids"
    if (
        status in ("bidding", "manual_bidding", "complete")
        and state.get("round_results")
        and not state.get("history_saved")
    ):
        return "tricks"
    return None
