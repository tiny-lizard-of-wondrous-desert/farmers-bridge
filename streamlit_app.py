"""Multi-browser online play with durable SQLite state and live room refresh."""

from __future__ import annotations

import html
import os
import subprocess
import sys
from pathlib import Path

import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from cardgame.engine import Game  # noqa: E402
from cardgame.models import Card, Player, Suit, legal_cards, trick_winner  # noqa: E402
from cardgame.names import clean_player_name  # noqa: E402
from cardgame.online import (
    PLAYER_COLORS,
    OnlineRoomStore,
    canonical_player_color,
    player_color_hex,
)  # noqa: E402
from cardgame.storage import CSVStore  # noqa: E402

st.set_page_config(page_title="Farmer's Bridge", layout="wide")
st.title("Farmer's Bridge — Game Lobby")
st.caption(
    "Create an online room, enter scores for a physical-card game, or start local Pygame pass-and-play."
)
st.caption("Online game views refresh automatically every 3 seconds.")


def card_label(card: Card) -> str:
    """Format face-card ranks as letters for compact hand and trick display."""
    rank = {11: "J", 12: "Q", 13: "K", 14: "A"}.get(card.rank, str(card.rank))
    suit = {"Clubs": "♣", "Diamonds": "♦", "Hearts": "♥", "Spades": "♠"}.get(
        card.suit.value, card.suit.value
    )
    return f"{rank}{suit}"


def render_hand_cards(
    cards: list[Card],
    compact: bool = False,
    clickable: bool = False,
    allowed_cards: list[Card] | None = None,
    key_prefix: str = "hand",
    selected_card: Card | None = None,
) -> Card | None:
    """Render card buttons; use compact notation when space is limited."""
    if not cards:
        st.caption("No cards remaining.")
        return None
    allowed = set(allowed_cards or [])
    if clickable:
        st.markdown(
            """
            <style>
            div[class*="st-key-play_card"] button {
                min-height: 76px;
                border: 1px solid #9a9a9a;
                border-radius: 9px;
                background: #fff;
                color: #202020;
                font-size: 1.15rem;
                font-weight: 650;
                white-space: pre-line;
                line-height: 1.05;
                text-align: center;
                padding: 8px 4px;
                box-shadow: 0 1px 3px #0002;
            }
            div[class*="st-key-play_card"] button:disabled { opacity: .38; }
            @media (max-width: 640px) {
                div[class*="st-key-play_card"] button {
                    min-height: 54px;
                    font-size: .95rem;
                }
            }
            </style>
            """,
            unsafe_allow_html=True,
        )
        columns = st.columns(min(len(cards), 6 if compact else 5))
        for index, card in enumerate(cards):
            rank = {11: "J", 12: "Q", 13: "K", 14: "A"}.get(card.rank, str(card.rank))
            suit = {"Clubs": "♣", "Diamonds": "♦", "Hearts": "♥", "Spades": "♠"}[card.suit.value]
            label = f"{rank}{suit}" if compact else f"{rank}\n{suit}"
            if card == selected_card:
                label = f"✓ {label}"
            with columns[index % len(columns)]:
                if st.button(
                    label,
                    key=f"{key_prefix}_{index}_{card.suit.value}_{card.rank}",
                    disabled=card not in allowed,
                    use_container_width=True,
                ):
                    return card
        return None

    if compact:
        st.write("　".join(card_label(card) for card in cards))
        return None

    suit_symbols = {"Clubs": "♣", "Diamonds": "♦", "Hearts": "♥", "Spades": "♠"}
    tiles = []
    for card in cards:
        red = card.suit in (Suit.HEARTS, Suit.DIAMONDS)
        color = "#c62828" if red else "#171717"
        rank = {11: "J", 12: "Q", 13: "K", 14: "A"}.get(card.rank, str(card.rank))
        suit = suit_symbols[card.suit.value]
        tiles.append(
            f'<div style="width:66px;height:94px;flex:0 0 66px;border:1px solid #b8b8b8;'
            f"border-radius:7px;background:#fff;color:{color};padding:6px 7px;"
            f"box-sizing:border-box;box-shadow:0 1px 3px #0002;display:flex;"
            f'flex-direction:column;justify-content:space-between;font-family:Arial,sans-serif">'
            f'<div style="font-size:21px;font-weight:700;line-height:1">{rank}</div>'
            f'<div style="font-size:37px;text-align:center;line-height:1">{suit}</div>'
            f'<div style="font-size:17px;text-align:right;line-height:1">{suit}</div></div>'
        )
    st.markdown(
        '<div style="display:flex;flex-wrap:wrap;gap:7px;align-items:flex-start">'
        + "".join(tiles)
        + "</div>",
        unsafe_allow_html=True,
    )
    return None


# Optional private-repository backup settings are stored in Streamlit Secrets.
for secret_name, environment_name in (
    ("FARMERS_BRIDGE_BACKUP_REPO", "FARMERS_BRIDGE_BACKUP_REPO"),
    ("FARMERS_BRIDGE_BACKUP_TOKEN", "FARMERS_BRIDGE_BACKUP_TOKEN"),
    ("FARMERS_BRIDGE_BACKUP_BRANCH", "FARMERS_BRIDGE_BACKUP_BRANCH"),
):
    if secret_name in st.secrets:
        os.environ[environment_name] = str(st.secrets[secret_name])

