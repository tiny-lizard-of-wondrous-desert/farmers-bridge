import pytest

from cardgame.online import PLAYER_COLORS, OnlineRoomStore


def test_online_room_full_one_trick_game(tmp_path):
    store = OnlineRoomStore(tmp_path / "rooms.sqlite3")
    code, pins = store.create_room(["Ada", "Bea"], 1, 1, False)
    assert store.authenticate(code, "Ada", pins["Ada"])
    assert store.authenticate(code, "Bea", pins["Bea"])
    assert not store.authenticate(code, "Ada", "000000")
    store.start_game(code, "Ada")
    state = store.load(code)
    assert state["status"] == "bidding"
    # Left of dealer bids first; dealer (Ada) bids last.
    store.submit_bid(code, "Bea", 0)
    store.submit_bid(code, "Ada", 0)
    assert store.load(code)["status"] == "bids_review"
    with pytest.raises(ValueError, match="Only the host"):
        store.correct_bid(code, "Bea", "Bea", 0)
    store.correct_bid(code, "Ada", "Bea", 0)
    store.confirm_bids(code, "Ada")
    assert store.load(code)["status"] == "playing"
    # Play the current player's first card, then the next player's.
    for _ in range(2):
        state = store.load(code)
        index = state["current_turn"]
        player = state["players"][index]["name"]
        suit, rank = state["hands"][str(index)][0]
        store.play_card(code, player, suit, rank)
    assert store.load(code)["status"] == "round_review"
    state = store.load(code)
    winner = next(player for player, count in state["tricks"].items() if count == 1)
    store.correct_trick_count(code, "Ada", winner, 0)
    with pytest.raises(ValueError, match="Trick counts must add up"):
        store.finalize_round(code, "Ada")
    store.correct_trick_count(code, "Ada", winner, 1)
    store.finalize_round(code, "Ada")
    assert store.load(code)["status"] == "complete"
    store.save_to_history(code, "Ada", tmp_path / "history")
    rows = (
        __import__("cardgame.storage", fromlist=["CSVStore"])
        .CSVStore(tmp_path / "history")
        .load_history()
    )
    assert len(rows) == 2
    assert {row["players_rank"] for row in rows} == {"1", "2"}


def test_online_rejects_out_of_turn_bid(tmp_path):
    store = OnlineRoomStore(tmp_path / "rooms.sqlite3")
    code, _ = store.create_room(["Ada", "Bea"], 1, 1, False)
    store.start_game(code, "Ada")
    with pytest.raises(ValueError, match="not your turn"):
        store.submit_bid(code, "Ada", 0)


def test_online_bid_review_rejects_dealer_forbidden_total(tmp_path):
    store = OnlineRoomStore(tmp_path / "rooms.sqlite3")
    code, _ = store.create_room(["Ada", "Bea"], 1, 1, False)
    store.start_game(code, "Ada")
    store.submit_bid(code, "Bea", 1)
    with pytest.raises(ValueError, match="[Dd]ealer's bid"):
        store.submit_bid(code, "Ada", 0)


def test_optional_player_pins_and_stable_ids(tmp_path):
    store = OnlineRoomStore(tmp_path / "optional-pins.sqlite3")
    ids = ["saved-user-ada", "saved-user-bea"]
    code, pins = store.create_room(["Ada", "Bea"], 1, 1, False, player_ids=ids, require_pins=False)
    assert pins == {"Ada": "", "Bea": ""}
    assert store.authenticate(code, "Ada", "")
    assert not store.authenticate(code, "Ada", "123456")
    assert store.load(code)["players"][0]["player_id"] == ids[0]


def test_lobby_players_join_with_own_usernames_and_host_waits(tmp_path):
    store = OnlineRoomStore(tmp_path / "joining.sqlite3")
    code, _ = store.create_room(["Host"], 1, 1, False, require_pins=False, expected_players=3)
    assert store.load(code)["expected_players"] == 3
    with pytest.raises(ValueError, match="Waiting for all player seats"):
        store.start_game(code, "Host")
    assert store.join_lobby(code, "Player Two")
    assert store.join_lobby(code, "Player Three")
    state = store.load(code)
    assert [player["name"] for player in state["players"]] == ["Host", "Player Two", "Player Three"]
    assert all(player["joined"] for player in state["players"])
    store.start_game(code, "Host")
    assert store.load(code)["status"] == "bidding"


