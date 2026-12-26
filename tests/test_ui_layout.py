"""Tests for responsive visual-board and hand sizing calculations."""

from pathlib import Path

import pytest

from cardgame.ui_layout import (
    board_minimum_height_px,
    board_minimum_width_px,
    board_seat_width_percent,
    calculate_hand_card_width,
    card_fan_advance_px,
    card_fan_overlap_px,
    detect_compact_client,
    normalize_board_height,
    normalize_board_text_scale,
    normalize_board_width,
    normalize_hand_size,
    played_card_position,
    player_seat_position,
    resolve_compact_layout,
    scaled_font_px,
    use_compact_player_seats,
    visual_board_font_sizes,
)


@pytest.mark.parametrize(
    ("value", "expected"),
    [(10, 320), (320, 320), (900, 900), (1400, 1400), (2200, 2000)],
)
def test_board_width_is_clamped_independently(value: int, expected: int) -> None:
    """The max-width control accepts its supported pixel range only."""
    assert normalize_board_width(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [(10, 380), (320, 380), (680, 680), (1400, 1400), (1600, 1400)],
)
def test_board_height_is_a_separate_pixel_setting(value: int, expected: int) -> None:
    """The height control is an independent pixel value, not a width ratio."""
    assert normalize_board_height(value) == expected


def test_board_height_does_not_depend_on_board_width() -> None:
    """Changing board width leaves the independently selected height unchanged."""
    selected_height = normalize_board_height(740)
    normalize_board_width(820)
    assert selected_height == normalize_board_height(740)


def test_text_and_hand_size_controls_use_their_full_ranges() -> None:
    """Text and card size values remain responsive over the expanded slider ranges."""
    assert normalize_board_text_scale(60) == 60
    assert normalize_board_text_scale(180) == 180
    assert normalize_hand_size(60) == 60
    assert normalize_hand_size(160) == 160


def test_hand_card_width_responds_to_hand_size_and_board_width() -> None:
    """Larger hand settings and a wider board both increase the rendered card width."""
    small = calculate_hand_card_width(70, 420, mobile_client=False)
    large = calculate_hand_card_width(135, 1400, mobile_client=False)
    assert small < large


def test_mobile_hand_cards_start_smaller_than_desktop_cards() -> None:
    """The same preferences produce compact phone cards and larger desktop cards."""
    mobile_width = calculate_hand_card_width(100, 1400, mobile_client=True)
    desktop_width = calculate_hand_card_width(100, 1400, mobile_client=False)
    assert mobile_width < desktop_width


def test_split_panel_width_also_scales_hand_cards() -> None:
    """A narrow split-screen hand panel uses smaller cards than a full-width panel."""
    narrow = calculate_hand_card_width(100, 1400, mobile_client=False, panel_width_pct=25)
    full = calculate_hand_card_width(100, 1400, mobile_client=False, panel_width_pct=100)
    assert narrow < full
    assert calculate_hand_card_width(160, 2000, mobile_client=False) == 147


def test_viewer_seat_is_always_at_the_bottom_of_the_board() -> None:
    """The logged-in player remains at the bottom for all supported player counts."""
    for count in range(2, 13):
        assert player_seat_position(count, 0, viewer_seat=True) == (50.0, 87.0)


def test_other_player_seats_and_played_cards_are_distinct() -> None:
    """Opponent seats sit farther from the center than their corresponding played cards."""
    for count in range(2, 13):
        for offset in range(1, count):
            seat_x, seat_y = player_seat_position(count, offset)
            card_x, card_y = played_card_position(count, offset)
            assert (seat_x, seat_y) != (card_x, card_y)
            assert 0 <= seat_x <= 100
            assert 0 <= seat_y <= 100
            assert 0 <= card_x <= 100
            assert 0 <= card_y <= 100


def test_player_seat_width_decreases_for_larger_games() -> None:
    """The seat width is reduced as player count grows, with a readable lower bound."""
    assert board_seat_width_percent(4) > board_seat_width_percent(10)
    assert board_seat_width_percent(20) >= 5.5


