"""BACK END: rules, state and storage (no Streamlit here).

SQLite-backed shared room state for the Streamlit online-play MVP.

SQLite is the low-dependency state store; an optional private-file backup supports cloud recovery.
"""

from __future__ import annotations

import hashlib
import json
import logging
import random
import secrets
import sqlite3
import time
from collections.abc import Callable
from pathlib import Path
from uuid import uuid4

from .backup import GitHubFileBackup
from .engine import Game, RoundResult
from .models import RANKS, Card, Player, Suit, legal_cards, trick_winner
from .names import clean_player_name
from .storage import CSVStore
from .view import ROUND_PAUSE_SECONDS, TRICK_PAUSE_SECONDS, fix_window

ROOM_LOBBY_TTL_SECONDS = 2 * 60 * 60
ROOM_INACTIVE_TTL_SECONDS = 14 * 24 * 60 * 60

PLAYER_COLORS = {
    "Crimson Red": "#DC143C",
    "Ruby Red": "#C2183A",
    "Rose Pink": "#E75480",
    "Hot Pink": "#FF69B4",
    "Coral Pink": "#F08080",
    "Salmon": "#FA8072",
    "Vermilion": "#E34234",
    "Burnt Orange": "#CC5500",
    "Tangerine": "#F28500",
    "Pumpkin Orange": "#FF7518",
    "Amber": "#FFBF00",
    "Golden Yellow": "#E6B800",
    "Mustard": "#D4A017",
    "Lemon Yellow": "#F4E04D",
    "Chartreuse": "#7FFF00",
    "Lime Green": "#7CFC00",
    "Pear Green": "#A8C66C",
    "Olive Green": "#708238",
    "Moss Green": "#8A9A5B",
    "Fern Green": "#4F7942",
    "Kelly Green": "#4CBB17",
    "Emerald Green": "#50C878",
    "Jade Green": "#00A86B",
    "Mint Green": "#98FF98",
    "Seafoam": "#93E9BE",
    "Teal": "#008080",
    "Turquoise": "#40E0D0",
    "Aqua Blue": "#00FFFF",
    "Sky Blue": "#87CEEB",
    "Azure Blue": "#007FFF",
    "Cerulean": "#2A52BE",
    "Cobalt Blue": "#0047AB",
    "Royal Blue": "#4169E1",
    "Sapphire Blue": "#0F52BA",
    "Indigo": "#4B0082",
    "Periwinkle": "#CCCCFF",
    "Lavender": "#B57EDC",
    "Violet": "#8F00FF",
    "Amethyst": "#9966CC",
    "Orchid": "#DA70D6",
    "Magenta": "#FF00FF",
    "Fuchsia": "#D500F9",
    "Plum": "#8E4585",
    "Mauve": "#E0B0FF",
    "Berry": "#990F4B",
    "Raspberry": "#B3446C",
    "Burgundy": "#800020",
    "Maroon": "#800000",
    "Chocolate Brown": "#7B3F00",
    "Cocoa Brown": "#6F4E37",
    "Taupe": "#8B8589",
    "Slate Gray": "#708090",
}

# Keep the saved palette and legacy index mapping stable, but present the
# default choices in a hue-spread order so adjacent players look distinct.
PLAYER_COLOR_DEFAULT_ORDER = (
    "Crimson Red",
    "Chartreuse",
    "Violet",
    "Teal",
    "Amber",
    "Mauve",
    "Pear Green",
    "Indigo",
    "Chocolate Brown",
    "Aqua Blue",
    "Azure Blue",
    "Pumpkin Orange",
    "Hot Pink",
    "Jade Green",
    "Coral Pink",
    "Magenta",
    "Plum",
    "Sky Blue",
    "Taupe",
    "Burgundy",
    "Kelly Green",
    "Seafoam",
    "Mint Green",
    "Fern Green",
    "Cocoa Brown",
    "Amethyst",
    "Cobalt Blue",
    "Raspberry",
    "Lemon Yellow",
    "Periwinkle",
    "Orchid",
    "Mustard",
    "Moss Green",
    "Rose Pink",
    "Maroon",
    "Burnt Orange",
    "Vermilion",
    "Turquoise",
    "Emerald Green",
    "Berry",
    "Tangerine",
    "Fuchsia",
    "Olive Green",
    "Royal Blue",
    "Slate Gray",
    "Ruby Red",
    "Lavender",
    "Salmon",
    "Golden Yellow",
    "Cerulean",
    "Sapphire Blue",
    "Lime Green",
)

# Older rooms used generic labels; retain their display colors when reconnecting.
LEGACY_PLAYER_COLORS = {
    f"Color {index + 1:02d}": color_name for index, color_name in enumerate(PLAYER_COLORS)
}