def test_lobby_rejects_duplicate_or_excess_players(tmp_path):
    store = OnlineRoomStore(tmp_path / "joining-limits.sqlite3")
    code, _ = store.create_room(["Host"], 1, 1, False, require_pins=False, expected_players=2)
    with pytest.raises(ValueError, match="already in this lobby"):
        store.join_lobby(code, "host")
    store.join_lobby(code, "Guest")
    with pytest.raises(ValueError, match="lobby is full"):
        store.join_lobby(code, "Late")


def test_lobby_joiner_sets_private_pin(tmp_path):
    store = OnlineRoomStore(tmp_path / "joining-pins.sqlite3")
    code, host_credentials = store.create_room(
        ["Host"], 1, 1, False, require_pins=True, expected_players=2
    )
    assert store.authenticate(code, "Host", host_credentials["Host"])
    with pytest.raises(ValueError, match="choose a PIN"):
        store.join_lobby(code, "Guest")
    store.join_lobby(code, "Guest", "246810", "stable-guest-id")
    assert store.authenticate(code, "Guest", "246810")
    assert not store.authenticate(code, "Guest", "000000")
    assert store.load(code)["players"][1]["player_id"] == "stable-guest-id"


def test_open_lobby_allows_any_number_of_players_until_host_starts(tmp_path):
    store = OnlineRoomStore(tmp_path / "open-lobby.sqlite3")
    code, _ = store.create_room(["Host"], 1, 2, False, require_pins=False)
    assert store.load(code)["expected_players"] is None
    with pytest.raises(ValueError, match="At least two"):
        store.start_game(code, "Host")
    for name in ("Guest 1", "Guest 2", "Guest 3"):
        assert store.join_lobby(code, name)
    assert len(store.load(code)["players"]) == 4
    store.start_game(code, "Host")
    assert store.load(code)["status"] == "bidding"


def test_open_lobby_respects_physical_deck_capacity(tmp_path):
    store = OnlineRoomStore(tmp_path / "deck-capacity.sqlite3")
    code, _ = store.create_room(["Host"], 1, 13, False, require_pins=False)
    store.join_lobby(code, "Guest 1")
    store.join_lobby(code, "Guest 2")
    with pytest.raises(ValueError, match="Too many players"):
        store.join_lobby(code, "Guest 3")


def test_usernames_keep_letters_numbers_and_common_symbols(tmp_path):
    from cardgame.names import clean_player_name
    from cardgame.storage import CSVStore

    assert clean_player_name("  Alex<script> :) <3 !!!  ") == "Alexscript :) <3 !!!"
    store = CSVStore(tmp_path / "players")
    record = store.add_player("  Alex<script> :) <3 !!!  ")
    assert record["name"] == "Alexscript :) <3 !!!"
    assert store.add_player("Alex<script> :) <3 !!!")["player_id"] == record["player_id"]


def test_player_colors_are_unique_and_saved_for_each_room_member(tmp_path):
    assert len(PLAYER_COLORS) == 52
    assert len(set(PLAYER_COLORS.values())) == 52
    store = OnlineRoomStore(tmp_path / "player-colors.sqlite3")
    code, _ = store.create_room(
        ["Host"], 1, 1, False, require_pins=False, player_colors=["Crimson Red"]
    )
    assert store.load(code)["players"][0]["color"] == "Crimson Red"
    store.join_lobby(code, "Guest", player_color="Ruby Red")
    state = store.load(code)
    assert [player["color"] for player in state["players"]] == ["Crimson Red", "Ruby Red"]
    assert len({player["color"] for player in state["players"]}) == 2
    assert set(PLAYER_COLORS) >= {player["color"] for player in state["players"]}


