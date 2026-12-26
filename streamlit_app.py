"""DISPLAY: lobby and room screens (game screens are in display.py). Online play with durable SQLite state and live room refresh."""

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

import display  # noqa: E402
from cardgame.engine import Game  # noqa: E402
from cardgame.models import Player  # noqa: E402
from cardgame.names import clean_player_name  # noqa: E402
from cardgame.online import (
    PLAYER_COLOR_DEFAULT_ORDER,
    OnlineRoomStore,
    canonical_player_color,
    player_color_hex,
)  # noqa: E402
from cardgame.storage import CSVStore  # noqa: E402

st.set_page_config(page_title="Farmer's Bridge", layout="wide")


st.markdown(display.CSS, unsafe_allow_html=True)


# Optional private-repository backup settings are stored in Streamlit Secrets.
try:
    for secret_name, environment_name in (
        ("FARMERS_BRIDGE_BACKUP_REPO", "FARMERS_BRIDGE_BACKUP_REPO"),
        ("FARMERS_BRIDGE_BACKUP_TOKEN", "FARMERS_BRIDGE_BACKUP_TOKEN"),
        ("FARMERS_BRIDGE_BACKUP_BRANCH", "FARMERS_BRIDGE_BACKUP_BRANCH"),
    ):
        if secret_name in st.secrets:
            os.environ[environment_name] = str(st.secrets[secret_name])
except FileNotFoundError:
    pass  # no secrets file, e.g. running on your own laptop

data_store = CSVStore()
store = OnlineRoomStore()
if store.backup:
    st.success("Private GitHub backup is configured for player records and live rooms.")
else:
    st.warning(
        "No durable cloud backup is configured. On Streamlit hosting, local files may be "
        "lost after a restart. Configure the private backup settings described in ONLINE_PLAY.md."
    )


def render_fit_table(rows: list[dict]) -> None:
    """Render a compact content-width table with horizontal overflow when needed."""
    if not rows:
        return
    headers = list(rows[0])
    parts = [
        "<style>.fb-fit-table-wrap{max-width:100%;overflow-x:auto}"
        ".fb-fit-table{display:inline-table;width:max-content;max-width:none;"
        "border-collapse:collapse;color:var(--text-color)}"
        ".fb-fit-table th,.fb-fit-table td{white-space:nowrap;padding:7px 10px;"
        "border-bottom:1px solid var(--text-color)}</style>",
        '<div class="fb-fit-table-wrap"><table class="fb-fit-table">',
        '<thead><tr style="background:var(--secondary-background-color)">',
    ]
    parts.extend(f"<th>{html.escape(str(header))}</th>" for header in headers)
    parts.append("</tr></thead><tbody>")
    for row in rows:
        parts.append("<tr>")
        parts.extend(f"<td>{html.escape(str(row.get(header, '')))}</td>" for header in headers)
        parts.append("</tr>")
    parts.append("</tbody></table></div>")
    st.markdown("".join(parts), unsafe_allow_html=True)