data_store = CSVStore()
store = OnlineRoomStore()
if store.backup:
    st.success("Private GitHub backup is configured for player records and live rooms.")
else:
    st.warning(
        "No durable cloud backup is configured. On Streamlit hosting, local files may be "
        "lost after a restart. Configure the private backup settings described in ONLINE_PLAY.md."
    )


@st.dialog("Current scores")
def show_scores(scores: dict, dealer: str, round_results: list[dict]):
    ordered = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    unique_scores = sorted({score for _, score in ordered}, reverse=True)
    ranks = {score: index + 1 for index, score in enumerate(unique_scores)}
    st.table(
        [{"Rank": ranks[score], "Player": player, "Score": score} for player, score in ordered]
    )
    st.caption(f"Dealer: {dealer}")
    if round_results:
        with st.expander("Round-by-round scores", expanded=True):
            for result in round_results:
                st.markdown(f"**Round {result['round']}**")
                st.table(
                    [
                        {
                            "Player": player,
                            "Bid": result["bids"][player],
                            "Tricks": result["tricks"][player],
                            "Round score": result["points"][player],
                            "Total score": result["scores"][player],
                        }
                        for player in scores
                    ]
                )


@st.dialog("Trick complete")
def show_trick_winner(winner: str, plays: list[dict]):
    st.success(f"{winner} won the trick!")
    st.write(
        " · ".join(
            f"{play['player']}: {card_label(Card(Suit(play['suit']), int(play['rank'])))}"
            for play in plays
        )
    )
    if st.button("Continue"):
        st.rerun()


def render_landing_page():
    """Create, join or reconnect to a room before displaying the game."""
    choice = st.radio(
        "What would you like to do?",
        ["Create a lobby", "Join an online lobby", "Reconnect to a game"],
        horizontal=True,
        key="landing_choice",
    )
    if choice == "Create a lobby":
        st.subheader("Create a game lobby")
        mode_labels = {
            "Online — each player joins from their own device": "online",
            "Local — physical cards with score entry": "local_scores",
            "Local — pass-and-play on this computer": "local_pygame",
        }
        with st.form("create_room"):
            host_username = st.text_input("Host username")
            host_color = st.selectbox(
                "Host player color",
                list(PLAYER_COLORS),
                format_func=lambda color: color,
            )
            game_mode_label = st.selectbox("Game type", list(mode_labels))
            start_round = st.number_input("Starting hand size", min_value=1, max_value=13, value=1)
            end_round = st.number_input("Maximum hand size", min_value=1, max_value=13, value=7)
            double_max = st.checkbox("Play the maximum hand size twice", value=True)
            require_pins = st.checkbox(
                "Require a private player PIN (online games only)", value=True
            )
            create = st.form_submit_button("Create lobby", type="primary")
        if create:
            try:
                if not host_username.strip():
                    raise ValueError("Enter your username.")
                host_name = clean_player_name(host_username)
                if not host_name:
                    raise ValueError(
                        "Your username must contain at least one letter, number or symbol."
                    )
                game_mode = mode_labels[game_mode_label]
                host_record = data_store.add_player(host_name)
                code, credentials = store.create_room(
                    [host_record["name"]],
                    int(start_round),
                    int(end_round),
                    double_max,
                    player_ids=[host_record["player_id"]],
                    require_pins=bool(require_pins and game_mode == "online"),
                    player_colors=[host_color],
                    game_mode=game_mode,
                )
                st.session_state.update(room_code=code, player_name=host_record["name"])
                if game_mode == "online" and require_pins:
                    st.session_state["new_room_credentials"] = credentials
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))
    elif choice == "Join an online lobby":
        st.subheader("Join an existing online lobby")
        room_input = st.text_input("Room code").strip().upper()
        room_preview = store.load(room_input) if room_input else None
        if room_preview and room_preview.get("game_mode", "online") != "online":
            st.info("This is a local game lobby. The host adds players on the shared computer.")
        existing_names = {
            player["name"].casefold() for player in (room_preview or {}).get("players", [])
        }
        used_colors = {
            canonical_player_color(player.get("color"))
            for player in (room_preview or {}).get("players", [])
        }
        available_colors = [color for color in PLAYER_COLORS if color not in used_colors]
        with st.form("join_room"):
            name_input = clean_player_name(st.text_input("Username"))
            pin_input = st.text_input("Choose/enter your player PIN (if required)", type="password")
            if name_input.casefold() in existing_names:
                st.caption(
                    "This username already belongs to a player in the room; their saved color will be retained."
                )
                selected_color = None
            elif available_colors:
                selected_color = st.selectbox(
                    "Choose your player color",
                    available_colors,
                    format_func=lambda color: color,
                )
            else:
                selected_color = None
                st.warning("No player colors remain available in this room.")
            connect = st.form_submit_button("Join lobby", type="primary")
        if connect:
            room = store.load(room_input)
            if room and room.get("game_mode", "online") != "online":
                st.error("This room is for local play and cannot be joined from another device.")
            elif room and room.get("status") == "lobby":
                existing = any(
                    player["name"].casefold() == name_input.casefold() for player in room["players"]
                )
                try:
                    if existing:
                        accepted = store.authenticate(room_input, name_input, pin_input)
                    else:
                        if not name_input:
                            raise ValueError("Enter a username.")
                        player_record = data_store.add_player(name_input)
                        accepted = store.join_lobby(
                            room_input,
                            name_input,
                            pin_input,
                            player_record["player_id"],
                            selected_color,
                        )
                    if accepted:
                        st.session_state.update(room_code=room_input, player_name=name_input)
                        st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
            elif room and store.authenticate(room_input, name_input, pin_input):
                st.session_state.update(room_code=room_input, player_name=name_input)
                st.rerun()
            else:
                st.error("Room, username or PIN is incorrect, or the lobby is full.")
    else:
        st.subheader("Reconnect to an existing game")
        st.caption(
            "Use the room code and the same username/PIN you used before. "
            "Your hand and the shared game state are restored from the room."
        )
        with st.form("reconnect_room"):
            reconnect_code = st.text_input("Room code").strip().upper()
            reconnect_name = clean_player_name(st.text_input("Your username"))
            reconnect_pin = st.text_input(
                "Player PIN (leave blank if PINs are disabled)", type="password"
            )
            reconnect = st.form_submit_button("Reconnect", type="primary")
        if reconnect:
            room = store.load(reconnect_code)
            matching_player = next(
                (
                    player
                    for player in (room or {}).get("players", [])
                    if player["name"].casefold() == reconnect_name.casefold()
                ),
                None,
            )
            if matching_player and store.authenticate(
                reconnect_code, matching_player["name"], reconnect_pin
            ):
                if (
                    room.get("game_mode", "online") != "online"
                    and matching_player["name"] != room["players"][0]["name"]
                ):
                    st.error("Local games are controlled by the host on the shared computer.")
                else:
                    st.session_state.update(
                        room_code=reconnect_code,
                        player_name=matching_player["name"],
                    )
                    st.rerun()
            else:
                st.error("Room, username or PIN is incorrect. Check your details and try again.")