def test_player_colors_reject_duplicates_and_unavailable_colors(tmp_path):
    store = OnlineRoomStore(tmp_path / "duplicate-colors.sqlite3")
    with pytest.raises(ValueError, match="unique color"):
        store.create_room(
            ["Host", "Guest"],
            1,
            1,
            False,
            require_pins=False,
            player_colors=["Crimson Red", "Crimson Red"],
        )
    code, _ = store.create_room(["Host"], 1, 1, False, require_pins=False)
    with pytest.raises(ValueError, match="available player color"):
        store.join_lobby(code, "Guest", player_color="Crimson Red")
    store.join_lobby(code, "Guest", player_color="Ruby Red")
    with pytest.raises(ValueError, match="available player color"):
        store.join_lobby(code, "Third", player_color="Ruby Red")


def test_player_color_names_are_descriptive_and_legacy_colors_still_resolve():
    from cardgame.online import LEGACY_PLAYER_COLORS, PLAYER_COLORS, player_color_hex

    assert len(PLAYER_COLORS) == 52
    assert all(not name.startswith("Color ") for name in PLAYER_COLORS)
    assert player_color_hex("Color 01") == PLAYER_COLORS[LEGACY_PLAYER_COLORS["Color 01"]]
    assert player_color_hex("Crimson Red") == PLAYER_COLORS["Crimson Red"]


def test_player_can_reconnect_to_started_room_without_becoming_duplicate(tmp_path):
    database = tmp_path / "reconnect.sqlite3"
    store = OnlineRoomStore(database)
    code, _ = store.create_room(["Host"], 1, 1, False, require_pins=False)
    store.join_lobby(code, "Guest", player_color="Ruby Red")
    store.start_game(code, "Host")

    # A new app session/store instance can authenticate the existing player.
    reconnected_store = OnlineRoomStore(database)
    assert reconnected_store.authenticate(code, "Guest", "")
    state = reconnected_store.load(code)
    assert [player["name"] for player in state["players"]] == ["Host", "Guest"]
    assert state["status"] == "bidding"


def test_legacy_color_label_reserves_its_descriptive_color(tmp_path):
    import json

    from cardgame.online import canonical_player_color

    store = OnlineRoomStore(tmp_path / "legacy-colors.sqlite3")
    code, _ = store.create_room(["Host"], 1, 1, False, require_pins=False)
    state = store.load(code)
    state["players"][0]["color"] = "Color 01"
    with store._connect() as db:
        db.execute("UPDATE rooms SET payload=? WHERE code=?", (json.dumps(state), code))
    assert canonical_player_color("Color 01") == "Crimson Red"
    with pytest.raises(ValueError, match="available player color"):
        store.join_lobby(code, "Guest", player_color="Crimson Red")


def test_local_score_lobby_uses_reviewed_bids_and_tricks(tmp_path):
    store = OnlineRoomStore(tmp_path / "local-scores.sqlite3")
    code, _ = store.create_room(["Host"], 1, 1, False, require_pins=False, game_mode="local_scores")
    store.join_lobby(code, "Guest", player_color="Ruby Red")
    store.start_game(code, "Host")

    state = store.load(code)
    assert state["status"] == "manual_bidding"
    assert state["hands"] == {}
    assert state["trump_card"] is None

    store.submit_manual_bids(code, "Host", {"Host": 0, "Guest": 0})
    assert store.load(code)["status"] == "manual_bids_review"
    store.correct_bid(code, "Host", "Guest", 0)
    store.confirm_bids(code, "Host")
    assert store.load(code)["status"] == "manual_tricks"

    store.submit_manual_tricks(code, "Host", {"Host": 1, "Guest": 0})
    assert store.load(code)["status"] == "manual_round_review"
    store.finalize_round(code, "Host")

    state = store.load(code)
    assert state["status"] == "complete"
    assert state["scores"]["Host"] == -1
    assert state["scores"]["Guest"] == 10
    store.save_to_history(code, "Host", tmp_path / "history")
    from cardgame.storage import CSVStore

    assert len(CSVStore(tmp_path / "history").load_history()) == 2