def canonical_player_color(color_name: str | None) -> str | None:
    """Convert a legacy color label to its current descriptive palette name."""
    return LEGACY_PLAYER_COLORS.get(color_name, color_name)


def player_color_hex(color_name: str | None) -> str:
    """Resolve current or legacy player color names to their display hex value."""
    return PLAYER_COLORS.get(canonical_player_color(color_name), "#68717d")


class OnlineRoomStore:
    def __init__(self, database: str | Path = "data/online_rooms.sqlite3"):
        """Initialize the shared room database and create its table if needed."""
        requested_database = Path(database)
        project_root = Path(__file__).resolve().parents[1]
        self.database = (
            requested_database
            if requested_database.is_absolute()
            else project_root / requested_database
        )
        self.database.parent.mkdir(parents=True, exist_ok=True)
        self.backup = GitHubFileBackup.from_environment()
        if self.backup:
            try:
                self.backup.restore(self.database, "data/online_rooms.sqlite3")
            except Exception:
                logging.exception("Private online room backup restore failed")
        with self._connect() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS rooms (code TEXT PRIMARY KEY, payload TEXT NOT NULL)"
            )
        self._last_cleanup_monotonic = 0.0
        self.cleanup_expired_rooms()

    def _connect(self):
        """Open a SQLite connection with a busy timeout and named columns."""
        db = sqlite3.connect(self.database, timeout=15)
        db.row_factory = sqlite3.Row
        return db

    @staticmethod
    def _hash(pin: str, salt: str) -> str:
        """Hash short PINs with a per-player salt and a deliberately slow KDF."""
        return hashlib.pbkdf2_hmac(
            "sha256", pin.encode("utf-8"), salt.encode("utf-8"), 200_000
        ).hex()

    def create_room(
        self,
        names: list[str],
        start_round: int,
        end_round: int,
        double_max: bool = True,
        player_ids: list[str] | None = None,
        require_pins: bool = True,
        expected_players: int | None = None,
        player_colors: list[str] | None = None,
        game_mode: str = "online",
    ) -> tuple[str, dict[str, str]]:
        """Create an online or local lobby; remaining players join before the host starts."""
        clean = [clean_player_name(name) for name in names]
        if len(clean) < 1 or any(not n for n in clean):
            raise ValueError("Enter the host's username.")
        if expected_players is not None and (expected_players < 2 or expected_players < len(clean)):
            raise ValueError("A game requires at least two player seats.")
        if len({n.casefold() for n in clean}) != len(clean):
            raise ValueError("Player names must be unique.")
        if game_mode not in {"online", "local_scores", "local_pygame"}:
            raise ValueError("Unknown game mode.")
        if start_round < 1 or end_round < start_round:
            raise ValueError("Invalid round range.")
        if expected_players is not None and end_round * expected_players + 1 > 52:
            raise ValueError("The selected round range is too large for that many players.")
        code = secrets.token_hex(3).upper()
        if player_ids is not None and len(player_ids) != len(clean):
            raise ValueError("A stable player ID is required for every player.")
        credentials = {
            name: f"{secrets.randbelow(1_000_000):06d}" if require_pins else "" for name in clean
        }
        selected_colors = player_colors or [
            PLAYER_COLOR_DEFAULT_ORDER[i % len(PLAYER_COLOR_DEFAULT_ORDER)]
            for i in range(len(clean))
        ]
        if len(selected_colors) != len(clean) or any(
            color not in PLAYER_COLORS for color in selected_colors
        ):
            raise ValueError("Choose a valid color for every player.")
        if len(set(selected_colors)) != len(selected_colors):
            raise ValueError("Every player must have a unique color.")
        player_rows = []
        for index, name in enumerate(clean):
            salt = secrets.token_hex(16)
            player_rows.append(
                {
                    "name": name,
                    "color": selected_colors[index],
                    "player_id": player_ids[index] if player_ids else uuid4().hex[:12],
                    "pin_enabled": require_pins,
                    "joined": True,
                    "pin_salt": salt,
                    "pin_hash": self._hash(credentials[name], salt) if require_pins else "",
                }
            )
        payload = {
            "players": player_rows,
            "game_mode": game_mode,
            "expected_players": expected_players,
            "require_pins": require_pins,
            "start_round": start_round,
            "end_round": end_round,
            "double_max": double_max,
            "status": "lobby",
            "created_at": time.time(),
            "last_activity_at": time.time(),
            "round_sequence": [],
            "round_index": 0,
            "dealer_index": 0,
            "scores": {name: 0 for name in clean},
            "hands": {},
            "trump_suit": None,
            "trump_card": None,
            "bids": {},
            "bid_order": [],
            "bid_turn": 0,
            "tricks": {},
            "leader_index": 0,
            "current_turn": 0,
            "trick_plays": [],
            "trick_history": [],
            "round_results": [],
            "game_number": 1,
        }
        with self._connect() as db:
            db.execute("INSERT INTO rooms(code,payload) VALUES (?,?)", (code, json.dumps(payload)))
        self._sync_backup("Create online game room")
        return code, credentials

    def cleanup_expired_rooms(self, now: float | None = None) -> list[str]:
        """Delete abandoned lobbies after 2 hours and inactive rooms after 14 days.

        Legacy rooms without timestamps are treated as newly observed rather than
        being deleted immediately because their original age cannot be recovered.
        """
        current_time = time.time() if now is None else float(now)
        deleted_codes: list[str] = []
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute("SELECT code, payload FROM rooms").fetchall()
            for row in rows:
                original_state = json.loads(row["payload"])
                state = dict(original_state)
                created_at = state.get("created_at")
                last_activity_at = state.get("last_activity_at")
                if not isinstance(created_at, (int, float)):
                    created_at = current_time
                    state["created_at"] = created_at
                if not isinstance(last_activity_at, (int, float)):
                    last_activity_at = created_at
                    state["last_activity_at"] = last_activity_at

                is_lobby = state.get("status") == "lobby"
                expired = (
                    current_time - float(created_at) >= ROOM_LOBBY_TTL_SECONDS
                    if is_lobby
                    else current_time - float(last_activity_at) >= ROOM_INACTIVE_TTL_SECONDS
                )
                if expired:
                    db.execute("DELETE FROM rooms WHERE code=?", (row["code"],))
                    deleted_codes.append(row["code"])
                elif state != original_state:
                    db.execute(
                        "UPDATE rooms SET payload=? WHERE code=?",
                        (json.dumps(state), row["code"]),
                    )
            db.commit()
        self._last_cleanup_monotonic = time.monotonic()
        if deleted_codes:
            self._sync_backup("Remove expired game rooms")
        return deleted_codes

    def _cleanup_if_due(self) -> None:
        if time.monotonic() - self._last_cleanup_monotonic >= 60:
            self.cleanup_expired_rooms()

    def load(self, code: str) -> dict | None:
        """Return a room snapshot, or None if the room code is unknown."""
        self._cleanup_if_due()
        with self._connect() as db:
            row = db.execute("SELECT payload FROM rooms WHERE code=?", (code.upper(),)).fetchone()
        return json.loads(row["payload"]) if row else None

    def list_reconnectable_rooms(self) -> list[dict]:
        """List unfinished rooms and their existing player names for reconnect."""
        self.cleanup_expired_rooms()
        with self._connect() as db:
            rows = db.execute("SELECT code, payload FROM rooms ORDER BY code").fetchall()
        rooms = []
        for row in rows:
            state = json.loads(row["payload"])
            if state.get("status") == "complete":
                continue
            rooms.append(
                {
                    "code": row["code"],
                    "status": state.get("status", "unknown"),
                    "game_mode": state.get("game_mode", "online"),
                    "players": [player["name"] for player in state.get("players", [])],
                    "round_index": state.get("round_index", 0),
                    "round_count": len(state.get("round_sequence", [])),
                }
            )
        return rooms

    def _mutate(self, code: str, mutation: Callable[[dict], None]) -> dict:
        """Apply a state transition inside an immediate SQLite transaction."""
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT payload FROM rooms WHERE code=?", (code.upper(),)).fetchone()
            if row is None:
                raise ValueError("Room not found.")
            state = json.loads(row["payload"])
            mutation(state)
            state["last_activity_at"] = time.time()
            db.execute("UPDATE rooms SET payload=? WHERE code=?", (json.dumps(state), code.upper()))
            db.commit()
        self._sync_backup("Save online room state")
        return state

    def _sync_backup(self, message: str) -> None:
        if not self.backup:
            return
        try:
            self.backup.sync(self.database, "data/online_rooms.sqlite3", message)
        except Exception:
            logging.exception("Private online room backup sync failed")

    def leave_lobby(self, code: str, player_name: str) -> dict:
        """Let a non-host player leave an open lobby before the game starts."""
        clean_name = clean_player_name(player_name)

        def mutation(state):
            if state.get("status") != "lobby":
                raise ValueError("Players can only leave before the host starts the game.")
            if not state.get("players") or state["players"][0]["name"] == clean_name:
                raise ValueError("The host cannot leave the lobby while hosting it.")
            player_index = next(
                (
                    index
                    for index, player in enumerate(state["players"])
                    if player["name"].casefold() == clean_name.casefold()
                ),
                None,
            )
            if player_index is None:
                raise ValueError("That player is not in this lobby.")
            removed_name = state["players"].pop(player_index)["name"]
            state["scores"].pop(removed_name, None)

        return self._mutate(code, mutation)

    def remove_lobby_player(self, code: str, host_name: str, player_name: str) -> dict:
        """Allow the host to remove another player before starting the lobby."""
        clean_name = clean_player_name(player_name)

        def mutation(state):
            if state.get("status") != "lobby":
                raise ValueError("Players can only be removed before the game starts.")
            if not state.get("players") or state["players"][0]["name"] != host_name:
                raise ValueError("Only the host can remove lobby players.")
            if clean_name.casefold() == host_name.casefold():
                raise ValueError("The host cannot remove themselves from the lobby.")
            player_index = next(
                (
                    index
                    for index, player in enumerate(state["players"])
                    if player["name"].casefold() == clean_name.casefold()
                ),
                None,
            )
            if player_index is None:
                raise ValueError("That player is not in this lobby.")
            removed_name = state["players"].pop(player_index)["name"]
            state["scores"].pop(removed_name, None)

        return self._mutate(code, mutation)

    def join_lobby(
        self,
        code: str,
        player_name: str,
        pin: str = "",
        player_id: str | None = None,
        player_color: str | None = None,
    ) -> bool:
        """Register a player's own username in an open lobby."""
        clean = clean_player_name(player_name)
        if not clean:
            raise ValueError("Enter a username.")

        def mutation(state):
            if state["status"] != "lobby":
                raise ValueError("This game has already started.")
            if any(p["name"].casefold() == clean.casefold() for p in state["players"]):
                raise ValueError("That username is already in this lobby.")
            expected = state.get("expected_players")
            if expected is not None and len(state["players"]) >= expected:
                raise ValueError("This lobby is full.")
            if (len(state["players"]) + 1) * state["end_round"] + 1 > 52:
                raise ValueError("Too many players for the selected maximum hand size.")
            if state.get("require_pins", True) and not pin:
                raise ValueError("This room requires you to choose a PIN.")
            used_colors = {
                canonical_player_color(player.get("color")) for player in state["players"]
            }
            available_colors = [
                color for color in PLAYER_COLOR_DEFAULT_ORDER if color not in used_colors
            ]
            selected_color = player_color or (available_colors[0] if available_colors else None)
            if selected_color not in PLAYER_COLORS or selected_color in used_colors:
                raise ValueError("Choose an available player color.")
            salt = secrets.token_hex(16)
            state["players"].append(
                {
                    "name": clean,
                    "color": selected_color,
                    "player_id": player_id or uuid4().hex[:12],
                    "pin_enabled": state.get("require_pins", True),
                    "joined": True,
                    "pin_salt": salt,
                    "pin_hash": self._hash(pin, salt) if state.get("require_pins", True) else "",
                }
            )
            state["scores"][clean] = 0

        self._mutate(code, mutation)
        return True

    def authenticate(self, code: str, player_name: str, pin: str) -> bool:
        """Verify a player's PIN against the room's stored hash."""
        state = self.load(code)
        if not state:
            return False
        player = next(
            (p for p in state["players"] if p["name"].casefold() == player_name.casefold()), None
        )
        if not player:
            return False
        if not player.get("pin_enabled", True):
            return not pin
        return bool(
            pin and secrets.compare_digest(player["pin_hash"], self._hash(pin, player["pin_salt"]))
        )

    @staticmethod
    def _round(state):
        return state["round_sequence"][state["round_index"]]

    def _deal(self, state):
        """Deal the current hand and initialize bidding/trick state."""
        round_no = self._round(state)
        deck = [Card(suit, rank) for suit in Suit for rank in RANKS]
        random.shuffle(deck)
        n = len(state["players"])
        first = (state["dealer_index"] + 1) % n
        order = [(first + i) % n for i in range(n)]
        hands = {str(i): [] for i in range(n)}
        for _ in range(round_no):
            for i in order:
                card = deck.pop()
                hands[str(i)].append([card.suit.value, card.rank])
        trump = deck.pop()
        state.update(
            {
                "hands": hands,
                "trump_suit": trump.suit.value,
                "trump_card": [trump.suit.value, trump.rank],
                "bids": {},
                "bid_order": order,
                "bid_turn": 0,
                "tricks": {p["name"]: 0 for p in state["players"]},
                "leader_index": first,
                "current_turn": first,
                "trick_plays": [],
                "trick_history": [],
                "status": "bidding",
            }
        )

    def start_game(self, code: str, host_name: str, dealer_index: int | None = None):
        """Start the room and deal its first round; only the host may do so."""

        def mutation(state):
            if state["players"][0]["name"] != host_name:
                raise ValueError("Only the host can start the game.")
            if state["status"] != "lobby":
                raise ValueError("Game has already started.")
            expected = state.get("expected_players")
            if expected is not None and len(state["players"]) != expected:
                raise ValueError("Waiting for all player seats to be filled.")
            if len(state["players"]) < 2:
                raise ValueError("At least two players must join before the game can start.")
            if len(state["players"]) * state["end_round"] + 1 > 52:
                raise ValueError("Too many players for the selected maximum hand size.")
            if state.get("game_mode") == "local_pygame":
                raise ValueError("Use the local Pygame start flow for this lobby.")
            if dealer_index is not None:
                state["dealer_index"] = dealer_index % len(state["players"])
            state["round_sequence"] = list(range(state["start_round"], state["end_round"] + 1))
            down_start = state["end_round"] if state["double_max"] else state["end_round"] - 1
            state["round_sequence"] += list(range(down_start, state["start_round"] - 1, -1))
            if state.get("game_mode", "online") == "local_scores":
                state.update(
                    {
                        "status": "manual_bidding",
                        "bids": {},
                        "tricks": {},
                        "hands": {},
                        "trump_card": None,
                        "trump_suit": None,
                    }
                )
            else:
                self._deal(state)

        return self._mutate(code, mutation)

    def start_local_pygame(self, code: str, host_name: str):
        """Mark a local pass-and-play room as started after its checkpoint is saved."""

        def mutation(state):
            if state["players"][0]["name"] != host_name:
                raise ValueError("Only the host can start the game.")
            if state["status"] != "lobby":
                raise ValueError("Game has already started.")
            if state.get("game_mode") != "local_pygame":
                raise ValueError("This lobby is not configured for Pygame pass-and-play.")
            if len(state["players"]) < 2:
                raise ValueError("At least two players must join before the game can start.")
            if len(state["players"]) * state["end_round"] + 1 > 52:
                raise ValueError("Too many players for the selected maximum hand size.")
            state["round_sequence"] = list(range(state["start_round"], state["end_round"] + 1))
            down_start = state["end_round"] if state["double_max"] else state["end_round"] - 1
            state["round_sequence"] += list(range(down_start, state["start_round"] - 1, -1))
            state["status"] = "local_pygame_started"

        return self._mutate(code, mutation)

    def submit_manual_bids(self, code: str, host_name: str, bids: dict[str, int]):
        """Record all physical-game bids and open the host's bid-review phase."""

        def mutation(state):
            if state["players"][0]["name"] != host_name:
                raise ValueError("Only the host can enter local scores.")
            if state.get("game_mode") != "local_scores" or state["status"] != "manual_bidding":
                raise ValueError("Manual bidding is not open.")
            players = [Player(player["name"]) for player in state["players"]]
            game = Game(
                players, state["round_sequence"], state["dealer_index"], state["round_index"]
            )
            game.validate_bids(bids)
            state["bids"] = dict(bids)
            state["status"] = "manual_bids_review"

        return self._mutate(code, mutation)

    def submit_manual_tricks(self, code: str, host_name: str, tricks: dict[str, int]):
        """Record physical-game trick counts and open the host's trick-review phase."""

        def mutation(state):
            if state["players"][0]["name"] != host_name:
                raise ValueError("Only the host can enter local scores.")
            if state.get("game_mode") != "local_scores" or state["status"] != "manual_tricks":
                raise ValueError("Manual trick entry is not open.")
            players = [Player(player["name"]) for player in state["players"]]
            game = Game(
                players, state["round_sequence"], state["dealer_index"], state["round_index"]
            )
            game.validate_tricks(tricks)
            state["tricks"] = dict(tricks)
            state["status"] = "manual_round_review"

        return self._mutate(code, mutation)

    def submit_bid(self, code: str, player_name: str, bid: int):
        """Submit the current player's bid and advance the bidding turn."""

        def mutation(state):
            if state["status"] != "bidding":
                raise ValueError("Bidding is not open.")
            index = state["bid_order"][state["bid_turn"]]
            if state["players"][index]["name"] != player_name:
                raise ValueError("It is not your turn to bid.")
            round_no = self._round(state)
            if type(bid) is not int or not 0 <= bid <= round_no:
                raise ValueError(f"Bid must be between 0 and {round_no}.")
            bids = dict(state["bids"])
            bids[player_name] = bid
            if index == state["dealer_index"] and sum(bids.values()) == round_no:
                raise ValueError("Dealer's bid cannot make total bids equal tricks.")
            state["bids"] = bids
            state["bid_turn"] += 1
            if state["bid_turn"] >= len(state["bid_order"]):
                # Use the same engine validation used by the other interfaces.
                players = [Player(p["name"]) for p in state["players"]]
                game = Game(
                    players, state["round_sequence"], state["dealer_index"], state["round_index"]
                )
                game.validate_bids(bids)
                state["status"] = "bids_review"

        return self._mutate(code, mutation)

    def correct_bid(self, code: str, host_name: str, player_name: str, bid: int):
        """Let the host correct one named bid during the explicit review phase."""

        def mutation(state):
            if state["players"][0]["name"] != host_name:
                raise ValueError("Only the host can correct bids.")
            if state["status"] not in {"bids_review", "manual_bids_review"}:
                raise ValueError("Bid corrections are only available during bid review.")
            if player_name not in state["bids"]:
                raise ValueError("Unknown player.")
            round_no = self._round(state)
            if type(bid) is not int or not 0 <= bid <= round_no:
                raise ValueError(f"Bid must be between 0 and {round_no}.")
            state["bids"][player_name] = bid

        return self._mutate(code, mutation)

    def confirm_bids(self, code: str, host_name: str):
        """Validate the reviewed bids and open card play."""

        def mutation(state):
            if state["players"][0]["name"] != host_name:
                raise ValueError("Only the host can confirm bids.")
            if state["status"] not in {"bids_review", "manual_bids_review"}:
                raise ValueError("Bids are not awaiting review.")
            players = [Player(p["name"]) for p in state["players"]]
            game = Game(
                players, state["round_sequence"], state["dealer_index"], state["round_index"]
            )
            game.validate_bids(state["bids"])
            state["status"] = (
                "manual_tricks" if state.get("game_mode") == "local_scores" else "playing"
            )

        return self._mutate(code, mutation)

    def play_card(self, code: str, player_name: str, suit: str, rank: int):
        """Validate and play a card, resolving the trick when all players act."""

        def mutation(state):
            if state["status"] != "playing":
                raise ValueError("Card play is not open.")
            index = state["current_turn"]
            if state["players"][index]["name"] != player_name:
                raise ValueError("It is not your turn to play.")
            card = Card(Suit(suit), int(rank))
            hand = [Card(Suit(s), int(r)) for s, r in state["hands"][str(index)]]
            led = Suit(state["trick_plays"][0]["suit"]) if state["trick_plays"] else None
            if card not in legal_cards(hand, led):
                raise ValueError("You must follow suit when you have a card of the led suit.")
            hand.remove(card)
            state["hands"][str(index)] = [[c.suit.value, c.rank] for c in hand]
            state["trick_plays"].append(
                {
                    "player_index": index,
                    "player": player_name,
                    "suit": card.suit.value,
                    "rank": card.rank,
                }
            )
            n = len(state["players"])
            if len(state["trick_plays"]) == n:
                plays = [
                    (p["player_index"], Card(Suit(p["suit"]), p["rank"]))
                    for p in state["trick_plays"]
                ]
                winner = trick_winner(plays, Suit(state["trump_suit"]))
                winner_name = state["players"][winner]["name"]
                state["tricks"][winner_name] += 1
                state["trick_history"].append(
                    {"plays": state["trick_plays"], "winner": winner_name}
                )
                state["trick_plays"] = []
                state["leader_index"] = winner
                round_end = all(not cards for cards in state["hands"].values())
                state["pause"] = {
                    "id": uuid4().hex,
                    "at": time.time(),
                    "seconds": ROUND_PAUSE_SECONDS if round_end else TRICK_PAUSE_SECONDS,
                    "round_end": round_end,
                    "trick": state["trick_history"][-1],
                }
                if all(not cards for cards in state["hands"].values()):
                    state["status"] = "round_review"
                else:
                    state["current_turn"] = winner
            else:
                state["current_turn"] = (index + 1) % n

        return self._mutate(code, mutation)

    def correct_trick_count(self, code: str, host_name: str, player_name: str, count: int):
        """Correct one player's trick total during the host review phase."""

        def mutation(state):
            if state["players"][0]["name"] != host_name:
                raise ValueError("Only the host can correct trick totals.")
            if state["status"] not in {"round_review", "manual_round_review"}:
                raise ValueError("Trick totals are not awaiting review.")
            round_no = self._round(state)
            if (
                player_name not in state["tricks"]
                or type(count) is not int
                or not 0 <= count <= round_no
            ):
                raise ValueError(f"Trick count must be between 0 and {round_no}.")
            state["tricks"][player_name] = count

        return self._mutate(code, mutation)

    def finalize_round(self, code: str, host_name: str):
        """Validate reviewed totals, score the round and deal the next one."""

        def mutation(state):
            if state["players"][0]["name"] != host_name:
                raise ValueError("Only the host can finalize a round.")
            expected_review = (
                "manual_round_review"
                if state.get("game_mode") == "local_scores"
                else "round_review"
            )
            if state["status"] != expected_review:
                raise ValueError("The round is not complete yet.")
            round_no = self._round(state)
            players_for_validation = [Player(p["name"]) for p in state["players"]]
            validation_game = Game(
                players_for_validation,
                state["round_sequence"],
                state["dealer_index"],
                state["round_index"],
            )
            validation_game.validate_bids(state["bids"])
            validation_game.validate_tricks(state["tricks"])
            players = [Player(p["name"]) for p in state["players"]]
            points = {}
            for player in players:
                player.score = state["scores"][player.name]
                points[player.name] = player.score_round(
                    state["bids"][player.name], state["tricks"][player.name], round_no
                )
                state["scores"][player.name] = player.score
            state["round_results"].append(
                {
                    "round": round_no,
                    "dealer": state["players"][state["dealer_index"]]["name"],
                    "bids": dict(state["bids"]),
                    "tricks": dict(state["tricks"]),
                    "points": points,
                    "scores": dict(state["scores"]),
                }
            )
            if state.get("trick_history"):
                state["last_trick"] = state["trick_history"][-1]
            state["round_index"] += 1
            state["dealer_index"] = (state["dealer_index"] + 1) % len(state["players"])
            if state["round_index"] >= len(state["round_sequence"]):
                state["status"] = "complete"
            elif state.get("game_mode") == "local_scores":
                state.update({"status": "manual_bidding", "bids": {}, "tricks": {}})
            else:
                self._deal(state)

        return self._mutate(code, mutation)

    def advance(self, code: str) -> None:
        """Skip the review steps: accept valid bids/tricks as soon as all are in."""
        state = self.load(code)
        if not state:
            return
        step = {
            "bids_review": self.confirm_bids,
            "manual_bids_review": self.confirm_bids,
            "round_review": self.finalize_round,
            "manual_round_review": self.finalize_round,
        }.get(state["status"])
        if step:
            try:
                step(code, state["players"][0]["name"])
            except ValueError:
                pass  # another device advanced it first

    def fix_round(
        self, code: str, host_name: str, bids: dict | None = None, tricks: dict | None = None
    ):
        """Correct this round's bids, or the last round's tricks (see view.fix_window)."""

        def mutation(state):
            if state["players"][0]["name"] != host_name:
                raise ValueError("Only the host can make corrections.")
            kind = "bids" if bids is not None else "tricks"
            if fix_window(state) != kind:
                raise ValueError(f"It is too late to change those {kind}.")
            names = [p["name"] for p in state["players"]]
            index, dealer = state["round_index"], state["dealer_index"]
            if kind == "tricks":
                index, dealer = index - 1, (dealer - 1) % len(names)
            game = Game([Player(n) for n in names], state["round_sequence"], dealer, index)
            if kind == "bids":
                game.validate_bids(bids)
                state["bids"] = dict(bids)
                return
            game.validate_tricks(tricks)
            result = state["round_results"][-1]
            for n in names:
                player = Player(n, score=result["scores"][n] - result["points"][n])
                result["points"][n] = player.score_round(result["bids"][n], tricks[n], result["round"])
                result["scores"][n] = state["scores"][n] = player.score
            result["tricks"] = dict(tricks)

        return self._mutate(code, mutation)

    def touch_local_pygame_activity(self, code: str, host_name: str) -> float:
        """Refresh inactivity retention after a local Pygame checkpoint is saved."""
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT payload FROM rooms WHERE code=?", (code.upper(),)).fetchone()
            if row is None:
                raise ValueError("Room not found.")
            state = json.loads(row["payload"])
            if not state.get("players") or state["players"][0]["name"] != host_name:
                raise ValueError("Only the host can update local Pygame activity.")
            if (
                state.get("game_mode") != "local_pygame"
                or state.get("status") != "local_pygame_started"
            ):
                raise ValueError("This local Pygame game is not in progress.")
            last_activity_at = time.time()
            state["last_activity_at"] = last_activity_at
            db.execute(
                "UPDATE rooms SET payload=? WHERE code=?",
                (json.dumps(state), code.upper()),
            )
            db.commit()
        self._sync_backup("Save local Pygame game activity")
        return last_activity_at

    def reset_local_pygame_lobby(self, code: str, host_name: str):
        """Return a local Pygame room to its lobby if the window could not be launched."""

        def mutation(state):
            if state["players"][0]["name"] != host_name:
                raise ValueError("Only the host can reset this local game.")
            if (
                state.get("game_mode") != "local_pygame"
                or state["status"] != "local_pygame_started"
            ):
                raise ValueError("This local Pygame game is not awaiting launch.")
            state["status"] = "lobby"

        return self._mutate(code, mutation)

    def complete_local_pygame(
        self,
        code: str,
        host_name: str,
        game: Game,
        data_dir: str | Path = "data",
    ):
        """Save a completed local Pygame game and mark its lobby complete."""
        game_id, game_number = CSVStore(data_dir).record_game(game)

        def mutation(state):
            if state["players"][0]["name"] != host_name:
                raise ValueError("Only the host can complete this local game.")
            if state.get("game_mode") != "local_pygame":
                raise ValueError("This room is not a Pygame pass-and-play game.")
            if state["status"] != "local_pygame_started":
                raise ValueError("This local Pygame game is not in progress.")
            state["scores"] = {player.name: player.score for player in game.players}
            state["round_results"] = [
                {
                    "round": result.round_number,
                    "bids": dict(result.bids),
                    "tricks": dict(result.tricks),
                    "points": dict(result.points),
                    "scores": dict(result.scores),
                }
                for result in game.results
            ]
            state["status"] = "complete"
            state["history_saved"] = True
            state["history_game_id"] = game_id
            state["history_game_number"] = game_number

        return self._mutate(code, mutation)

    def prepare_next_game_lobby(
        self,
        code: str,
        host_name: str,
        start_round: int,
        end_round: int,
        double_max: bool,
    ) -> dict:
        """Save-complete a game, then reset this room to a fresh open lobby.

        The current players, colors, PIN hashes, IDs and room code are retained.
        All game-specific state and scores are reset, and the lobby retention clock
        starts again so the new lobby receives its full two-hour window.
        """
        start_round = int(start_round)
        end_round = int(end_round)

        def mutation(state):
            if not state.get("players") or state["players"][0]["name"] != host_name:
                raise ValueError("Only the host can start another game in this lobby.")
            if state.get("status") != "complete":
                raise ValueError("Only a completed game can be restarted in this lobby.")
            if not state.get("history_saved"):
                raise ValueError(
                    "Save the completed game to player records before starting another."
                )
            if start_round < 1 or end_round < start_round:
                raise ValueError("Rounds must satisfy 1 <= starting round <= maximum round.")
            if end_round * len(state["players"]) + 1 > 52:
                max_hand = 51 // len(state["players"])
                raise ValueError(
                    f"With {len(state['players'])} players, maximum hand size is {max_hand}."
                )

            now = time.time()
            player_names = [player["name"] for player in state["players"]]
            for player in state["players"]:
                player["joined"] = True

            state.update(
                {
                    "status": "lobby",
                    "start_round": start_round,
                    "end_round": end_round,
                    "double_max": bool(double_max),
                    "expected_players": None,
                    "created_at": now,
                    "last_activity_at": now,
                    "game_number": int(state.get("game_number", 1)) + 1,
                    "round_sequence": [],
                    "round_index": 0,
                    "dealer_index": 0,
                    "scores": {player: 0 for player in player_names},
                    "hands": {},
                    "trump_suit": None,
                    "trump_card": None,
                    "bids": {},
                    "bid_order": [],
                    "bid_turn": 0,
                    "tricks": {},
                    "leader_index": 0,
                    "current_turn": 0,
                    "trick_plays": [],
                    "trick_history": [],
                    "round_results": [],
                    "history_saved": False,
                }
            )
            state.pop("history_game_id", None)
            state.pop("history_game_number", None)

        return self._mutate(code, mutation)

    def discard_completed_room(self, code: str, host_name: str) -> None:
        """Permanently discard an unsaved completed game; only its host may do so."""
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT payload FROM rooms WHERE code=?", (code.upper(),)).fetchone()
            if row is None:
                raise ValueError("Room not found.")
            state = json.loads(row["payload"])
            if not state.get("players") or state["players"][0]["name"] != host_name:
                raise ValueError("Only the host can discard this game.")
            if state.get("status") != "complete":
                raise ValueError("Only completed games can be discarded.")
            if state.get("history_saved"):
                raise ValueError(
                    "This game is already saved to player history and cannot be discarded."
                )
            db.execute("DELETE FROM rooms WHERE code=?", (code.upper(),))
            db.commit()
        self._sync_backup("Discard completed game")

    def save_to_history(self, code: str, host_name: str, data_dir: str | Path = "data"):
        """Write a completed online game into the same CSV history as local modes."""

        def mutation(state):
            if state["players"][0]["name"] != host_name:
                raise ValueError("Only the host can save this game.")
            if state["status"] != "complete":
                raise ValueError("Only completed games can be saved.")
            if state.get("history_saved"):
                raise ValueError("This game has already been saved to history.")
            players = [Player(p["name"], p["player_id"]) for p in state["players"]]
            for player in players:
                player.score = state["scores"][player.name]
                player.bids = [result["bids"][player.name] for result in state["round_results"]]
                player.tricks = [result["tricks"][player.name] for result in state["round_results"]]
            sequence = list(state["round_sequence"])
            results = []
            for result in state["round_results"]:
                results.append(
                    RoundResult(
                        round_number=result["round"],
                        bids=dict(result["bids"]),
                        tricks=dict(result["tricks"]),
                        points=dict(result["points"]),
                        scores=dict(result["scores"]),
                    )
                )
            game = Game(
                players,
                sequence,
                state["dealer_index"],
                len(sequence),
                results,
                state["start_round"],
                state["end_round"],
                game_id=f"online-{code.upper()}-{int(state.get('game_number', 1))}",
            )
            game_id, game_number = CSVStore(data_dir).record_game(game)
            state["history_saved"] = True
            state["history_game_id"] = game_id
            state["history_game_number"] = game_number

        return self._mutate(code, mutation)