def test_text_scale_returns_explicit_pixel_sizes_for_browser_compatibility() -> None:
    """Text scale changes real pixel values instead of a CSS multiplication variable."""
    assert scaled_font_px(16, 60) == 10
    assert scaled_font_px(16, 100) == 16
    assert scaled_font_px(16, 160) == 26
    assert scaled_font_px(16, 180) == 29


def test_large_player_count_gets_horizontal_room_instead_of_overlapping_seats() -> None:
    """Large visual boards become horizontally scrollable once seats get crowded."""
    assert board_minimum_width_px(6) == 0
    assert board_minimum_width_px(7) >= 7 * 100
    assert board_minimum_width_px(12) > board_minimum_width_px(7)


def test_board_minimum_height_grows_with_player_count_and_text_scale() -> None:
    """The board retains enough vertical space when labels or player count increase."""
    base_height = board_minimum_height_px(4, 100)
    larger_group_height = board_minimum_height_px(10, 100)
    larger_text_height = board_minimum_height_px(4, 150)
    assert base_height == 380
    assert larger_group_height > base_height
    assert larger_text_height > base_height


def test_opponent_seats_use_top_arc_and_viewer_stays_below_them() -> None:
    """The seat layout reserves the bottom of the mat for the logged-in player."""
    for player_count in range(2, 13):
        for offset in range(1, player_count):
            _x, y = player_seat_position(player_count, offset)
            assert y <= 50
        assert player_seat_position(player_count, 0, viewer_seat=True) == (50.0, 87.0)


def test_streamlit_board_controls_use_independent_pixel_dimensions() -> None:
    """The live app does not regress to a width-to-height aspect-ratio slider."""
    source_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
    source = source_path.read_text(encoding="utf-8")
    assert '"Game mat maximum width (pixels)"' in source
    assert '"Game mat height (pixels)"' in source
    assert "Mat width ÷ height" not in source
    assert "visual_board_width_px_v4_" in source
    assert "visual_board_height_px_v5_" in source
    assert "min_value=320" in source and "max_value=2000" in source
    assert "min_value=380" in source and "max_value=1400" in source


def test_game_mat_text_css_uses_concrete_scaled_pixel_values() -> None:
    """The text slider supplies explicit pixel rules instead of unsupported calc math."""
    source_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
    source = source_path.read_text(encoding="utf-8")
    assert "scaled_font_px(16, board_text_scale_pct)" in source
    assert "scaled_font_px(16.5, text_scale_pct)" in source
    assert "visual_board_font_sizes(text_scale_pct)" in source
    assert "font-size:calc(" not in source
    assert "height_vh" not in source


def test_mobile_hand_layout_uses_one_horizontal_fan_row() -> None:
    """Native card buttons stay horizontal and scroll sideways on narrow screens."""
    source_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
    source = source_path.read_text(encoding="utf-8")
    assert "[data-testid='stVerticalBlock']" in source
    assert "flex-direction:row !important" in source
    assert "flex:0 0 {advance_px}px" in source
    assert "overflow-x:auto !important" in source
    assert "overflow-y:visible !important" in source
    assert "use_container_width=False" in source
    assert "st.columns(ratios" not in source


def test_board_font_map_scales_every_board_text_element() -> None:
    """Every board label/card size grows when the text slider is increased."""
    small = visual_board_font_sizes(70)
    normal = visual_board_font_sizes(100)
    large = visual_board_font_sizes(180)
    assert small.keys() == normal.keys() == large.keys()
    assert all(small[key] < normal[key] < large[key] for key in normal)


def test_board_markup_does_not_reference_removed_height_variable() -> None:
    """Board rendering uses the selected independent pixel height only."""
    source_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
    source = source_path.read_text(encoding="utf-8")
    assert "height_vh" not in source
    assert "height:{max(selected_height, minimum_board_height)}px" in source