def test_local_score_mode_rejects_invalid_bid_and_trick_totals(tmp_path):
    store = OnlineRoomStore(tmp_path / "local-score-validation.sqlite3")
    code, _ = store.create_room(["Host"], 1, 1, False, require_pins=False, game_mode="local_scores")
    store.join_lobby(code, "Guest", player_color="Ruby Red")
    store.start_game(code, "Host")

    with pytest.raises(ValueError, match="dealer's bid"):
        store.submit_manual_bids(code, "Host", {"Host": 0, "Guest": 1})
    store.submit_manual_bids(code, "Host", {"Host": 0, "Guest": 0})
    store.confirm_bids(code, "Host")
    with pytest.raises(ValueError, match="add up to 1"):
        store.submit_manual_tricks(code, "Host", {"Host": 0, "Guest": 0})


def test_local_pygame_lobby_requires_two_players_and_can_be_completed(tmp_path):
    from cardgame.engine import Game
    from cardgame.models import Player

    database = tmp_path / "local-pygame.sqlite3"
    store = OnlineRoomStore(database)
    code, _ = store.create_room(["Host"], 1, 1, False, require_pins=False, game_mode="local_pygame")
    with pytest.raises(ValueError, match="At least two"):
        store.start_local_pygame(code, "Host")
    store.join_lobby(code, "Guest", player_color="Ruby Red")
    with pytest.raises(ValueError, match="local Pygame start flow"):
        store.start_game(code, "Host")
    store.start_local_pygame(code, "Host")
    assert store.load(code)["round_sequence"] == [1]

    game = Game.create([Player("Host", "h"), Player("Guest", "g")], 1, 1, False)
    game.accept_round({"Host": 0, "Guest": 0}, {"Host": 1, "Guest": 0})
    store.complete_local_pygame(code, "Host", game, tmp_path / "history")

    state = store.load(code)
    assert state["status"] == "complete"
    assert state["history_saved"] is True
    assert state["scores"] == {"Host": -1, "Guest": 10}


def test_default_player_colors_are_visually_spread_and_used_in_room_order(tmp_path):
    from cardgame.online import PLAYER_COLOR_DEFAULT_ORDER

    assert len(PLAYER_COLOR_DEFAULT_ORDER) == 52
    assert len(set(PLAYER_COLOR_DEFAULT_ORDER)) == 52
    assert set(PLAYER_COLOR_DEFAULT_ORDER) == set(PLAYER_COLORS)
    assert PLAYER_COLOR_DEFAULT_ORDER[:4] == (
        "Crimson Red",
        "Chartreuse",
        "Violet",
        "Teal",
    )

    store = OnlineRoomStore(tmp_path / "default-color-order.sqlite3")
    code, _ = store.create_room(["Ada", "Bea", "Chris", "Dee"], 1, 1, False, require_pins=False)
    assert [player["color"] for player in store.load(code)["players"]] == list(
        PLAYER_COLOR_DEFAULT_ORDER[:4]
    )


def test_reconnect_room_list_contains_only_unfinished_rooms_and_existing_names(tmp_path):
    import json

    store = OnlineRoomStore(tmp_path / "reconnect-list.sqlite3")
    active_code, _ = store.create_room(
        ["Host"], 1, 1, False, require_pins=False, game_mode="online"
    )
    store.join_lobby(active_code, "Guest", player_color="Ruby Red")
    store.start_game(active_code, "Host")

    local_code, _ = store.create_room(
        ["Local Host"], 1, 1, False, require_pins=False, game_mode="local_scores"
    )

    completed_code, _ = store.create_room(
        ["Finished Host"], 1, 1, False, require_pins=False, game_mode="online"
    )
    completed_state = store.load(completed_code)
    completed_state["status"] = "complete"
    with store._connect() as db:
        db.execute(
            "UPDATE rooms SET payload=? WHERE code=?",
            (json.dumps(completed_state), completed_code),
        )

    rooms = {room["code"]: room for room in store.list_reconnectable_rooms()}
    assert set(rooms) == {active_code, local_code}
    assert rooms[active_code]["players"] == ["Host", "Guest"]
    assert rooms[active_code]["status"] == "bidding"
    assert rooms[local_code]["game_mode"] == "local_scores"
    assert "pin_hash" not in rooms[active_code]