def is_mobile_client() -> bool:
    """Use the browser user-agent to choose a phone-friendly single-panel layout."""
    try:
        user_agent = st.context.headers.get("User-Agent", "").lower()
    except Exception:
        return False
    return any(token in user_agent for token in ("iphone", "android", "mobile", "ipod"))


def launch_local_pygame(code: str, host_name: str) -> None:
    """Open the local Pygame window using the saved game checkpoint."""
    from cardgame.interfaces.pygame_ui import PygameTable  # noqa: F401

    checkpoint = data_store.load_checkpoint()
    if checkpoint is None:
        raise ValueError("No local game checkpoint exists to launch or resume.")
    log_path = data_store.data_dir / "saves" / "pygame_launcher.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        sys.executable,
        "-m",
        "cardgame.local_launcher",
        "--room-code",
        code,
        "--host-name",
        host_name,
    ]
    with log_path.open("a", encoding="utf-8") as log_file:
        subprocess.Popen(
            command,
            cwd=PROJECT_ROOT,
            stdout=log_file,
            stderr=log_file,
            close_fds=True,
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        )


def render_local_score_game(code: str, name: str, state: dict, players: list[str]) -> None:
    """Render shared-device physical-card score entry through the common lobby."""
    is_host = name == players[0]
    round_index = int(state["round_index"])
    round_no = state["round_sequence"][round_index]
    up_rounds = state["end_round"] - state["start_round"] + 1
    direction = "UP" if round_index < up_rounds else "DOWN"

    st.subheader(
        f"Round {round_index + 1} of {len(state['round_sequence'])} — "
        f"{round_no} trick(s) — {direction}"
    )
    score_col, detail_col = st.columns([3, 1])
    with score_col:
        st.caption("Use your physical deck. This mode records bids and tricks only.")
    with detail_col:
        if st.button("Current scores", key=f"local_scores_{code}", use_container_width=True):
            show_scores(
                state["scores"],
                players[state["dealer_index"]],
                state["round_results"],
            )

    rows = []
    for player in players:
        rows.append(
            {
                "Player": player,
                "Cumulative score": state["scores"].get(player, 0),
                "Bid called": state.get("bids", {}).get(player, "—"),
                "Tricks won": state.get("tricks", {}).get(player, "—"),
            }
        )
    st.dataframe(rows, hide_index=True, use_container_width=True)
    if not is_host:
        st.info("The host enters and confirms the physical game's scores on this shared device.")
        return

    if state["status"] == "manual_bidding":
        with st.form(f"manual_bids_{code}_{round_index}"):
            st.markdown("**Enter each player's bid.**")
            bids = {
                player: st.number_input(
                    f"{player}'s bid",
                    min_value=0,
                    max_value=round_no,
                    value=int(state.get("bids", {}).get(player, 0)),
                    key=f"manual_bid_{code}_{round_index}_{player}",
                )
                for player in players
            }
            submitted = st.form_submit_button("Submit bids for review", type="primary")
        if submitted:
            try:
                store.submit_manual_bids(code, name, {p: int(v) for p, v in bids.items()})
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))

    elif state["status"] == "manual_bids_review":
        bid_total = sum(int(value) for value in state["bids"].values())
        difference = bid_total - round_no
        if difference > 0:
            st.info(
                f"Overcalled by {difference}: bids total {bid_total}, but {round_no} tricks are available."
            )
        elif difference < 0:
            st.info(
                f"Undercalled by {abs(difference)}: bids total {bid_total}, but {round_no} tricks are available."
            )
        else:
            st.info("Exactly called: the bids total equals the number of available tricks.")
        correction_player = st.selectbox(
            "Correct a bid (optional)",
            ["No correction"] + players,
            key=f"local_bid_correction_{code}_{round_index}",
        )
        if correction_player != "No correction":
            revised = st.number_input(
                f"{correction_player}'s corrected bid",
                min_value=0,
                max_value=round_no,
                value=int(state["bids"][correction_player]),
                key=f"local_bid_revised_{code}_{round_index}_{correction_player}",
            )
            if st.button("Save bid correction", key=f"save_local_bid_{code}_{round_index}"):
                try:
                    store.correct_bid(code, name, correction_player, int(revised))
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
        if st.button(
            "All bids good — enter tricks",
            type="primary",
            key=f"confirm_local_bids_{code}_{round_index}",
        ):
            try:
                store.confirm_bids(code, name)
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))

    elif state["status"] == "manual_tricks":
        with st.form(f"manual_tricks_{code}_{round_index}"):
            st.markdown("**Enter the number of tricks each player won.**")
            tricks = {
                player: st.number_input(
                    f"{player}'s tricks won",
                    min_value=0,
                    max_value=round_no,
                    value=0,
                    key=f"manual_tricks_{code}_{round_index}_{player}",
                )
                for player in players
            }
            submitted = st.form_submit_button("Submit trick counts for review", type="primary")
        if submitted:
            try:
                store.submit_manual_tricks(code, name, {p: int(v) for p, v in tricks.items()})
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))

    elif state["status"] == "manual_round_review":
        st.info("Review trick totals. They must add up to the number of tricks in this round.")
        correction_player = st.selectbox(
            "Correct a trick total (optional)",
            ["No correction"] + players,
            key=f"local_trick_correction_{code}_{round_index}",
        )
        if correction_player != "No correction":
            revised = st.number_input(
                f"{correction_player}'s corrected trick total",
                min_value=0,
                max_value=round_no,
                value=int(state["tricks"][correction_player]),
                key=f"local_trick_revised_{code}_{round_index}_{correction_player}",
            )
            if st.button("Save trick correction", key=f"save_local_trick_{code}_{round_index}"):
                try:
                    store.correct_trick_count(code, name, correction_player, int(revised))
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
        if st.button(
            "All trick counts good — score round",
            type="primary",
            key=f"finalize_local_round_{code}_{round_index}",
        ):
            try:
                store.finalize_round(code, name)
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))