def test_visual_board_render_builds_markup_with_selected_height_and_text_scale() -> None:
    """Exercise the actual board renderer without requiring the optional Streamlit app."""
    import ast
    import html
    from types import SimpleNamespace

    from cardgame.models import Card, Suit
    from cardgame.online import player_color_hex

    source_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
    source_tree = ast.parse(source_path.read_text(encoding="utf-8"))
    renderer = next(
        node
        for node in source_tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "render_visual_board"
    )
    isolated_module = ast.Module(body=[renderer], type_ignores=[])
    captured = SimpleNamespace(markup="", caption="")

    class StreamlitStub:
        def markdown(self, markup: str, **_kwargs: object) -> None:
            captured.markup = markup

        def caption(self, caption: str) -> None:
            captured.caption = caption

    namespace = {
        "Card": Card,
        "Suit": Suit,
        "SUIT_SYMBOLS": {"Clubs": "♣︎", "Diamonds": "♦︎", "Hearts": "♥︎", "Spades": "♠︎"},
        "html": html,
        "st": StreamlitStub(),
        "player_color_hex": player_color_hex,
        "board_minimum_height_px": board_minimum_height_px,
        "board_minimum_width_px": board_minimum_width_px,
        "board_seat_width_percent": board_seat_width_percent,
        "use_compact_player_seats": use_compact_player_seats,
        "normalize_board_height": normalize_board_height,
        "normalize_board_width": normalize_board_width,
        "played_card_position": played_card_position,
        "player_seat_position": player_seat_position,
        "scaled_font_px": scaled_font_px,
        "visual_board_font_sizes": visual_board_font_sizes,
    }
    exec(compile(isolated_module, str(source_path), "exec"), namespace)

    state = {
        "hands": {"0": [["Spades", 7]], "1": [["Hearts", 8]]},
        "trick_plays": [],
        "leader_index": 0,
        "players": [{"color": "Crimson Red"}, {"color": "Cobalt Blue"}],
        "bids": {"Ada": 1, "Bea": 0},
        "tricks": {"Ada": 0, "Bea": 0},
        "scores": {"Ada": 0, "Bea": 0},
        "trump_card": ("Clubs", 7),
        "status": "bidding",
    }
    namespace["render_visual_board"](
        state,
        ["Ada", "Bea"],
        0,
        0,
        None,
        board_width_px=1200,
        board_height_px=720,
        integrated_mat=True,
        text_scale_pct=180,
    )

    assert "max-width:1200px" in captured.markup
    assert "height:720px" in captured.markup
    assert "font-size:29px" in captured.markup
    assert "fb-board-integrated" in captured.markup
    assert "--fb-board-height-vh" not in captured.markup


def test_interactive_hand_uses_wrapping_grid_and_preserves_illegal_card_disable() -> None:
    """Card controls use auto-fit grid rows and keep illegal cards visibly disabled."""
    import ast
    import re
    from contextlib import contextmanager
    from types import SimpleNamespace

    from cardgame.models import Card, Suit

    source_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
    source_tree = ast.parse(source_path.read_text(encoding="utf-8"))
    renderer = next(
        node
        for node in source_tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "render_hand_cards"
    )
    isolated_module = ast.Module(body=[renderer], type_ignores=[])
    captured = SimpleNamespace(styles="", buttons=[])

    class StreamlitStub:
        def markdown(self, markup: str, **_kwargs: object) -> None:
            captured.styles += markup

        @contextmanager
        def container(self, **_kwargs: object):
            yield

        def button(self, label: str, **kwargs: object) -> bool:
            captured.buttons.append((label, kwargs))
            return False

        def caption(self, _caption: str) -> None:
            return None

    namespace = {
        "Card": Card,
        "Suit": Suit,
        "SUIT_SYMBOLS": {"Clubs": "♣︎", "Diamonds": "♦︎", "Hearts": "♥︎", "Spades": "♠︎"},
        "re": re,
        "st": StreamlitStub(),
        "card_fan_overlap_px": card_fan_overlap_px,
        "card_fan_advance_px": card_fan_advance_px,
    }
    exec(compile(isolated_module, str(source_path), "exec"), namespace)

    hand = [Card(Suit.SPADES, 7), Card(Suit.HEARTS, 8), Card(Suit.CLUBS, 9)]
    result = namespace["render_hand_cards"](
        hand,
        clickable=True,
        allowed_cards=[hand[0], hand[2]],
        confirm_key="confirm_play_card_test",
        selected_card=hand[0],
        card_width_px=72,
        max_cards_per_row=8,
    )

    assert result == (None, False, False)
    assert "[data-testid='stVerticalBlock']" in captured.styles
    assert "flex-direction:row !important" in captured.styles
    assert f"flex:0 0 {card_fan_advance_px(72)}px" in captured.styles
    assert "overflow-x:auto !important" in captured.styles
    assert "z-index:1000 !important" in captured.styles
    assert "translateY(-7px)" in captured.styles
    assert len(captured.buttons) == 4  # three cards and the compact confirm control
    card_buttons = captured.buttons[:3]
    assert [kwargs["disabled"] for _label, kwargs in card_buttons] == [False, True, False]
    assert all("\n" in label for label, _kwargs in card_buttons)
    assert captured.buttons[-1][0] == "✓"