def test_room_cleanup_removes_old_lobbies_and_two_week_inactive_rooms(tmp_path):
    import json

    from cardgame.online import ROOM_INACTIVE_TTL_SECONDS, ROOM_LOBBY_TTL_SECONDS

    store = OnlineRoomStore(tmp_path / "room-cleanup.sqlite3")
    old_lobby, _ = store.create_room(["Old lobby"], 1, 1, False, require_pins=False)
    recent_lobby, _ = store.create_room(["Recent lobby"], 1, 1, False, require_pins=False)
    inactive_game, _ = store.create_room(["Inactive game"], 1, 1, False, require_pins=False)
    active_game, _ = store.create_room(["Active game"], 1, 1, False, require_pins=False)

    now = 2_000_000_000.0
    states = {
        old_lobby: ("lobby", now - ROOM_LOBBY_TTL_SECONDS - 1, now - 10),
        recent_lobby: ("lobby", now - ROOM_LOBBY_TTL_SECONDS + 1, now - 1),
        inactive_game: ("playing", now - 30 * 24 * 60 * 60, now - ROOM_INACTIVE_TTL_SECONDS - 1),
        active_game: ("playing", now - 30 * 24 * 60 * 60, now - ROOM_INACTIVE_TTL_SECONDS + 1),
    }
    with store._connect() as db:
        for code, (status, created_at, last_activity_at) in states.items():
            state = json.loads(
                db.execute("SELECT payload FROM rooms WHERE code=?", (code,)).fetchone()["payload"]
            )
            state.update(
                status=status,
                created_at=created_at,
                last_activity_at=last_activity_at,
            )
            db.execute("UPDATE rooms SET payload=? WHERE code=?", (json.dumps(state), code))

    deleted = store.cleanup_expired_rooms(now=now)
    assert set(deleted) == {old_lobby, inactive_game}
    assert store.load(old_lobby) is None
    assert store.load(inactive_game) is None
    assert store.load(recent_lobby) is not None
    assert store.load(active_game) is not None


def test_room_mutations_refresh_last_activity_timestamp(tmp_path):
    store = OnlineRoomStore(tmp_path / "room-activity.sqlite3")
    code, _ = store.create_room(["Host"], 1, 1, False, require_pins=False)
    before = store.load(code)["last_activity_at"]

    store.join_lobby(code, "Guest", player_color="Ruby Red")

    after = store.load(code)["last_activity_at"]
    assert after >= before
    assert after > 0


def test_discard_completed_game_removes_unsaved_room_only_for_host(tmp_path):
    import json

    store = OnlineRoomStore(tmp_path / "discard-game.sqlite3")
    code, _ = store.create_room(["Host"], 1, 1, False, require_pins=False)
    state = store.load(code)
    state["status"] = "complete"
    state["history_saved"] = False
    with store._connect() as db:
        db.execute("UPDATE rooms SET payload=? WHERE code=?", (json.dumps(state), code))

    with pytest.raises(ValueError, match="Only the host"):
        store.discard_completed_room(code, "Guest")
    store.discard_completed_room(code, "Host")
    assert store.load(code) is None


def test_discard_rejects_in_progress_or_already_saved_game(tmp_path):
    import json

    store = OnlineRoomStore(tmp_path / "discard-guards.sqlite3")
    in_progress, _ = store.create_room(["Host"], 1, 1, False, require_pins=False)
    with pytest.raises(ValueError, match="Only completed"):
        store.discard_completed_room(in_progress, "Host")

    saved, _ = store.create_room(["Host"], 1, 1, False, require_pins=False)
    state = store.load(saved)
    state.update(status="complete", history_saved=True)
    with store._connect() as db:
        db.execute("UPDATE rooms SET payload=? WHERE code=?", (json.dumps(state), saved))
    with pytest.raises(ValueError, match="already saved"):
        store.discard_completed_room(saved, "Host")


def test_local_pygame_checkpoints_refresh_room_inactivity_timestamp(tmp_path):
    store = OnlineRoomStore(tmp_path / "local-pygame-activity.sqlite3")
    code, _ = store.create_room(
        ["Host", "Guest"], 1, 1, False, require_pins=False, game_mode="local_pygame"
    )
    store.start_local_pygame(code, "Host")
    before = store.load(code)["last_activity_at"]

    updated_at = store.touch_local_pygame_activity(code, "Host")

    state = store.load(code)
    assert updated_at >= before
    assert state["last_activity_at"] == updated_at
    with pytest.raises(ValueError, match="Only the host"):
        store.touch_local_pygame_activity(code, "Guest")