def render_landing_page():
    """Create, join or reconnect to a room before displaying the game."""
    choice = st.radio(
        "What would you like to do?",
        ["Join a lobby", "Create a lobby", "Reconnect to a game"],
        index=0,
        horizontal=True,
        key="landing_choice_default_join",
    )
    if choice == "Create a lobby":
        st.subheader("Create a game lobby")
        st.info(
            "Room cleanup: lobbies that have not started are automatically removed 2 hours "
            "after creation. Other rooms are removed after 2 weeks without game activity."
        )
        mode_labels = {
            "Online — each player joins from their own device": "online",
            "Local — physical cards with score entry": "local_scores",
            "Local — pass-and-play on this computer": "local_pygame",
        }
        with st.form("create_room"):
            host_username = st.text_input("Host username")
            host_color = st.selectbox(
                "Host player color",
                list(PLAYER_COLOR_DEFAULT_ORDER),
                format_func=lambda color: color,
            )
            game_mode_label = st.selectbox("Game type", list(mode_labels))
            start_round = st.number_input("Starting hand size", min_value=1, max_value=13, value=1)
            end_round = st.number_input("Maximum hand size", min_value=1, max_value=13, value=7)
            double_max = st.checkbox("Play the maximum hand size twice", value=True)
            require_pins = st.checkbox(
                "Require a private player PIN (online games only)", value=False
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
    elif choice == "Join a lobby":
        st.subheader("Join an existing online lobby")
        room_input = st.text_input("Room code", key="join_room_code").strip().upper()
        verified_code_key = "join_verified_room_code"
        if st.session_state.get(verified_code_key) != room_input:
            st.session_state.pop(verified_code_key, None)

        verify_col, _ = st.columns([1, 3])
        with verify_col:
            verify_room = st.button(
                "Verify room code",
                type="primary",
                key="verify_join_room_code",
                disabled=not room_input,
            )
        if verify_room:
            candidate = store.load(room_input)
            if not candidate:
                st.session_state["join_room_message"] = (
                    "Room code not found. Check the code and try again."
                )
            elif candidate.get("game_mode", "online") != "online":
                st.session_state["join_room_message"] = (
                    "This is a local game lobby. The host adds players on the shared computer."
                )
            elif candidate.get("status") != "lobby":
                st.session_state["join_room_message"] = (
                    "This game has already started. Use Reconnect to a game instead."
                )
            else:
                st.session_state[verified_code_key] = room_input
                st.session_state["join_room_message"] = (
                    "Room verified. Enter your player details below."
                )
            st.rerun()

        message = st.session_state.pop("join_room_message", None)
        if message:
            st.info(message)

        if st.session_state.get(verified_code_key) == room_input and room_input:
            room_preview = store.load(room_input)
            if room_preview and room_preview.get("status") == "lobby":
                existing_names = {
                    player["name"].casefold() for player in room_preview.get("players", [])
                }
                used_colors = {
                    canonical_player_color(player.get("color"))
                    for player in room_preview.get("players", [])
                }
                available_colors = [
                    color for color in PLAYER_COLOR_DEFAULT_ORDER if color not in used_colors
                ]
                if room_preview.get("require_pins", True):
                    st.caption("This room requires each joining player to choose a private PIN.")
                else:
                    st.caption("PIN protection is disabled for this room; no PIN is needed.")
                with st.form("join_room_details"):
                    name_input = clean_player_name(st.text_input("Username"))
                    if name_input and name_input.casefold() in existing_names:
                        st.warning(
                            "That name is already in this room. Use Reconnect to a game instead."
                        )
                    selected_color = st.selectbox(
                        "Choose your player color",
                        available_colors,
                        format_func=lambda color: color,
                        disabled=not available_colors,
                    )
                    if room_preview.get("require_pins", True):
                        pin_input = st.text_input("Choose your player PIN", type="password")
                    else:
                        pin_input = ""
                    connect = st.form_submit_button(
                        "Join lobby",
                        type="primary",
                        disabled=not available_colors,
                    )
                if connect:
                    try:
                        if not name_input:
                            raise ValueError("Enter a username.")
                        if name_input.casefold() in existing_names:
                            raise ValueError(
                                "That username is already in this room. Use Reconnect."
                            )
                        # Recheck the code and lobby status at submit time; it may have started meanwhile.
                        room = store.load(room_input)
                        if not room or room.get("status") != "lobby":
                            raise ValueError(
                                "This lobby is no longer open. Use Reconnect to a game."
                            )
                        if room.get("game_mode", "online") != "online":
                            raise ValueError(
                                "This room is for local play and cannot be joined remotely."
                            )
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
                            st.session_state.pop(verified_code_key, None)
                            st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))

    else:
        st.subheader("Reconnect to an existing game")
        reconnectable_rooms = store.list_reconnectable_rooms()
        if not reconnectable_rooms:
            st.info("There are no unfinished rooms available to reconnect to.")
        else:
            room_labels = {
                (
                    f"{room['code']} · {room['status'].replace('_', ' ').title()} · "
                    f"{len(room['players'])} player(s) · {room['game_mode'].replace('_', ' ')}"
                ): room["code"]
                for room in reconnectable_rooms
            }
            selected_room_label = st.selectbox(
                "Choose an available game",
                list(room_labels),
                key="reconnect_room_choice",
            )
            reconnect_code = room_labels[selected_room_label]
            reconnect_room = store.load(reconnect_code)
            room_players = [player["name"] for player in reconnect_room["players"]]
            with st.form("reconnect_existing_player"):
                reconnect_name = st.selectbox(
                    "Choose your existing username",
                    room_players,
                    key=f"reconnect_player_{reconnect_code}",
                )
                matching_player = next(
                    player
                    for player in reconnect_room["players"]
                    if player["name"] == reconnect_name
                )
                if matching_player.get("pin_enabled", True):
                    reconnect_pin = st.text_input("Your existing player PIN", type="password")
                else:
                    reconnect_pin = ""
                    st.caption("This player does not have PIN protection enabled.")
                reconnect = st.form_submit_button("Reconnect", type="primary")
            if reconnect:
                if store.authenticate(reconnect_code, reconnect_name, reconnect_pin):
                    if (
                        reconnect_room.get("game_mode", "online") != "online"
                        and reconnect_name != reconnect_room["players"][0]["name"]
                    ):
                        st.error(
                            "Local games can only be reopened by the host on the shared computer."
                        )
                    else:
                        st.session_state.update(
                            room_code=reconnect_code,
                            player_name=reconnect_name,
                        )
                        st.rerun()
                else:
                    st.error("The PIN is incorrect. Choose the player name you originally used.")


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
    if name not in players:
        st.warning("Your player is no longer in this lobby.")
        if st.button("Return to start/join", key=f"removed_player_exit_{code}"):
            st.session_state.pop("room_code", None)
            st.session_state.pop("player_name", None)
            st.rerun()
        return
    is_host = name == players[0]
    st.caption(f"Room {code}")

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
                available_colors = [
                    color for color in PLAYER_COLOR_DEFAULT_ORDER if color not in used_colors
                ]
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
        if is_host and len(players) > 1:
            with st.expander("Manage players in this lobby"):
                player_to_remove = st.selectbox(
                    "Remove a player", players[1:], key=f"remove_lobby_player_{code}"
                )
                if st.button("Remove selected player", key=f"remove_lobby_player_button_{code}"):
                    try:
                        store.remove_lobby_player(code, name, player_to_remove)
                        st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))
        elif not is_host and not local_mode:
            if st.button("Leave lobby", key=f"leave_lobby_{code}"):
                try:
                    store.leave_lobby(code, name)
                    st.session_state.pop("room_code", None)
                    st.session_state.pop("player_name", None)
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))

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
            dealer = st.selectbox("First dealer", range(joined), format_func=players.__getitem__)
            if st.button("Start game", type="primary", disabled=not ready):
                try:
                    if game_mode == "local_pygame":
                        game = Game.create(
                            [Player(p["name"], p["player_id"]) for p in state["players"]],
                            state["start_round"],
                            state["end_round"],
                            state["double_max"],
                            dealer,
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
                        store.start_game(code, name, dealer)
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

    display.render_options()
    if state["status"] == "complete":
        st.success("Game complete!")
        ordered = sorted(state["scores"].items(), key=lambda item: item[1], reverse=True)
        unique_scores = sorted(set(state["scores"].values()), reverse=True)
        ranks = {score: index + 1 for index, score in enumerate(unique_scores)}
        st.table([{"Rank": ranks[sc], "Player": pl, "Score": sc} for pl, sc in ordered])
        if is_host:
            display.render_fixes(code, name, state, players, store)
        with st.expander("Round by round scores", expanded=False):
            display.render_scores(state, players)
        display.render_last_trick(state)
        if is_host:
            if not state.get("history_saved"):
                save_col, discard_col = st.columns(2)
                with save_col:
                    save_game = st.button(
                        "Save game to player records",
                        type="primary",
                        key=f"save_completed_game_{code}",
                        use_container_width=True,
                    )
                with discard_col:
                    discard_game = st.button(
                        "Discard game",
                        key=f"discard_completed_game_{code}",
                        use_container_width=True,
                    )
                if save_game:
                    try:
                        store.save_to_history(code, name)
                        st.success("Game saved to player records.")
                        st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))
                if discard_game:
                    st.session_state[f"confirm_discard_{code}"] = True
                    st.rerun()
                if st.session_state.get(f"confirm_discard_{code}"):
                    st.warning(
                        "Discard this completed game? It will be removed from the room list and "
                        "will not be added to player history. This cannot be undone."
                    )
                    confirm_col, cancel_col = st.columns(2)
                    with confirm_col:
                        confirm_discard = st.button(
                            "Yes, discard game", type="primary", key=f"confirm_discard_yes_{code}"
                        )
                    with cancel_col:
                        cancel_discard = st.button("Keep game", key=f"confirm_discard_no_{code}")
                    if confirm_discard:
                        try:
                            store.discard_completed_room(code, name)
                            st.session_state.pop(f"confirm_discard_{code}", None)
                            for session_key in ("room_code", "player_name"):
                                st.session_state.pop(session_key, None)
                            st.rerun()
                        except ValueError as exc:
                            st.error(str(exc))
                    if cancel_discard:
                        st.session_state.pop(f"confirm_discard_{code}", None)
                        st.rerun()
            else:
                st.success(
                    f"Saved as game #{state['history_game_number']} ({state['history_game_id']})."
                )

            max_hand = min(13, 51 // max(1, len(players)))
            rematch_number = int(state.get("game_number", 1))
            with st.expander("Start another game in this lobby", expanded=True):
                st.write(
                    "The previous game will be saved to player records if it has not already "
                    "been saved. Current players, colors and PINs stay in this room; scores, "
                    "cards and round history reset. After returning to the lobby, players may "
                    "leave or new players may join until you start the next game."
                )
                with st.form(f"prepare_rematch_{code}_{rematch_number}"):
                    rematch_start = st.number_input(
                        "Starting hand size",
                        min_value=1,
                        max_value=max_hand,
                        value=min(max(1, int(state.get("start_round", 1))), max_hand),
                        key=f"rematch_start_{code}_{rematch_number}",
                    )
                    rematch_end = st.number_input(
                        "Maximum hand size",
                        min_value=int(rematch_start),
                        max_value=max_hand,
                        value=min(
                            max(int(state.get("end_round", max_hand)), int(rematch_start)), max_hand
                        ),
                        key=f"rematch_end_{code}_{rematch_number}",
                    )
                    rematch_double = st.checkbox(
                        "Play the maximum hand size twice",
                        value=bool(state.get("double_max", True)),
                        key=f"rematch_double_{code}_{rematch_number}",
                    )
                    start_new_game = st.form_submit_button("Yes, start a new game", type="primary")
                if start_new_game:
                    try:
                        # Preserve the previous result before resetting this room.
                        latest_state = store.load(code)
                        if latest_state and not latest_state.get("history_saved"):
                            store.save_to_history(code, name)
                        store.prepare_next_game_lobby(
                            code, name, int(rematch_start), int(rematch_end), rematch_double
                        )
                        st.session_state.pop(f"confirm_discard_{code}", None)
                        st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))
        else:
            st.info(
                "The host can save the completed game and return everyone to this lobby for another game."
            )
        return

    if is_host:
        display.render_fixes(code, name, state, players, store)
    if state.get("game_mode") == "local_scores":
        display.render_local(code, name, state, players, store)
    else:
        display.render_table(code, name, state, players, store)


@st.fragment(run_every="2s")
def watch_room(code: str, seen: dict | None):
    """Redraw the page only when another device has changed the room."""
    state = store.load(code)
    showing = st.session_state.get("showing_pause")
    expired = showing and state and not display.view.active_pause(state)
    if expired:
        st.session_state.pop("showing_pause")
    if state != seen or expired:
        st.rerun()


if "room_code" in st.session_state:
    room_code = st.session_state["room_code"]
    store.advance(room_code)
    seen = store.load(room_code)
    render_room(room_code, st.session_state["player_name"])
    watch_room(room_code, seen)
else:
    st.title("Farmer's Bridge")
    render_landing_page()