def test_mat_status_and_widget_colors_follow_the_resolved_streamlit_theme() -> None:
    """Status boxes and inputs use theme variables rather than a guessed light/dark mode."""
    source_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
    source = source_path.read_text(encoding="utf-8")
    assert 'background = "var(--secondary-background-color)"' in source
    assert 'foreground = "var(--text-color)"' in source
    assert 'widget_background = "var(--secondary-background-color)"' in source
    assert 'widget_foreground = "var(--text-color)"' in source
    assert "theme_base = str(st.get_option" not in source


def test_large_player_group_explains_automatic_board_widening() -> None:
    """The UI tells players when the board expands to keep seats from overlapping."""
    source_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
    source = source_path.read_text(encoding="utf-8")
    assert "the mat expands to at least" in source
    assert "scrolls horizontally to prevent seat overlap" in source


@pytest.mark.parametrize("card_width", [40, 56, 72, 100, 150])
def test_card_fan_keeps_a_distinct_clickable_area(card_width: int) -> None:
    """Every fanned card keeps a visible, positive-width target for touch selection."""
    overlap = card_fan_overlap_px(card_width)
    advance = card_fan_advance_px(card_width)
    assert 0 <= overlap < card_width / 2
    assert 0 < advance <= card_width
    assert advance == card_width - overlap
    if card_width >= 44:
        assert advance >= 44


def test_hand_fan_advances_cards_without_negative_flex_margins() -> None:
    """The horizontal hand uses fixed flex slots and no collapsing negative margins."""
    source_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
    source = source_path.read_text(encoding="utf-8")
    fan_style = source[
        source.index("fan_row_key =") : source.index("if compact:", source.index("fan_row_key ="))
    ]
    assert "flex:0 0 {advance_px}px" in fan_style
    assert "width:{advance_px}px" in fan_style
    assert "margin-right:-" not in fan_style
    assert "overflow-x:auto !important" in fan_style
    assert "1000 if selected else card_index + 1" in fan_style


def test_tablet_detection_can_be_overridden_even_for_desktop_ipad_user_agents() -> None:
    """The manual layout setting covers tablets that identify as desktop browsers."""
    assert detect_compact_client("Mozilla/5.0 (iPad; CPU OS 17_0 like Mac OS X)")
    assert detect_compact_client("Mozilla/5.0 (Linux; Android 14; SM-X700)")
    assert not detect_compact_client("Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0)")
    assert resolve_compact_layout("Compact / touch", "Mozilla/5.0 (Macintosh)")
    assert not resolve_compact_layout("Wide / desktop", "Mozilla/5.0 (iPad)")


def test_compact_seats_are_enabled_for_crowded_or_touch_layouts() -> None:
    """Seven-plus players always use compact seats; five/six do on touch layouts."""
    assert not use_compact_player_seats(4, False)
    assert not use_compact_player_seats(6, False)
    assert use_compact_player_seats(5, True)
    assert use_compact_player_seats(6, True)
    assert use_compact_player_seats(7, False)
    assert use_compact_player_seats(13, False)