def test_completed_room_can_return_to_lobby_for_a_fresh_game(tmp_path):
    import json
    import time

    store = OnlineRoomStore(tmp_path / "rematch.sqlite3")
    code, pins = store.create_room(
        ["Host", "Guest"],
        1,
        2,
        False,
        require_pins=True,
        player_colors=["Crimson Red", "Chartreuse"],
    )
    completed = store.load(code)
    completed.update(
        status="complete",
        history_saved=True,
        history_game_id="previous-game-id",
        history_game_number=12,
        game_number=1,
        scores={"Host": 125, "Guest": 80},
        round_sequence=[1, 2, 1],
        round_index=3,
        bids={"Host": 1, "Guest": 0},
        tricks={"Host": 1, "Guest": 0},
        hands={"0": [], "1": []},
        trump_suit="Spades",
        trump_card=["Spades", 14],
        trick_plays=[{"player_index": 0, "player": "Host", "suit": "Spades", "rank": 14}],
        trick_history=[{"plays": [], "winner": "Host"}],
        round_results=[{"round": 1}],
    )
    old_created_at = time.time() - 10_000
    completed["created_at"] = old_created_at
    with store._connect() as db:
        db.execute("UPDATE rooms SET payload=? WHERE code=?", (json.dumps(completed), code))

    state = store.prepare_next_game_lobby(code, "Host", 2, 3, True)

    assert state["status"] == "lobby"
    assert state["game_number"] == 2
    assert state["start_round"] == 2
    assert state["end_round"] == 3
    assert state["double_max"] is True
    assert state["round_sequence"] == []
    assert state["round_index"] == 0
    assert state["dealer_index"] == 0
    assert state["scores"] == {"Host": 0, "Guest": 0}
    assert state["hands"] == {}
    assert state["trump_card"] is None
    assert state["trump_suit"] is None
    assert state["bids"] == {}
    assert state["tricks"] == {}
    assert state["trick_plays"] == []
    assert state["trick_history"] == []
    assert state["round_results"] == []
    assert state["history_saved"] is False
    assert "history_game_id" not in state
    assert [player["name"] for player in state["players"]] == ["Host", "Guest"]
    assert [player["color"] for player in state["players"]] == ["Crimson Red", "Chartreuse"]
    assert all(player["pin_enabled"] for player in state["players"])
    assert store.authenticate(code, "Host", pins["Host"])
    assert store.authenticate(code, "Guest", pins["Guest"])
    assert state["expected_players"] is None
    assert state["created_at"] > old_created_at

    store.leave_lobby(code, "Guest")
    with pytest.raises(ValueError, match="At least two"):
        store.start_game(code, "Host")
    store.join_lobby(code, "New Guest", pin="123456", player_color="Violet")
    state = store.load(code)
    assert state["status"] == "lobby"
    assert len(state["players"]) == 2
    store.start_game(code, "Host")
    started = store.load(code)
    assert started["status"] == "bidding"
    assert started["round_sequence"] == [2, 3, 3, 2]
    assert started["scores"] == {"Host": 0, "New Guest": 0}


def test_rematch_requires_saved_previous_game_and_valid_round_settings(tmp_path):
    import json

    store = OnlineRoomStore(tmp_path / "rematch-validation.sqlite3")
    code, _ = store.create_room(["Host", "Guest"], 1, 1, False, require_pins=False)
    state = store.load(code)
    state["status"] = "complete"
    state["history_saved"] = False
    with store._connect() as db:
        db.execute("UPDATE rooms SET payload=? WHERE code=?", (json.dumps(state), code))
    with pytest.raises(ValueError, match="Save the completed game"):
        store.prepare_next_game_lobby(code, "Host", 1, 1, False)

    state["history_saved"] = True
    with store._connect() as db:
        db.execute("UPDATE rooms SET payload=? WHERE code=?", (json.dumps(state), code))
    with pytest.raises(ValueError, match="starting round"):
        store.prepare_next_game_lobby(code, "Host", 2, 1, False)
    with pytest.raises(ValueError, match="Only the host"):
        store.prepare_next_game_lobby(code, "Guest", 1, 1, False)