def render_room(code: str, name: str):
    """Refresh the shared room state without requiring manual browser reloads."""
    state = store.load(code)
    if not state:
        st.error("This room no longer exists.")
        if st.button("Return to start/join"):
            st.session_state.pop("room_code", None)
            st.session_state.pop("player_name", None)
            st.rerun()
        return

    players = [player["name"] for player in state["players"]]
    is_host = name == players[0]
    st.divider()
    head_left, head_right = st.columns([3, 1])
    with head_left:
        st.header(f"Room {code}")
        st.text("Players: " + " · ".join(players))
    with head_right:
        st.metric("Status", state["status"].replace("_", " ").title())

    credentials = st.session_state.pop("new_room_credentials", None)
    if credentials:
        st.success(f"Room created: {code}")
        if state.get("players") and state["players"][0].get("pin_enabled", True):
            st.warning(
                "Your host PIN is shown only now. Each other player chooses their own PIN "
                "when joining the lobby."
            )
            for player_name, player_pin in credentials.items():
                st.code(f"{player_name}: {player_pin}")
        else:
            st.info("Player PINs are disabled. Anyone with the room code can join by username.")

    if st.button("Disconnect", key="disconnect_room"):
        for key in ("room_code", "player_name"):
            st.session_state.pop(key, None)
        st.rerun()

    if state["status"] == "lobby":
        expected = state.get("expected_players")
        joined = len(players)
        game_mode = state.get("game_mode", "online")
        local_mode = game_mode != "online"
        st.subheader(f"Lobby — {joined} player(s) joined")
        joined_col, waiting_col = st.columns(2)
        with joined_col:
            st.markdown("**Joined**")
            for player_index, player in enumerate(players):
                player_color = player_color_hex(state["players"][player_index].get("color"))
                st.markdown(
                    f'<span style="color:{player_color};font-weight:700">● {html.escape(player)}</span>',
                    unsafe_allow_html=True,
                )
        with waiting_col:
            if local_mode and is_host:
                st.markdown("**Add a player on this computer**")
                used_colors = {
                    canonical_player_color(player.get("color")) for player in state["players"]
                }
                available_colors = [color for color in PLAYER_COLORS if color not in used_colors]
                with st.form(f"add_local_player_{code}"):
                    local_name_input = clean_player_name(st.text_input("Player username"))
                    local_color = st.selectbox(
                        "Player color",
                        available_colors,
                        format_func=lambda color: color,
                        key=f"local_color_{code}",
                        disabled=not available_colors,
                    )
                    add_local_player = st.form_submit_button(
                        "Add player", disabled=not available_colors
                    )
                if add_local_player:
                    try:
                        if not local_name_input:
                            raise ValueError("Enter a username.")
                        player_record = data_store.add_player(local_name_input)
                        store.join_lobby(
                            code,
                            player_record["name"],
                            player_id=player_record["player_id"],
                            player_color=local_color,
                        )
                        st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))
            else:
                st.markdown("**Waiting to join**")
                if local_mode:
                    st.write("The host adds all players on the shared computer.")
                elif expected is None:
                    st.write("Open lobby — players can keep joining until the host starts.")
                else:
                    for seat in range(expected - joined):
                        st.write(f"Waiting for player {joined + seat + 1}")
        if is_host:
            if local_mode:
                mode_note = (
                    "Physical cards are used; this app records bids and tricks only."
                    if game_mode == "local_scores"
                    else "Pygame opens a separate window on this computer; pass the computer between players."
                )
                st.caption(mode_note)
            else:
                st.caption(
                    "Share the room code. Any number of players can join, subject to the 52-card deck limit. Start when at least two have joined."
                )
            ready = joined >= 2 and (expected is None or joined == expected)
            if st.button("Start game", type="primary", disabled=not ready):
                try:
                    if game_mode == "local_pygame":
                        game = Game.create(
                            [Player(p["name"], p["player_id"]) for p in state["players"]],
                            state["start_round"],
                            state["end_round"],
                            state["double_max"],
                            state.get("dealer_index", 0),
                        )
                        data_store.save_checkpoint(game)
                        store.start_local_pygame(code, name)
                        try:
                            launch_local_pygame(code, name)
                        except Exception:
                            store.reset_local_pygame_lobby(code, name)
                            data_store.clear_checkpoint()
                            raise
                    else:
                        store.start_game(code, name)
                    st.rerun()
                except (ImportError, OSError, ValueError, RuntimeError) as exc:
                    st.error(str(exc))
        else:
            st.info("Waiting for the host to start once at least two players have joined.")
        return

    if state["status"] == "local_pygame_started":
        st.subheader("Local Pygame pass-and-play")
        st.info(
            "The Pygame window runs on the computer hosting this Streamlit app. "
            "Pass that computer between players. This option is intended for a locally run app, "
            "not a remote Streamlit Cloud deployment."
        )
        if is_host and data_store.load_checkpoint() is not None:
            st.warning("Resume only after the previous Pygame window has been closed.")
            if st.button("Open / resume Pygame window", type="primary"):
                try:
                    launch_local_pygame(code, name)
                    st.success("Pygame window opened.")
                except (ImportError, OSError, ValueError, RuntimeError) as exc:
                    st.error(str(exc))
        elif data_store.load_checkpoint() is None:
            st.caption("No active recovery checkpoint remains. The game may have completed.")
        return

    if state["status"] == "complete":
        st.success("Game complete!")
        ordered = sorted(state["scores"].items(), key=lambda item: item[1], reverse=True)
        unique_scores = sorted(set(state["scores"].values()), reverse=True)
        ranks = {score: index + 1 for index, score in enumerate(unique_scores)}
        st.table(
            [{"Rank": ranks[score], "Player": player, "Score": score} for player, score in ordered]
        )
        if is_host and not state.get("history_saved") and st.button("Save game to player records"):
            try:
                store.save_to_history(code, name)
                st.success("Game saved to player records.")
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))
        elif state.get("history_saved"):
            st.success(
                f"Saved as game #{state['history_game_number']} ({state['history_game_id']})."
            )
        return

    if state.get("game_mode") == "local_scores":
        render_local_score_game(code, name, state, players)
        return

    if state.get("trick_history"):
        latest_trick = state["trick_history"][-1]
        trick_signature = f"{code}:{state['round_index']}:{len(state['trick_history'])}"
        if st.session_state.get("last_trick_popup") != trick_signature:
            st.session_state["last_trick_popup"] = trick_signature
            show_trick_winner(latest_trick["winner"], latest_trick["plays"])

    round_no = state["round_sequence"][state["round_index"]]
    up_rounds = state["end_round"] - state["start_round"] + 1
    direction = "UP" if state["round_index"] < up_rounds else "DOWN"
    toolbar_left, toolbar_right = st.columns([3, 1])
    mobile_client = is_mobile_client()
    with toolbar_left:
        if mobile_client:
            mobile_hand_col, mobile_mat_col = st.columns(2)
            with mobile_hand_col:
                show_hand_mobile = st.checkbox(
                    "Your hand", value=False, key=f"mobile_show_hand_{code}"
                )
            with mobile_mat_col:
                show_mat_mobile = st.checkbox("Game mat", value=True, key=f"mobile_show_mat_{code}")
            if show_hand_mobile and show_mat_mobile:
                panel_mode = "Mobile both"
            elif show_hand_mobile:
                panel_mode = "Hand full panel"
            elif show_mat_mobile:
                panel_mode = "Game mat full panel"
            else:
                panel_mode = "Mobile neither"
        else:
            panel_mode = st.radio(
                "View",
                ["Split screen", "Hand full panel", "Game mat full panel"],
                horizontal=True,
                key="panel_mode",
                label_visibility="collapsed",
            )
        show_card_faces = st.checkbox(
            "Show card faces when space allows",
            value=True,
            key="show_card_faces",
        )
    with toolbar_right:
        if st.button("Current scores", use_container_width=True):
            show_scores(state["scores"], players[state["dealer_index"]], state["round_results"])

    ratio = 50
    if panel_mode == "Split screen":
        ratio = st.slider(
            "Resize panels — hand / game mat",
            min_value=25,
            max_value=75,
            value=50,
            step=5,
            help="Choose how much horizontal space each panel receives.",
            key="panel_ratio",
        )

    st.subheader(
        f"Round {state['round_index'] + 1} of {len(state['round_sequence'])} "
        f"— {round_no} card(s) per player — {direction}"
    )
    if state["status"] == "bidding":
        next_player = players[state["bid_order"][state["bid_turn"]]]
        turn_summary = f"Next bid: {next_player}"
    elif state["status"] == "playing":
        turn_summary = f"Current turn: {players[state['current_turn']]}"
    else:
        turn_summary = f"Phase: {state['status'].replace('_', ' ').title()}"
    score_summary = " · ".join(f"{player}: {state['scores'].get(player, 0)}" for player in players)
    st.caption(f"{turn_summary}  |  Scores — {score_summary}")

    player_index = players.index(name)
    hand_col, mat_col = (None, None)
    if panel_mode == "Split screen":
        hand_col, mat_col = st.columns([ratio, 100 - ratio], gap="medium")
    elif panel_mode == "Mobile both":
        hand_col, mat_col = st.container(), st.container()
    elif panel_mode == "Hand full panel":
        hand_col = st.container()
    elif panel_mode == "Game mat full panel":
        mat_col = st.container()
    else:
        st.info("Select Your hand, Game mat, or both to display a panel.")

    if hand_col is not None:
        with hand_col:
            st.markdown("## Your hand")
            if state.get("hands") and state["status"] in {
                "bidding",
                "bids_review",
                "playing",
                "round_review",
            }:
                hand_cards = sorted(
                    [
                        Card(Suit(suit), int(rank))
                        for suit, rank in state["hands"][str(player_index)]
                    ],
                    key=lambda card: (list(Suit).index(card.suit), card.rank),
                )
                st.markdown("**Cards in your hand**")
                narrow_panel = panel_mode == "Split screen" and ratio < 45
                compact_hand = not show_card_faces or narrow_panel
                can_play = state["status"] == "playing" and state["current_turn"] == player_index
                if can_play:
                    led_suit = (
                        Suit(state["trick_plays"][0]["suit"]) if state["trick_plays"] else None
                    )
                    allowed = legal_cards(hand_cards, led_suit)
                    selected_key = f"selected_play_card_{code}_{player_index}"
                    selected_tuple = st.session_state.get(selected_key)
                    selected_card = (
                        Card(Suit(selected_tuple[0]), int(selected_tuple[1]))
                        if selected_tuple
                        else None
                    )
                    if selected_card not in hand_cards or selected_card not in allowed:
                        selected_card = None
                        st.session_state.pop(selected_key, None)
                    newly_selected = render_hand_cards(
                        hand_cards,
                        compact=compact_hand,
                        clickable=True,
                        allowed_cards=allowed,
                        key_prefix="play_card",
                        selected_card=selected_card,
                    )
                    if newly_selected is not None:
                        st.session_state[selected_key] = (
                            newly_selected.suit.value,
                            newly_selected.rank,
                        )
                        st.rerun()
                    selected_tuple = st.session_state.get(selected_key)
                    if selected_tuple:
                        selected_card = Card(Suit(selected_tuple[0]), int(selected_tuple[1]))
                        action_col, clear_col = st.columns(2)
                        with action_col:
                            submit_card = st.button(
                                "Submit card", type="primary", use_container_width=True
                            )
                        with clear_col:
                            clear_card = st.button("Clear selection", use_container_width=True)
                        if clear_card:
                            st.session_state.pop(selected_key, None)
                            st.rerun()
                        if submit_card:
                            try:
                                store.play_card(
                                    code, name, selected_card.suit.value, selected_card.rank
                                )
                                st.session_state.pop(selected_key, None)
                                st.rerun()
                            except ValueError as exc:
                                st.error(str(exc))
                else:
                    st.session_state.pop(f"selected_play_card_{code}_{player_index}", None)
                    render_hand_cards(hand_cards, compact=compact_hand)
            if state["status"] == "bidding":
                bid_index = state["bid_order"][state["bid_turn"]]
                current_bidder = players[bid_index]
                if current_bidder == name:
                    bid = st.number_input(
                        "Your bid",
                        min_value=0,
                        max_value=round_no,
                        step=1,
                        key=f"bid_{state['round_index']}_{name}",
                    )
                    if st.button("Submit bid", type="primary"):
                        try:
                            store.submit_bid(code, name, int(bid))
                            st.rerun()
                        except ValueError as exc:
                            st.error(str(exc))
                else:
                    st.info(f"Waiting for {current_bidder} to bid.")
            elif state["status"] == "bids_review":
                st.info("Bids are locked for review. Only the host can authorize corrections.")
                if is_host:
                    st.write("**Review all bids before card play begins.**")
                    correction_player = st.selectbox(
                        "Select a player whose bid needs correcting",
                        ["No correction"] + players,
                        key=f"bid_correction_player_{state['round_index']}",
                    )
                    if correction_player != "No correction":
                        revised_bid = st.number_input(
                            f"{correction_player}'s corrected bid",
                            min_value=0,
                            max_value=round_no,
                            value=int(state["bids"][correction_player]),
                            step=1,
                            key=f"review_bid_{state['round_index']}_{correction_player}",
                        )
                        if st.button("Save authorized bid correction"):
                            try:
                                store.correct_bid(code, name, correction_player, int(revised_bid))
                                st.rerun()
                            except ValueError as exc:
                                st.error(str(exc))
                    if st.button("All bids good — start playing", type="primary"):
                        try:
                            store.confirm_bids(code, name)
                            st.rerun()
                        except ValueError as exc:
                            st.error(str(exc))
                else:
                    st.info("Waiting for the host to confirm the bids or request a correction.")
            elif state["status"] == "playing":
                if state["current_turn"] != player_index:
                    st.info(f"Waiting for {players[state['current_turn']]} to play.")
                else:
                    st.caption("Select one of the enabled cards above to play it.")
            elif state["status"] == "round_review":
                st.info("All cards have been played. The host reviews the trick totals.")
                if is_host:
                    st.caption(
                        "Correct any player's total if needed; totals must still add up to the round size."
                    )
                    for player in players:
                        corrected = st.number_input(
                            f"{player} tricks",
                            min_value=0,
                            max_value=round_no,
                            value=int(state["tricks"][player]),
                            step=1,
                            key=f"trick_review_{state['round_index']}_{player}",
                        )
                        if st.button(
                            f"Save {player}'s trick correction",
                            key=f"save_trick_{state['round_index']}_{player}",
                        ):
                            try:
                                store.correct_trick_count(code, name, player, int(corrected))
                                st.rerun()
                            except ValueError as exc:
                                st.error(str(exc))
                    if st.button("All trick counts good — score round", type="primary"):
                        try:
                            store.finalize_round(code, name)
                            st.rerun()
                        except ValueError as exc:
                            st.error(str(exc))
                else:
                    st.info("Waiting for the host to confirm the trick totals.")

    if mat_col is not None:
        with mat_col:
            st.markdown("## Game mat")
            st.write(f"**Round:** {round_no} cards — **{direction}**")
            trump_suit, trump_rank = state["trump_card"]
            st.write("**Trump card:**")
            render_hand_cards(
                [Card(Suit(trump_suit), int(trump_rank))],
                compact=not show_card_faces,
            )
            leader_index = state["leader_index"]
            st.write(f"**Led by:** {players[leader_index]}")
            active_index = None
            if state["status"] == "bidding":
                active_index = state["bid_order"][state["bid_turn"]]
                st.write(f"**Bid turn:** {players[active_index]}")
            elif state["status"] == "playing":
                active_index = state["current_turn"]
                st.write(f"**Current turn:** {players[active_index]}")
            else:
                st.write(f"**Phase:** {state['status'].replace('_', ' ').title()}")

            current_plays = state["trick_plays"]
            # Grouped player table: identity | cumulative/bid/tricks | current trick | last trick.
            st.markdown("### Player table")
            st.caption(
                "WILL WIN means the player currently holds the highest card in the trick being played; "
                "it is not a prediction of their final game result. Markers can appear together."
            )
            player_order = [
                (leader_index + offset) % len(players) for offset in range(len(players))
            ]
            current_plays = state["trick_plays"]
            latest_trick = state["trick_history"][-1] if state["trick_history"] else None
            current_by_player = {play["player_index"]: play for play in current_plays}
            last_by_player = (
                {play["player_index"]: play for play in latest_trick["plays"]}
                if latest_trick
                else {}
            )
            current_winner = (
                trick_winner(
                    [
                        (play["player_index"], Card(Suit(play["suit"]), int(play["rank"])))
                        for play in current_plays
                    ],
                    Suit(state["trump_suit"]),
                )
                if current_plays
                else None
            )
            last_leader = latest_trick["plays"][0]["player_index"] if latest_trick else None
            last_winner = (
                next(
                    (
                        play["player_index"]
                        for play in latest_trick["plays"]
                        if play["player"] == latest_trick["winner"]
                    ),
                    None,
                )
                if latest_trick
                else None
            )

            def suit_color(card_play):
                return "#c62828" if card_play["suit"] in ("Hearts", "Diamonds") else "#202020"

            def played_card(card_play):
                if not card_play:
                    return "—"
                return card_label(Card(Suit(card_play["suit"]), int(card_play["rank"])))

            headers = [
                ("Player", 1),
                ("Cumulative score", 1),
                ("Bid called", 1),
                ("Tricks won", 1),
                ("Current card", 1),
                ("Current markers", 1),
                ("Last trick card", 1),
                ("Last trick markers", 1),
            ]
            html_rows = [
                '<div style="width:100%;overflow-x:auto">',
                '<table style="width:100%;min-width:850px;border-collapse:collapse;font-size:0.92rem">',
                '<thead><tr style="background:var(--secondary-background-color)">',
                '<th colspan="1" style="padding:9px;text-align:left;border-bottom:3px solid var(--text-color)">1 · Player</th>',
                '<th colspan="3" style="padding:9px;text-align:center;border-left:3px solid var(--text-color);border-bottom:3px solid var(--text-color)">2 · Cumulative score + Bid + Tricks</th>',
                '<th colspan="2" style="padding:9px;text-align:center;border-left:3px solid var(--text-color);border-bottom:3px solid var(--text-color)">3 · Current card played + Current markers</th>',
                '<th colspan="2" style="padding:9px;text-align:center;border-left:3px solid var(--text-color);border-bottom:3px solid var(--text-color)">4 · Last trick card + markers</th>',
                "</tr><tr>",
            ]
            for col_index, (heading, _) in enumerate(headers):
                separator = (
                    "border-left:3px solid var(--text-color);" if col_index in (1, 4, 6) else ""
                )
                html_rows.append(
                    f'<th style="padding:7px;text-align:left;border-bottom:1px solid #888;{separator}">{heading}</th>'
                )
            html_rows.append("</tr></thead><tbody>")
            for index in player_order:
                player = players[index]
                player_record = state["players"][index]
                color = player_color_hex(player_record.get("color"))
                current_play = current_by_player.get(index)
                last_play = last_by_player.get(index)
                current_markers = []
                if index == leader_index:
                    current_markers.append("LEAD")
                if index == active_index:
                    current_markers.append("TURN")
                if index == current_winner:
                    current_markers.append("WILL WIN")
                last_markers = []
                if index == last_leader:
                    last_markers.append("LED")
                if index == last_winner:
                    last_markers.append("WON")
                values = [
                    f'<span style="font-weight:700;color:{color}">{html.escape(player)}</span>',
                    str(state["scores"].get(player, 0)),
                    str(state["bids"].get(player, "—")),
                    str(state["tricks"].get(player, 0)),
                    f'<span style="font-weight:700;color:{suit_color(current_play) if current_play else "inherit"}">{played_card(current_play)}</span>',
                    " · ".join(current_markers) or "—",
                    f'<span style="font-weight:700;color:{suit_color(last_play) if last_play else "inherit"}">{played_card(last_play)}</span>',
                    " · ".join(last_markers) or "—",
                ]
                html_rows.append("<tr>")
                for col_index, value in enumerate(values):
                    separator = (
                        "border-left:3px solid var(--text-color);" if col_index in (1, 4, 6) else ""
                    )
                    html_rows.append(
                        f'<td style="padding:8px;border-bottom:1px solid #9995;{separator}">{value}</td>'
                    )
                html_rows.append("</tr>")
            html_rows.append("</tbody></table></div>")
            st.markdown("".join(html_rows), unsafe_allow_html=True)

            if state["status"] != "bidding":
                bid_total = sum(int(value) for value in state["bids"].values())
                difference = bid_total - round_no
                if difference > 0:
                    st.info(
                        f"Overcalled by {difference}: bids total {bid_total}, but only {round_no} trick(s) are available."
                    )
                elif difference < 0:
                    st.info(
                        f"Undercalled by {abs(difference)}: bids total {bid_total}, but {round_no} trick(s) are available."
                    )
                else:
                    st.info("Exactly called: total bids match the number of available tricks.")

            if current_plays:
                st.caption("Previous trick remains available while this trick is in progress.")
                if len(state["trick_history"]) > 0:
                    previous = state["trick_history"][-1]
                    previous_cards = " · ".join(
                        f"{play['player']}: {card_label(Card(Suit(play['suit']), int(play['rank'])))}"
                        for play in previous["plays"]
                    )
                    st.info(f"Previous trick — {previous_cards} — {previous['winner']} won")
            else:
                st.caption("No cards played in this trick yet.")

            if state["trick_history"]:
                with st.expander("All previous tricks"):
                    for number, trick in enumerate(state["trick_history"], 1):
                        cards = ", ".join(
                            f"{play['player']}: {card_label(Card(Suit(play['suit']), int(play['rank'])))}"
                            for play in trick["plays"]
                        )
                        st.write(f"Trick {number}: {cards} — **{trick['winner']} won**")


if "room_code" in st.session_state:

    @st.fragment(run_every="3s")
    def live_room(code: str, name: str):
        render_room(code, name)

    live_room(st.session_state["room_code"], st.session_state["player_name"])
else:
    render_landing_page()