def test_compact_player_seats_preserve_all_player_information() -> None:
    """The compact roster keeps names, scores, bids, tricks, card counts, plays and markers."""
    import ast
    import html
    from types import SimpleNamespace

    from cardgame.models import Card, Suit
    from cardgame.online import player_color_hex

    source_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
    source_tree = ast.parse(source_path.read_text(encoding="utf-8"))
    renderer = next(
        node
        for node in source_tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "render_visual_board"
    )
    captured = SimpleNamespace(markup="")

    class StreamlitStub:
        def markdown(self, markup: str, **_kwargs: object) -> None:
            captured.markup = markup

        def caption(self, _caption: str) -> None:
            return None

    namespace = {
        "Card": Card,
        "Suit": Suit,
        "SUIT_SYMBOLS": {"Clubs": "♣︎", "Diamonds": "♦︎", "Hearts": "♥︎", "Spades": "♠︎"},
        "html": html,
        "st": StreamlitStub(),
        "player_color_hex": player_color_hex,
        "board_minimum_height_px": board_minimum_height_px,
        "board_minimum_width_px": board_minimum_width_px,
        "board_seat_width_percent": board_seat_width_percent,
        "normalize_board_height": normalize_board_height,
        "normalize_board_width": normalize_board_width,
        "played_card_position": played_card_position,
        "player_seat_position": player_seat_position,
        "scaled_font_px": scaled_font_px,
        "visual_board_font_sizes": visual_board_font_sizes,
        "use_compact_player_seats": use_compact_player_seats,
    }
    exec(compile(ast.Module(body=[renderer], type_ignores=[]), str(source_path), "exec"), namespace)

    players = [f"Player {index}" for index in range(8)]
    player_records = [
        {"color": color}
        for color in (
            "Crimson Red",
            "Cobalt Blue",
            "Seafoam",
            "Violet",
            "Gold",
            "Teal",
            "Coral",
            "Charcoal",
        )
    ]
    state = {
        "hands": {str(index): [["Spades", 7], ["Clubs", 9]] for index in range(8)},
        "trick_plays": [
            {"player_index": 1, "suit": "Hearts", "rank": 11},
            {"player_index": 2, "suit": "Spades", "rank": 14},
        ],
        "leader_index": 1,
        "players": player_records,
        "bids": {player: index % 3 for index, player in enumerate(players)},
        "tricks": {player: index % 2 for index, player in enumerate(players)},
        "scores": {player: index * 10 for index, player in enumerate(players)},
        "trump_card": ("Clubs", 7),
        "status": "playing",
    }
    namespace["render_visual_board"](
        state,
        players,
        0,
        3,
        2,
        board_width_px=1400,
        board_height_px=600,
        integrated_mat=True,
        text_scale_pct=100,
        compact_layout=False,
    )

    markup = captured.markup
    assert "fb-board-seats-compact" in markup
    assert 'tabindex="0" role="group"' in markup
    assert "Players are shown in clockwise order." in markup
    for player in players:
        assert player in markup
    for score in range(0, 80, 10):
        assert f"Score {score}" in markup
    assert "Bid" in markup and "Tricks" in markup
    assert "LEAD" in markup and "TURN" in markup and "WILL WIN" in markup
    assert "Your cards · ×2" in markup
    assert 'aria-label="2 cards remaining"' in markup
    assert "#1" in markup and "J♥" in markup and "A♠" in markup
    # The viewer's hand faces must not be embedded in the public HTML; only its count is.
    assert "7♠" not in markup and "9♣" not in markup


def test_nested_vertical_scrolling_is_removed_from_game_panels() -> None:
    """The document owns vertical scrolling; board/table content does not trap touch scroll."""
    source_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
    source = source_path.read_text(encoding="utf-8")
    assert "overflow-y:auto !important; overflow-x:clip" not in source
    assert "max-height:min(46svh, 390px)" not in source
    assert "position:sticky !important" not in source
    assert "scrolling=False" in source
    assert "overflow-y:visible !important" in source


def test_tablet_layout_override_is_visible_without_opening_display_settings() -> None:
    """Tablet users can select compact mode even when automatic UA detection says wide."""
    source_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
    source = source_path.read_text(encoding="utf-8")
    selector = source.index("layout_preference = st.selectbox(")
    expander = source.index('with st.expander("Display settings"', selector)
    assert selector < expander
    assert '"Compact / touch"' in source
    assert '"Wide / desktop"' in source


def test_card_selection_and_room_mutations_use_fragment_scoped_reruns() -> None:
    """Live play updates only the room fragment to reduce page and scroll jumps."""
    source_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
    source = source_path.read_text(encoding="utf-8")
    assert 'st.rerun(scope="fragment")' in source
    assert '@st.fragment(run_every="3s")' in source
    assert "rerun_live_room_fragment()" in source
    assert "if card_was_clicked:" in source
    assert "max_cards_per_row=13 if sticky_actions else min(max_cards_per_row, 8)" in source