def test_lobby_players_can_leave_and_host_can_remove_players(tmp_path):
    store = OnlineRoomStore(tmp_path / "lobby-leave.sqlite3")
    code, _ = store.create_room(["Host"], 1, 2, False, require_pins=False)
    store.join_lobby(code, "Guest", player_color="Ruby Red")
    store.join_lobby(code, "Other", player_color="Violet")

    with pytest.raises(ValueError, match="host cannot leave"):
        store.leave_lobby(code, "Host")
    store.leave_lobby(code, "Guest")
    assert [player["name"] for player in store.load(code)["players"]] == ["Host", "Other"]

    with pytest.raises(ValueError, match="Only the host"):
        store.remove_lobby_player(code, "Other", "Host")
    with pytest.raises(ValueError, match="cannot remove themselves"):
        store.remove_lobby_player(code, "Host", "Host")
    store.remove_lobby_player(code, "Host", "Other")
    assert [player["name"] for player in store.load(code)["players"]] == ["Host"]
    store.join_lobby(code, "Guest", player_color="Ruby Red")
    assert [player["name"] for player in store.load(code)["players"]] == ["Host", "Guest"]


def test_players_cannot_leave_after_lobby_starts(tmp_path):
    store = OnlineRoomStore(tmp_path / "leave-after-start.sqlite3")
    code, _ = store.create_room(["Host", "Guest"], 1, 1, False, require_pins=False)
    store.start_game(code, "Host")
    with pytest.raises(ValueError, match="only leave before"):
        store.leave_lobby(code, "Guest")


def test_completed_online_game_is_saved_then_rematched_in_same_room(tmp_path):
    import json

    from cardgame.storage import CSVStore

    history_dir = tmp_path / "rematch-history"
    store = OnlineRoomStore(tmp_path / "online-rematch-integration.sqlite3")
    code, _ = store.create_room(
        ["Host", "Guest"],
        1,
        1,
        False,
        require_pins=False,
        player_colors=["Crimson Red", "Chartreuse"],
    )
    store.start_game(code, "Host")
    store.submit_bid(code, "Guest", 0)
    store.submit_bid(code, "Host", 0)
    store.confirm_bids(code, "Host")
    for _ in range(2):
        state = store.load(code)
        player_index = state["current_turn"]
        player_name = state["players"][player_index]["name"]
        suit, rank = state["hands"][str(player_index)][0]
        store.play_card(code, player_name, suit, rank)
    state = store.load(code)
    store.finalize_round(code, "Host")
    state = store.load(code)
    assert state["status"] == "complete"
    assert not state.get("history_saved", False)

    store.save_to_history(code, "Host", history_dir)
    saved_rows = CSVStore(history_dir).load_history()
    assert len(saved_rows) == 2

    rematch = store.prepare_next_game_lobby(code, "Host", 1, 2, True)
    assert rematch["status"] == "lobby"
    assert rematch["scores"] == {"Host": 0, "Guest": 0}
    assert rematch["game_number"] == 2
    assert rematch["history_saved"] is False
    assert len(CSVStore(history_dir).load_history()) == 2

    # A later game from this same room must get a distinct history ID.
    state = store.load(code)
    state.update(
        status="complete",
        round_sequence=[1],
        round_index=1,
        dealer_index=1,
        scores={"Host": 0, "Guest": 10},
        round_results=[
            {
                "round": 1,
                "bids": {"Host": 0, "Guest": 0},
                "tricks": {"Host": 0, "Guest": 1},
                "points": {"Host": 0, "Guest": 10},
                "scores": {"Host": 0, "Guest": 10},
            }
        ],
    )
    with store._connect() as db:
        db.execute("UPDATE rooms SET payload=? WHERE code=?", (json.dumps(state), code))
    store.save_to_history(code, "Host", history_dir)
    all_rows = CSVStore(history_dir).load_history()
    assert len(all_rows) == 4
    assert len({row["game_id"] for row in all_rows}) == 2
    assert {row["game_number"] for row in all_rows} == {"1", "2"}