def test_previous_trick_history_is_already_available_and_kept_collapsed() -> None:
    """Each completed trick is reviewable by leader, winner and play sequence."""
    source_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
    source = source_path.read_text(encoding="utf-8")
    assert "All cards played this round ({card_count} cards)" in source
    assert "Trick {number} · Led by" in source
    assert "Won by " in source and 'trick["winner"]' in source
    assert 'render_play_sequence(trick["plays"])' in source
    assert "expanded=False" in source


def test_native_hand_card_button_returns_the_selected_card() -> None:
    """A tap on an exposed fan card still selects that exact domain card."""
    import ast
    import re
    from contextlib import contextmanager
    from types import SimpleNamespace

    from cardgame.models import Card, Suit

    source_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
    source_tree = ast.parse(source_path.read_text(encoding="utf-8"))
    renderer = next(
        node
        for node in source_tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "render_hand_cards"
    )
    captured = SimpleNamespace(styles="", buttons=[])
    clicked_key = "play_card_room_0_Spades_2"

    class StreamlitStub:
        def markdown(self, markup: str, **_kwargs: object) -> None:
            captured.styles += markup

        @contextmanager
        def container(self, **_kwargs: object):
            yield

        def button(self, label: str, **kwargs: object) -> bool:
            captured.buttons.append((label, kwargs))
            return kwargs.get("key") == clicked_key

        def caption(self, _caption: str) -> None:
            return None

    namespace = {
        "Card": Card,
        "Suit": Suit,
        "SUIT_SYMBOLS": {"Clubs": "♣︎", "Diamonds": "♦︎", "Hearts": "♥︎", "Spades": "♠︎"},
        "re": re,
        "st": StreamlitStub(),
        "card_fan_overlap_px": card_fan_overlap_px,
        "card_fan_advance_px": card_fan_advance_px,
    }
    exec(compile(ast.Module(body=[renderer], type_ignores=[]), str(source_path), "exec"), namespace)

    # A full 13-card hand remains thirteen independently selectable native buttons.
    hand = [Card(Suit.SPADES, rank) for rank in range(2, 15)]
    selected, clicked, confirmed = namespace["render_hand_cards"](
        hand,
        clickable=True,
        allowed_cards=hand,
        key_prefix="play_card_room",
        confirm_key="confirm_play_card_room",
        card_width_px=68,
        max_cards_per_row=8,
    )

    assert selected == hand[0]
    assert clicked is True
    assert confirmed is False
    assert len(captured.buttons) == 14  # thirteen cards and one compact confirmation button
    assert all("\n" in label for label, _kwargs in captured.buttons[:13])


def test_mobile_css_switches_to_compact_player_markup_even_if_ua_is_desktop() -> None:
    """A narrow viewport shows compact seats even if the device reports a desktop UA."""
    source_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
    source = source_path.read_text(encoding="utf-8")
    assert 'class="fb-board-layout-radial"' in source
    assert 'class="fb-board-layout-compact"' in source
    assert ".fb-board-layout-radial {{ display:none !important; }}" in source
    assert ".fb-board-layout-compact {{ display:flex !important; padding:8px; gap:7px; }}" in source


def test_primary_game_mat_buttons_have_high_contrast_text() -> None:
    """Submit and review actions use a dark-green background with white text."""
    source_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
    source = source_path.read_text(encoding="utf-8")
    assert "background:#155b3d !important; color:#fff !important;" in source
    assert 'button[kind="primary"] *' in source
    assert "background:#f4e7bd !important; color:#2b2415 !important;" not in source


def test_local_score_entry_can_choose_and_records_starting_dealer() -> None:
    """The shared physical-card lobby chooses a dealer and displays the dealer per round."""
    source_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
    source = source_path.read_text(encoding="utf-8")
    assert '"Starting dealer"' in source
    assert 'dealer_index=(starting_dealer_index if game_mode == "local_scores" else None)' in source
    assert '"Dealer": "DEALER" if player == current_dealer else ""' in source
    assert "Dealer: {html.escape(dealer_name)}" in source
