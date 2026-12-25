"""Multi-browser online play with durable SQLite state and live room refresh."""

from __future__ import annotations

import html
import math
import os
import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from cardgame.engine import Game  # noqa: E402
from cardgame.models import Card, Player, Suit, legal_cards, trick_winner  # noqa: E402
from cardgame.names import clean_player_name  # noqa: E402
from cardgame.online import (
    PLAYER_COLOR_DEFAULT_ORDER,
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


SUIT_SYMBOLS = {
    "Clubs": "♣︎",
    "Diamonds": "♦︎",
    "Hearts": "♥︎",
    "Spades": "♠︎",
}


def card_label(card: Card) -> str:
    """Format face-card ranks as letters for compact hand and trick display."""
    rank = {11: "J", 12: "Q", 13: "K", 14: "A"}.get(card.rank, str(card.rank))
    return f"{rank}{SUIT_SYMBOLS.get(card.suit.value, card.suit.value)}"


def render_hand_cards(
    cards: list[Card],
    compact: bool = False,
    clickable: bool = False,
    allowed_cards: list[Card] | None = None,
    key_prefix: str = "hand",
    selected_card: Card | None = None,
    confirm_key: str | None = None,
    card_width_px: int = 68,
    max_cards_per_row: int = 8,
) -> Card | tuple[Card | None, bool, bool] | None:
    """Render card faces, keeping interactive cards at a playing-card aspect ratio."""
    if not cards:
        st.caption("No cards remaining.")
        if clickable and confirm_key:
            return None, False, False
        return None
    allowed = set(allowed_cards or [])
    card_width_px = max(40, min(120, int(card_width_px)))
    card_height_px = round(card_width_px * 1.46)

    if clickable:
        st.markdown(
            f"""
            <style>
            div[class*="st-key-play_card"] button {{
                box-sizing:border-box !important;
                width:{card_width_px}px !important;
                min-width:{card_width_px}px !important;
                max-width:{card_width_px}px !important;
                height:{card_height_px}px !important;
                min-height:{card_height_px}px !important;
                max-height:{card_height_px}px !important;
                aspect-ratio: .685 / 1;
                border:1px solid #9b9b9b !important;
                border-radius:8px !important;
                background:#fff !important;
                color:#171717 !important;
                -webkit-text-fill-color:#171717 !important;
                font-family:Arial,sans-serif !important;
                font-size:{max(14, round(card_width_px * 0.25))}px !important;
                font-weight:800 !important;
                line-height:1.05 !important;
                white-space:pre-line !important;
                text-align:center !important;
                padding:4px 3px !important;
                box-shadow:0 2px 5px #0003 !important;
                display:flex !important;
                align-items:center !important;
                justify-content:center !important;
                overflow:hidden !important;
            }}
            div[class*="st-key-play_card"][class*="_Hearts_"] button,
            div[class*="st-key-play_card"][class*="_Diamonds_"] button {{
                color:#c62828 !important;
                -webkit-text-fill-color:#c62828 !important;
            }}
            div[class*="st-key-play_card"] button:disabled {{
                opacity:.34 !important;
                filter:grayscale(.65) !important;
                background:#d8d8d8 !important;
                color:#777 !important;
                -webkit-text-fill-color:#777 !important;
                border-color:#999 !important;
                box-shadow:none !important;
            }}
            div[class*="st-key-confirm_play_card"] button {{
                width:34px !important; min-width:34px !important; max-width:34px !important;
                height:42px !important; min-height:42px !important; max-height:42px !important;
                padding:0 !important; font-size:1.25rem !important; font-weight:900 !important;
                background:#176b42 !important; color:#fff !important;
                -webkit-text-fill-color:#fff !important; border:1px solid #b9e3c9 !important;
            }}
            @media (max-width:640px) {{
                div[class*="st-key-play_card"] button {{
                    width:{min(card_width_px, 84)}px !important;
                    min-width:{min(card_width_px, 84)}px !important;
                    max-width:{min(card_width_px, 84)}px !important;
                    height:{round(min(card_width_px, 84) * 1.46)}px !important;
                    min-height:{round(min(card_width_px, 84) * 1.46)}px !important;
                    max-height:{round(min(card_width_px, 84) * 1.46)}px !important;
                    font-size:{max(13, round(min(card_width_px, 84) * 0.25))}px !important;
                }}
            }}
            </style>
            """,
            unsafe_allow_html=True,
        )
        cards_per_row = max(3, min(int(max_cards_per_row), len(cards)))
        newly_selected = None
        card_was_clicked = False
        confirm_clicked = False

        for row_start in range(0, len(cards), cards_per_row):
            row_cards = cards[row_start : row_start + cards_per_row]
            has_confirm = bool(confirm_key) and row_start + cards_per_row >= len(cards)
            ratios = [1.0] * len(row_cards) + ([0.48] if has_confirm else [])
            columns = st.columns(ratios, gap="small")
            for index, card in enumerate(row_cards):
                rank = {11: "J", 12: "Q", 13: "K", 14: "A"}.get(card.rank, str(card.rank))
                suit = SUIT_SYMBOLS[card.suit.value]
                # Interactive cards always retain a two-line card-face layout, even
                # when the surrounding hand is otherwise using compact notation.
                label = f"{rank}\n{suit}"
                if card == selected_card:
                    label = f"✓\n{rank}\n{suit}"
                with columns[index]:
                    if st.button(
                        label,
                        key=f"{key_prefix}_{row_start + index}_{card.suit.value}_{card.rank}",
                        disabled=card not in allowed,
                        use_container_width=False,
                    ):
                        card_was_clicked = True
                        newly_selected = None if card == selected_card else card
            if has_confirm:
                effective_selection = newly_selected if card_was_clicked else selected_card
                with columns[-1]:
                    st.markdown("<div style='height:5px'></div>", unsafe_allow_html=True)
                    confirm_clicked = st.button(
                        "✓",
                        key=confirm_key,
                        type="primary",
                        disabled=effective_selection is None,
                        use_container_width=False,
                        help="Play the selected card",
                    )
        return newly_selected, card_was_clicked, confirm_clicked

    if compact:
        compact_cards = []
        for card in cards:
            red = card.suit in (Suit.HEARTS, Suit.DIAMONDS)
            color_class = "fb-compact-red" if red else "fb-compact-black"
            compact_cards.append(
                f'<span class="fb-compact-card {color_class}">{html.escape(card_label(card))}</span>'
            )
        st.markdown(
            """
            <style>
            .fb-compact-card { display:inline-block; margin:0 5px 5px 0; font-size:1.15rem;
                font-weight:750; white-space:nowrap; }
            .fb-compact-black { color:var(--text-color, #202020); }
            .fb-compact-red { color:#e45d6b; }
            </style>
            <div>"""
            + "".join(compact_cards)
            + "</div>",
            unsafe_allow_html=True,
        )
        return None

    tiles = []
    card_height_px = round(card_width_px * 1.46)
    for card in cards:
        red = card.suit in (Suit.HEARTS, Suit.DIAMONDS)
        color = "#c62828" if red else "#171717"
        rank = {11: "J", 12: "Q", 13: "K", 14: "A"}.get(card.rank, str(card.rank))
        suit = SUIT_SYMBOLS[card.suit.value]
        tiles.append(
            f'<div style="width:{card_width_px}px;height:{card_height_px}px;flex:0 0 {card_width_px}px;border:1px solid #aaa;'
            f"border-radius:7px;background:#fff;color:{color};padding:5px 6px;"
            f"box-sizing:border-box;box-shadow:0 1px 3px #0003;display:flex;"
            f'flex-direction:column;justify-content:space-between;font-family:Arial,sans-serif">'
            f'<div style="font-size:{round(card_width_px * 0.31)}px;font-weight:700;line-height:1">{rank}</div>'
            f'<div style="font-size:{round(card_width_px * 0.55)}px;text-align:center;line-height:1">{suit}</div>'
            f'<div style="font-size:{round(card_width_px * 0.25)}px;text-align:right;line-height:1">{suit}</div></div>'
        )
    st.markdown(
        '<div style="display:flex;flex-wrap:wrap;gap:7px;align-items:flex-start">'
        + "".join(tiles)
        + "</div>",
        unsafe_allow_html=True,
    )
    return None


def render_play_sequence(plays: list[dict], heading: str | None = None) -> None:
    """Display played cards in actual play order using high-contrast card faces."""
    if heading:
        st.markdown(f"**{html.escape(heading)}**")
    if not plays:
        st.caption("No cards have been played yet.")
        return
    cards = []
    for order, play in enumerate(plays, 1):
        card = Card(Suit(play["suit"]), int(play["rank"]))
        red = card.suit in (Suit.HEARTS, Suit.DIAMONDS)
        ink = "#c62828" if red else "#171717"
        name = html.escape(str(play["player"]))
        rank = {11: "J", 12: "Q", 13: "K", 14: "A"}.get(card.rank, str(card.rank))
        cards.append(
            f'<div class="fb-sequence-item">'
            f'<div class="fb-sequence-player">{order}. {name}</div>'
            f'<div class="fb-sequence-card" style="color:{ink}">'
            f'<span class="fb-sequence-rank">{rank}</span>'
            f'<span class="fb-sequence-suit">{SUIT_SYMBOLS[card.suit.value]}</span>'
            "</div></div>"
        )
    st.markdown(
        """
        <style>
        .fb-sequence { display:flex; flex-wrap:wrap; gap:10px; align-items:flex-start; }
        .fb-sequence-item { min-width:70px; text-align:center; }
        .fb-sequence-player { font-size:.78rem; font-weight:650; margin-bottom:4px;
            color:var(--text-color, #222); overflow-wrap:anywhere; }
        .fb-sequence-card { width:58px; height:78px; margin:auto; border-radius:8px;
            border:1px solid #999; background:#fff; box-shadow:0 2px 5px #0003;
            display:flex; flex-direction:column; justify-content:space-between;
            padding:5px 7px; box-sizing:border-box; font-family:Arial,sans-serif; }
        .fb-sequence-rank { text-align:left; font-size:18px; font-weight:800; }
        .fb-sequence-suit { text-align:center; font-size:34px; line-height:1; }
        </style>
        <div class="fb-sequence">"""
        + "".join(cards)
        + "</div>",
        unsafe_allow_html=True,
    )


def render_visual_board(
    state: dict,
    players: list[str],
    viewer_index: int,
    active_index: int | None,
    current_winner: int | None,
    board_scale_pct: int = 100,
    aspect_ratio: float = 1.25,
    viewer_hand_label: str = "YOUR HAND",
    integrated_mat: bool = False,
    text_scale_pct: int = 100,
) -> None:
    """Render a customizable felt mat with public information and the viewer's hand."""
    player_count = len(players)
    if not player_count:
        return
    hands = state.get("hands", {})
    plays = state.get("trick_plays", [])
    play_by_player = {int(play["player_index"]): play for play in plays}
    play_order = {int(play["player_index"]): order for order, play in enumerate(plays, 1)}
    leader_index = int(state.get("leader_index", 0))
    board_font_factor = max(0.78, min(1.0, float(board_scale_pct) / 100))
    text_factor = max(0.70, min(1.35, float(text_scale_pct) / 100))
    base_seat_font = 0.72 if player_count > 8 else 0.86
    seat_font = f"{base_seat_font * board_font_factor * text_factor:.2f}rem"
    center_font = f"{0.76 * board_font_factor * text_factor:.2f}rem"
    seat_markup = []
    played_markup = []

    for offset in range(player_count):
        index = (viewer_index + offset) % player_count
        angle = math.pi / 2 + (offset * 2 * math.pi / player_count)
        radians = angle
        seat_x = 50 + 36 * math.cos(radians)
        seat_y = 50 + 36 * math.sin(radians)
        card_x = 50 + 26 * math.cos(radians)
        card_y = 50 + 26 * math.sin(radians)
        if index == viewer_index:
            seat_y = 78
            card_y = 61
        player = players[index]
        player_record = state["players"][index]
        color = player_color_hex(player_record.get("color"))
        bid = state.get("bids", {}).get(player, "—")
        tricks = state.get("tricks", {}).get(player, 0)
        score = state.get("scores", {}).get(player, 0)
        card_count = len(hands.get(str(index), []))
        if index == viewer_index:
            # The live Streamlit card buttons and phase controls are rendered in the
            # shared felt container immediately after the seat layout.
            card_area_markup = (
                f'<div class="fb-board-own-label">{html.escape(viewer_hand_label)}</div>'
            )
        else:
            backs = "".join('<span class="fb-board-card-back"></span>' for _ in range(card_count))
            card_area_markup = (
                f'<div class="fb-board-backs" aria-label="{card_count} cards remaining">'
                f'{backs}<span class="fb-board-card-count">×{card_count}</span></div>'
            )
        markers = []
        if index == leader_index:
            markers.append("LEAD")
        if index == active_index:
            markers.append("TURN")
        if index == current_winner:
            markers.append("WILL WIN")
        marker_html = "".join(
            f'<span class="fb-board-marker">{marker}</span>' for marker in markers
        )
        play = play_by_player.get(index)
        own_play_markup = ""
        if play and index == viewer_index:
            played_card = Card(Suit(play["suit"]), int(play["rank"]))
            played_ink = (
                "#c62828" if played_card.suit in (Suit.HEARTS, Suit.DIAMONDS) else "#171717"
            )
            played_rank = {11: "J", 12: "Q", 13: "K", 14: "A"}.get(
                played_card.rank, str(played_card.rank)
            )
            own_play_markup = (
                '<div class="fb-board-own-played">Played this trick: '
                f'<span style="color:{played_ink}">{played_rank}'
                f"{SUIT_SYMBOLS[played_card.suit.value]}</span>"
                f"<small>play {play_order[index]}</small></div>"
            )

        seat_class = (
            "fb-board-seat fb-board-viewer-seat" if index == viewer_index else "fb-board-seat"
        )
        seat_markup.append(
            f'<div class="{seat_class}" style="left:{seat_x:.2f}%;top:{seat_y:.2f}%;border-color:{color}">'
            f'<div class="fb-board-player">{html.escape(player)}'
            f'<span class="fb-board-score">Score {html.escape(str(score))}</span></div>'
            f'<div class="fb-board-stats">Bid <b>{html.escape(str(bid))}</b> · Tricks '
            f"<b>{html.escape(str(tricks))}</b></div>"
            f"{own_play_markup}{card_area_markup}"
            f'<div class="fb-board-markers">{marker_html}</div></div>'
        )
        if play and index != viewer_index:
            card = Card(Suit(play["suit"]), int(play["rank"]))
            ink = "#c62828" if card.suit in (Suit.HEARTS, Suit.DIAMONDS) else "#171717"
            rank = {11: "J", 12: "Q", 13: "K", 14: "A"}.get(card.rank, str(card.rank))
            played_markup.append(
                f'<div class="fb-board-played" style="left:{card_x:.2f}%;top:{card_y:.2f}%;color:{ink}">'
                f'<span class="fb-board-order">{play_order[index]}</span>'
                f'<span class="fb-board-played-rank">{rank}</span>'
                f'<span class="fb-board-played-suit">{SUIT_SYMBOLS[card.suit.value]}</span></div>'
            )

    trump_suit, trump_rank = state["trump_card"]
    trump = Card(Suit(trump_suit), int(trump_rank))
    trump_red = trump.suit in (Suit.HEARTS, Suit.DIAMONDS)
    trump_ink = "#c62828" if trump_red else "#171717"
    trump_label = {11: "J", 12: "Q", 13: "K", 14: "A"}.get(trump.rank, str(trump.rank))
    if state["status"] == "bidding":
        center_turn = (
            f"Bid: {html.escape(players[active_index])}" if active_index is not None else "Bidding"
        )
    elif state["status"] == "playing":
        center_turn = (
            f"Turn: {html.escape(players[active_index])}" if active_index is not None else "Playing"
        )
    else:
        center_turn = html.escape(state["status"].replace("_", " ").title())
    winner_note = (
        f'<div class="fb-board-winner">Currently winning: {html.escape(players[current_winner])}</div>'
        if current_winner is not None
        else ""
    )
    board_shell_scale = 100 if integrated_mat else max(50, min(100, int(board_scale_pct)))
    board_aspect = max(0.9, min(2.0, float(aspect_ratio)))
    min_board_width = (
        max(0, min(1600, round(player_count * 88 * text_factor))) if player_count > 8 else 0
    )
    st.markdown(
        """
        <style>
        .fb-board-scroll { display:block; width:100%; max-width:100%; min-width:0;
            overflow-x:auto; overflow-y:hidden; overscroll-behavior-x:contain; padding:2px 0 8px; }
        .fb-board-size-shell { display:block; width:BOARD_SCALE%; min-width:BOARD_MIN_WIDTHpx;
            max-width:1400px; margin:8px auto 12px; box-sizing:border-box; }
        .fb-board { position:relative; display:block; width:100%; max-width:none;
            height:auto; min-height:150px; aspect-ratio:BOARD_ASPECT / 1; box-sizing:border-box;
            overflow:hidden; border-radius:28px; border:6px solid #8b6c46;
            background:radial-gradient(circle at 50% 46%, #2c7653 0%, #1b5a3e 56%, #103c2b 100%);
            box-shadow:inset 0 0 0 3px #ffffff30, 0 5px 15px #0004; color:#fff; }
        .fb-board-integrated { border:0 !important; border-radius:0 !important;
            background:transparent !important; box-shadow:none !important; }
        .fb-board-integrated-shell { margin-top:0 !important; margin-bottom:4px !important; }
        .fb-board:before { content:""; position:absolute; left:15%; top:15%; width:70%; height:70%;
            border:1px solid #ffffff35; border-radius:50%; pointer-events:none; }
        .fb-board-seat { position:absolute; z-index:3; transform:translate(-50%,-50%);
            width:clamp(94px, 25%, 150px); box-sizing:border-box; text-align:center;
            background:#092c21e8; border:2px solid; border-radius:11px; padding:5px 6px;
            box-shadow:0 2px 7px #0007; font-size:var(--fb-seat-font); line-height:1.2; }
        .fb-board-player { display:flex; flex-wrap:wrap; justify-content:center; gap:2px 6px;
            font-weight:800; overflow-wrap:anywhere; color:#fff; }
        .fb-board-score { font-weight:650; font-size:.92em; color:#dcefe5; }
        .fb-board-stats { margin-top:3px; color:#f2f6f3; white-space:nowrap; }
        .fb-board-backs { display:flex; justify-content:center; align-items:center; margin:5px auto 2px;
            min-height:24px; }
        .fb-board-card-back { display:inline-block; width:15px; height:22px; flex:0 0 15px;
            margin-left:-7px; border:1px solid #e8eef6; border-radius:3px;
            background:repeating-linear-gradient(45deg,#164d7d 0 3px,#f1f4fa 3px 4px); }
        .fb-board-card-back:first-child { margin-left:0; }
        .fb-board-viewer-seat { width:min(94%, 620px); padding:5px 7px; }
        .fb-board-own-label { color:#fff2bd; font-size:.52rem; font-weight:850;
            letter-spacing:.04em; margin-top:3px; }
        .fb-board-own-played { display:flex; justify-content:center; align-items:center;
            gap:5px; margin:4px auto; color:#fff2bd; font-size:.62rem; font-weight:750; }
        .fb-board-own-played span { background:#fff; border:1px solid #bbb; border-radius:4px;
            padding:2px 5px; font-weight:900; }
        .fb-board-own-played small { color:#fff; font-size:.56rem; }
        .fb-board-card-count { margin-left:5px; font-size:.72rem; font-weight:750; color:#fff; }
        .fb-board-markers { display:flex; flex-wrap:wrap; justify-content:center; gap:3px; margin-top:3px; }
        .fb-board-marker { background:#f4e7bd; color:#382b13; border-radius:4px;
            padding:2px 4px; font-size:.59rem; font-weight:900; }
        .fb-board-played { position:absolute; z-index:4; transform:translate(-50%,-50%);
            display:flex; flex-direction:column; justify-content:space-between; box-sizing:border-box;
            width:48px; height:66px; padding:4px 5px; border-radius:7px; border:1px solid #aaa;
            background:#fff; box-shadow:0 2px 7px #0008; font-family:Arial,sans-serif; }
        .fb-board-order { position:absolute; right:-7px; top:-8px; border-radius:50%; width:17px; height:17px;
            line-height:17px; text-align:center; background:#f4d35e; color:#222; font-size:11px; font-weight:900; }
        .fb-board-played-rank { font-size:15px; font-weight:900; }
        .fb-board-played-suit { font-size:29px; text-align:center; line-height:1; }
        .fb-board-center { position:absolute; z-index:2; left:50%; top:50%; transform:translate(-50%,-50%);
            width:116px; min-height:126px; box-sizing:border-box; padding:7px 6px;
            display:flex; flex-direction:column; align-items:center; justify-content:center; gap:3px;
            border-radius:13px; border:1px solid #ffffff70; background:#092c21eb;
            color:#fff; text-align:center; font-size:var(--fb-center-font); box-shadow:0 2px 7px #0006; }
        .fb-board-trump-card { width:48px; height:68px; background:#fff; color:TRUMP_INK;
            border:1px solid #aaa; border-radius:6px; padding:4px; box-sizing:border-box;
            display:flex; flex-direction:column; justify-content:space-between; font-family:Arial,sans-serif; }
        .fb-board-trump-rank { font-size:15px; font-weight:900; text-align:left; }
        .fb-board-trump-suit { font-size:29px; line-height:1; text-align:center; }
        .fb-board-winner { font-size:.66rem; color:#ffe99a; font-weight:700; }
        @media (max-width:520px) {
            .fb-board { border-width:4px; border-radius:18px; min-height:150px; }
            .fb-board-seat { width:clamp(88px, 27%, 120px); padding:4px 3px; }
            .fb-board-viewer-seat { width:94%; padding:4px; }
            .fb-board-center { width:94px; min-height:112px; }
            .fb-board-played { width:42px; height:58px; padding:3px 4px; }
            .fb-board-played-rank { font-size:13px; }
            .fb-board-played-suit { font-size:25px; }
            .fb-board-trump-card { width:40px; height:58px; }
            .fb-board-trump-rank { font-size:13px; }
            .fb-board-trump-suit { font-size:25px; }
            .fb-board-card-back { width:12px; flex-basis:12px; margin-left:-6px; }
        }
        </style>
        """.replace("TRUMP_INK", trump_ink)
        .replace("BOARD_SCALE", str(board_shell_scale))
        .replace("BOARD_ASPECT", f"{board_aspect:.2f}")
        .replace("BOARD_MIN_WIDTH", str(min_board_width))
        + '<div class="fb-board-scroll">'
        + f'<div class="fb-board-size-shell{" fb-board-integrated-shell" if integrated_mat else ""}">'
        + f'<div class="fb-board{" fb-board-integrated" if integrated_mat else ""}" style="--fb-seat-font:{seat_font};--fb-center-font:{center_font}">'
        + "".join(seat_markup)
        + "".join(played_markup)
        + '<div class="fb-board-center"><b>TRUMP</b>'
        + f'<div class="fb-board-trump-card" style="color:{trump_ink}">'
        + f'<span class="fb-board-trump-rank">{trump_label}</span>'
        + f'<span class="fb-board-trump-suit">{SUIT_SYMBOLS[trump.suit.value]}</span></div>'
        + f"<div>{center_turn}</div>{winner_note}</div></div></div></div>",
        unsafe_allow_html=True,
    )
    if not integrated_mat:
        st.caption(
            "Your private hand is shown in the hand panel. Opponents' hands remain private "
            "and appear only as card backs and counts."
        )


def render_hand_and_actions(
    code: str,
    name: str,
    state: dict,
    players: list[str],
    player_index: int,
    round_no: int,
    is_host: bool,
    store: OnlineRoomStore,
    compact_hand: bool = False,
    bordered: bool = True,
    section_title: str = "Your hand",
    card_width_px: int = 68,
    max_cards_per_row: int = 8,
    embedded_in_board: bool = False,
) -> None:
    """Render the playable private hand and phase controls in one grouped panel."""
    game_number = int(state.get("game_number", 1))
    panel = st.container(border=True) if bordered else nullcontext()
    with panel:
        if embedded_in_board:
            st.markdown(
                f'<div class="fb-hand-heading">{html.escape(section_title)}</div>',
                unsafe_allow_html=True,
            )
        else:
            st.markdown(f"### {html.escape(section_title)}")
        hand_cards = sorted(
            [
                Card(Suit(suit), int(rank))
                for suit, rank in state.get("hands", {}).get(str(player_index), [])
            ],
            key=lambda card: (list(Suit).index(card.suit), card.rank),
        )
        can_play = state["status"] == "playing" and state.get("current_turn") == player_index
        if state["status"] in {"bidding", "bids_review", "playing", "round_review"}:
            if can_play:
                led_suit = Suit(state["trick_plays"][0]["suit"]) if state["trick_plays"] else None
                allowed = legal_cards(hand_cards, led_suit)
                selected_key = f"selected_play_card_{code}_{game_number}_{player_index}"
                selected_tuple = st.session_state.get(selected_key)
                selected_card = (
                    Card(Suit(selected_tuple[0]), int(selected_tuple[1]))
                    if selected_tuple
                    else None
                )
                if selected_card not in hand_cards or selected_card not in allowed:
                    selected_card = None
                    st.session_state.pop(selected_key, None)
                newly_selected, card_was_clicked, submit_card = render_hand_cards(
                    hand_cards,
                    compact=compact_hand,
                    clickable=True,
                    allowed_cards=allowed,
                    key_prefix=f"play_card_{code}_{game_number}_{player_index}",
                    selected_card=selected_card,
                    confirm_key=f"confirm_play_card_{code}_{game_number}_{player_index}",
                    card_width_px=card_width_px,
                    max_cards_per_row=max_cards_per_row,
                )
                if card_was_clicked:
                    if newly_selected is None:
                        st.session_state.pop(selected_key, None)
                    else:
                        st.session_state[selected_key] = (
                            newly_selected.suit.value,
                            newly_selected.rank,
                        )
                selected_tuple = st.session_state.get(selected_key)
                if selected_tuple:
                    selected_card = Card(Suit(selected_tuple[0]), int(selected_tuple[1]))
                    st.caption(f"Selected: {card_label(selected_card)} · select it again to clear")
                if submit_card:
                    selected_tuple = st.session_state.get(selected_key)
                    if selected_tuple:
                        selected_card = Card(Suit(selected_tuple[0]), int(selected_tuple[1]))
                        try:
                            store.play_card(
                                code, name, selected_card.suit.value, selected_card.rank
                            )
                            st.session_state.pop(selected_key, None)
                            st.rerun()
                        except ValueError as exc:
                            st.error(str(exc))
            else:
                st.session_state.pop(
                    f"selected_play_card_{code}_{game_number}_{player_index}", None
                )
                render_hand_cards(hand_cards, compact=compact_hand, card_width_px=card_width_px)
        else:
            st.caption("Your cards will appear here when the next hand is dealt.")

        if state["status"] == "bidding":
            bid_index = state["bid_order"][state["bid_turn"]]
            current_bidder = players[bid_index]
            if current_bidder == name:
                if player_index == int(state.get("dealer_index", 0)):
                    bids_from_others = sum(
                        int(value)
                        for player, value in state.get("bids", {}).items()
                        if player != name
                    )
                    forbidden_bid = round_no - bids_from_others
                    if 0 <= forbidden_bid <= round_no:
                        st.warning(f"Dealer restriction: you cannot bid {forbidden_bid}.")
                    else:
                        st.info(f"Dealer: you may bid any number from 0 to {round_no}.")
                bid = st.number_input(
                    "Your bid",
                    min_value=0,
                    max_value=round_no,
                    step=1,
                    key=f"bid_{game_number}_{state['round_index']}_{name}",
                )
                if st.button(
                    "Submit bid", type="primary", key=f"submit_bid_{code}_{game_number}_{name}"
                ):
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
                    key=f"bid_correction_player_{code}_{game_number}_{state['round_index']}",
                )
                if correction_player != "No correction":
                    revised_bid = st.number_input(
                        f"{correction_player}'s corrected bid",
                        min_value=0,
                        max_value=round_no,
                        value=int(state["bids"][correction_player]),
                        step=1,
                        key=f"review_bid_{code}_{game_number}_{state['round_index']}_{correction_player}",
                    )
                    if st.button(
                        "Save authorized bid correction",
                        key=f"save_bid_correction_{code}_{game_number}_{state['round_index']}",
                    ):
                        try:
                            store.correct_bid(code, name, correction_player, int(revised_bid))
                            st.rerun()
                        except ValueError as exc:
                            st.error(str(exc))
                if st.button(
                    "All bids good — start playing",
                    type="primary",
                    key=f"confirm_bids_{code}_{game_number}_{state['round_index']}",
                ):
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
                st.caption("Select a legal card, then tap ✓ beside the cards to play it.")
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
                        key=f"trick_review_{code}_{game_number}_{state['round_index']}_{player}",
                    )
                    if st.button(
                        f"Save {player}'s trick correction",
                        key=f"save_trick_{code}_{game_number}_{state['round_index']}_{player}",
                    ):
                        try:
                            store.correct_trick_count(code, name, player, int(corrected))
                            st.rerun()
                        except ValueError as exc:
                            st.error(str(exc))
                if st.button(
                    "All trick counts good — score round",
                    type="primary",
                    key=f"finalize_tricks_{code}_{game_number}_{state['round_index']}",
                ):
                    try:
                        store.finalize_round(code, name)
                        st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))
            else:
                st.info("Waiting for the host to confirm the trick totals.")


def render_player_table(
    state: dict,
    players: list[str],
    leader_index: int,
    active_index: int | None,
    current_winner: int | None,
    current_plays: list[dict],
) -> None:
    """Render the original grouped table with columns sized to their content."""
    st.markdown("### Player table")
    st.caption(
        "WILL WIN means the player currently holds the highest card in the trick being played; "
        "it is not a prediction of their final game result. Markers can appear together."
    )
    player_order = [(leader_index + offset) % len(players) for offset in range(len(players))]
    latest_trick = state["trick_history"][-1] if state["trick_history"] else None
    current_by_player = {play["player_index"]: play for play in current_plays}
    last_by_player = (
        {play["player_index"]: play for play in latest_trick["plays"]} if latest_trick else {}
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

    def card_value(card_play):
        if not card_play:
            return '<span class="fb-current-card fb-current-empty">—</span>'
        card = Card(Suit(card_play["suit"]), int(card_play["rank"]))
        ink_class = (
            "fb-current-red" if card.suit in (Suit.HEARTS, Suit.DIAMONDS) else "fb-current-black"
        )
        return f'<span class="fb-current-card {ink_class}">{html.escape(card_label(card))}</span>'

    headers = [
        "Player",
        "Cumulative score",
        "Bid called",
        "Tricks won",
        "Current card",
        "Current markers",
        "Last trick card",
        "Last trick markers",
    ]
    theme_text = st.get_option("theme.textColor") or "#31333F"
    theme_secondary = st.get_option("theme.secondaryBackgroundColor") or "#f0f2f6"
    theme_style = (
        f"<style>:root {{ --text-color:{html.escape(theme_text)}; "
        f"--secondary-background-color:{html.escape(theme_secondary)}; }}</style>"
    )
    table_style = """<style>
        body { margin:0; color:var(--text-color); background:transparent;
            font-family:system-ui,-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif; }
        .fb-player-table-wrap { width:100%; overflow-x:auto; }
        .fb-player-table { display:inline-table; width:max-content; min-width:0;
            max-width:none; border-collapse:collapse; font-size:.92rem;
            color:var(--text-color); }
        .fb-player-table th,.fb-player-table td { white-space:nowrap; }
        .fb-current-card { display:inline-block; min-width:42px; text-align:center;
            padding:2px 6px; border-radius:6px; font-size:1.08rem; font-weight:850;
            border:1px solid #7e8792; }
        .fb-current-black { color:#fff !important; background:#303740 !important;
            border-color:#9da7b3; }
        .fb-current-red { color:#fff !important; background:#8d2936 !important;
            border-color:#d78b94; }
        .fb-current-empty { color:var(--text-color); background:var(--secondary-background-color); }
        </style>"""
    html_rows = [
        theme_style,
        table_style,
        '<div class="fb-player-table-wrap"><table class="fb-player-table">',
        '<thead><tr style="background:var(--secondary-background-color)">',
        '<th colspan="1" style="padding:9px;text-align:left;border-bottom:3px solid var(--text-color)">1 · Player</th>',
        '<th colspan="3" style="padding:9px;text-align:center;border-left:3px solid var(--text-color);border-bottom:3px solid var(--text-color)">2 · Cumulative score + Bid + Tricks</th>',
        '<th colspan="2" style="padding:9px;text-align:center;border-left:3px solid var(--text-color);border-bottom:3px solid var(--text-color)">3 · Current card played + Current markers</th>',
        '<th colspan="2" style="padding:9px;text-align:center;border-left:3px solid var(--text-color);border-bottom:3px solid var(--text-color)">4 · Last trick card + markers</th>',
        "</tr><tr>",
    ]
    for col_index, heading in enumerate(headers):
        separator = "border-left:3px solid var(--text-color);" if col_index in (1, 4, 6) else ""
        html_rows.append(
            f'<th style="padding:7px;text-align:left;border-bottom:1px solid var(--text-color);{separator}">{heading}</th>'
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
            card_value(current_play),
            " · ".join(current_markers) or "—",
            card_value(last_play),
            " · ".join(last_markers) or "—",
        ]
        html_rows.append("<tr>")
        for col_index, value in enumerate(values):
            separator = "border-left:3px solid var(--text-color);" if col_index in (1, 4, 6) else ""
            html_rows.append(
                f'<td style="padding:8px;border-bottom:1px solid var(--text-color);{separator}">{value}</td>'
            )
        html_rows.append("</tr>")
    html_rows.append("</tbody></table></div>")
    components.html(
        "".join(html_rows),
        height=112 + 48 * len(player_order),
        scrolling=True,
    )


def render_round_feedback_and_history(
    state: dict, players: list[str], round_no: int, current_plays: list[dict]
) -> None:
    """Show bid balance and a reviewable ordered history of cards played this round."""
    if state["status"] != "bidding":
        bid_total = sum(int(value) for value in state["bids"].values())
        difference = bid_total - round_no
        if difference > 0:
            st.info(
                f"Overcalled by {difference}: bids total {bid_total}, but only {round_no} trick(s) are available."
            )
        elif difference < 0:
            st.info(
                f"Undercalled by {abs(difference)}: bids total {bid_total}, but only {round_no} trick(s) are available."
            )
        else:
            st.info("Exactly called: total bids match the number of available tricks.")
    completed_tricks = state["trick_history"]
    if completed_tricks or current_plays:
        card_count = sum(len(trick["plays"]) for trick in completed_tricks) + len(current_plays)
        with st.expander(f"All cards played this round ({card_count} cards)", expanded=False):
            for number, trick in enumerate(completed_tricks, 1):
                lead_name = trick["plays"][0]["player"] if trick["plays"] else "—"
                st.markdown(
                    f"**Trick {number} · Led by {html.escape(lead_name)} · Won by {html.escape(trick['winner'])}**"
                )
                render_play_sequence(trick["plays"])
            if current_plays:
                st.markdown(
                    f"**Current trick · {len(current_plays)} of {len(players)} cards played**"
                )
                render_play_sequence(current_plays)
    else:
        st.caption("No cards have been played in this round yet.")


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


@st.dialog("Current scores")
def show_scores(scores: dict, dealer: str, round_results: list[dict]):
    ordered = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    unique_scores = sorted({score for _, score in ordered}, reverse=True)
    ranks = {score: index + 1 for index, score in enumerate(unique_scores)}
    render_fit_table(
        [{"Rank": ranks[score], "Player": player, "Score": score} for player, score in ordered]
    )
    st.caption(f"Dealer: {dealer}")
    if round_results:
        with st.expander("Round-by-round scores", expanded=True):
            for result in round_results:
                st.markdown(f"**Round {result['round']}**")
                render_fit_table(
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
    game_number = int(state.get("game_number", 1))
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
        if st.button(
            "Current scores", key=f"local_scores_{code}_{game_number}", use_container_width=True
        ):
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
    render_fit_table(rows)
    if not is_host:
        st.info("The host enters and confirms the physical game's scores on this shared device.")
        return

    if state["status"] == "manual_bidding":
        with st.form(f"manual_bids_{code}_{game_number}_{round_index}"):
            st.markdown("**Enter each player's bid.**")
            bids = {
                player: st.number_input(
                    f"{player}'s bid",
                    min_value=0,
                    max_value=round_no,
                    value=int(state.get("bids", {}).get(player, 0)),
                    key=f"manual_bid_{code}_{game_number}_{round_index}_{player}",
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
            key=f"local_bid_correction_{code}_{game_number}_{round_index}",
        )
        if correction_player != "No correction":
            revised = st.number_input(
                f"{correction_player}'s corrected bid",
                min_value=0,
                max_value=round_no,
                value=int(state["bids"][correction_player]),
                key=f"local_bid_revised_{code}_{game_number}_{round_index}_{correction_player}",
            )
            if st.button(
                "Save bid correction", key=f"save_local_bid_{code}_{game_number}_{round_index}"
            ):
                try:
                    store.correct_bid(code, name, correction_player, int(revised))
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
        if st.button(
            "All bids good — enter tricks",
            type="primary",
            key=f"confirm_local_bids_{code}_{game_number}_{round_index}",
        ):
            try:
                store.confirm_bids(code, name)
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))

    elif state["status"] == "manual_tricks":
        with st.form(f"manual_tricks_{code}_{game_number}_{round_index}"):
            st.markdown("**Enter the number of tricks each player won.**")
            tricks = {
                player: st.number_input(
                    f"{player}'s tricks won",
                    min_value=0,
                    max_value=round_no,
                    value=0,
                    key=f"manual_tricks_{code}_{game_number}_{round_index}_{player}",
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
            key=f"local_trick_correction_{code}_{game_number}_{round_index}",
        )
        if correction_player != "No correction":
            revised = st.number_input(
                f"{correction_player}'s corrected trick total",
                min_value=0,
                max_value=round_no,
                value=int(state["tricks"][correction_player]),
                key=f"local_trick_revised_{code}_{game_number}_{round_index}_{correction_player}",
            )
            if st.button(
                "Save trick correction", key=f"save_local_trick_{code}_{game_number}_{round_index}"
            ):
                try:
                    store.correct_trick_count(code, name, correction_player, int(revised))
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
        if st.button(
            "All trick counts good — score round",
            type="primary",
            key=f"finalize_local_round_{code}_{game_number}_{round_index}",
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
    if name not in players:
        st.warning("Your player is no longer in this lobby.")
        if st.button("Return to start/join", key=f"removed_player_exit_{code}"):
            st.session_state.pop("room_code", None)
            st.session_state.pop("player_name", None)
            st.rerun()
        return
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
        render_fit_table(
            [{"Rank": ranks[score], "Player": player, "Score": score} for player, score in ordered]
        )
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

    if state.get("game_mode") == "local_scores":
        render_local_score_game(code, name, state, players)
        return

    if state.get("trick_history"):
        latest_trick = state["trick_history"][-1]
        trick_signature = (
            f"{code}:{state.get('game_number', 1)}:"
            f"{state['round_index']}:{len(state['trick_history'])}"
        )
        if st.session_state.get("last_trick_popup") != trick_signature:
            st.session_state["last_trick_popup"] = trick_signature
            show_trick_winner(latest_trick["winner"], latest_trick["plays"])

    round_no = state["round_sequence"][state["round_index"]]
    up_rounds = state["end_round"] - state["start_round"] + 1
    direction = "UP" if state["round_index"] < up_rounds else "DOWN"
    mobile_client = is_mobile_client()
    player_index = players.index(name)

    active_index = None
    if state["status"] == "bidding":
        active_index = state["bid_order"][state["bid_turn"]]
        turn_summary = f"Next bid: {players[active_index]}"
    elif state["status"] == "playing":
        active_index = state["current_turn"]
        turn_summary = f"Current turn: {players[active_index]}"
    else:
        turn_summary = f"Phase: {state['status'].replace('_', ' ').title()}"
    score_summary = " · ".join(f"{player}: {state['scores'].get(player, 0)}" for player in players)
    toolbar_left, toolbar_right = st.columns([3, 1])
    with toolbar_left:
        st.subheader(
            f"Round {state['round_index'] + 1} of {len(state['round_sequence'])} "
            f"— {round_no} card(s) per player — {direction}"
        )
        st.caption(f"{turn_summary}  |  Scores — {score_summary}")
    with toolbar_right:
        if st.button("Current scores", use_container_width=True):
            show_scores(state["scores"], players[state["dealer_index"]], state["round_results"])

    view_key = f"game_view_mode_v2_{code}"
    if view_key not in st.session_state:
        # New and existing room sessions open on the visual game mat after this update.
        # The new key intentionally avoids reviving a stale table-view default.
        st.session_state[view_key] = "Visual game mat"
    view_options = [
        "Visual game mat",
        "Split screen: hand + game mat",
        "Split screen: hand + table",
    ]
    st.checkbox("Show card faces when space allows", value=True, key=f"show_card_faces_{code}")
    if mobile_client:
        view_mode = st.selectbox("Game layout", view_options, key=view_key)
    else:
        view_mode = st.radio(
            "Game layout",
            view_options,
            horizontal=True,
            key=view_key,
            label_visibility="collapsed",
        )

    board_scale_pct = 100
    board_aspect_ratio = 1.25
    board_text_scale_pct = 100
    has_visual_board = view_mode in {"Visual game mat", "Split screen: hand + game mat"}
    split_mode = view_mode.startswith("Split screen:")
    ratio = 50

    if has_visual_board and split_mode and not mobile_client:
        ratio_col, size_col, shape_col, text_col = st.columns(4)
        with ratio_col:
            ratio = st.slider(
                "Panel split — hand / game mat (%)",
                min_value=25,
                max_value=75,
                value=50,
                step=5,
                key=f"panel_ratio_{code}",
                help="Controls the relative widths of the hand and game-mat panels.",
            )
        with size_col:
            board_scale_pct = st.slider(
                "Game mat width (% of panel)",
                min_value=50,
                max_value=100,
                value=100,
                step=5,
                key=f"visual_board_scale_v2_{code}",
                help="Panel split sets the column width; this slider then sets the board width within that column.",
            )
        with shape_col:
            aspect_value = st.slider(
                "Mat width ÷ height (%)",
                min_value=90,
                max_value=200,
                value=140,
                step=5,
                key=f"visual_board_aspect_v2_{code}",
            )
            board_aspect_ratio = aspect_value / 100
        with text_col:
            board_text_scale_pct = st.slider(
                "Game mat text size (%)",
                min_value=70,
                max_value=130,
                value=100,
                step=5,
                key=f"visual_board_text_{code}",
            )
    elif has_visual_board:
        if mobile_client:
            board_scale_pct = st.slider(
                "Game mat width (% of screen)",
                min_value=50,
                max_value=100,
                value=100,
                step=5,
                key=f"visual_board_scale_v2_{code}",
                help="Changes the width of the entire felt surface, including your hand and controls.",
            )
            aspect_value = st.slider(
                "Mat width ÷ height (%)",
                min_value=90,
                max_value=200,
                value=140,
                step=5,
                key=f"visual_board_aspect_v2_{code}",
            )
            board_aspect_ratio = aspect_value / 100
            board_text_scale_pct = st.slider(
                "Game mat text size (%)",
                min_value=70,
                max_value=130,
                value=100,
                step=5,
                key=f"visual_board_text_{code}",
            )
        else:
            size_col, shape_col, text_col = st.columns(3)
            with size_col:
                board_scale_pct = st.slider(
                    "Game mat width (% of available screen)",
                    min_value=50,
                    max_value=100,
                    value=100,
                    step=5,
                    key=f"visual_board_scale_v2_{code}",
                    help="Changes the width of the whole felt mat and hand panel, not just the drawing inside it.",
                )
            with shape_col:
                aspect_value = st.slider(
                    "Mat width ÷ height (%)",
                    min_value=90,
                    max_value=200,
                    value=140,
                    step=5,
                    key=f"visual_board_aspect_v2_{code}",
                )
                board_aspect_ratio = aspect_value / 100
            with text_col:
                board_text_scale_pct = st.slider(
                    "Game mat text size (%)",
                    min_value=70,
                    max_value=130,
                    value=100,
                    step=5,
                    key=f"visual_board_text_{code}",
                )
    elif split_mode and not mobile_client:
        ratio = st.slider(
            "Panel split — hand / table (%)",
            min_value=25,
            max_value=75,
            value=50,
            step=5,
            key=f"panel_ratio_{code}",
        )

    current_plays = state["trick_plays"]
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

    def render_hand_panel(
        compact_hand: bool = False,
        embedded_in_board: bool = False,
        card_width_px: int = 68,
        max_cards_per_row: int | None = None,
    ):
        render_hand_and_actions(
            code=code,
            name=name,
            state=state,
            players=players,
            player_index=player_index,
            round_no=round_no,
            is_host=is_host,
            store=store,
            compact_hand=compact_hand,
            bordered=not embedded_in_board,
            section_title=("THIS IS YOUR HAND" if embedded_in_board else "Your hand"),
            card_width_px=card_width_px,
            max_cards_per_row=(
                max_cards_per_row if max_cards_per_row is not None else (5 if mobile_client else 8)
            ),
            embedded_in_board=embedded_in_board,
        )

    def render_visual_panel(viewer_hand_label: str = "YOUR HAND · LEFT PANEL"):
        render_visual_board(
            state,
            players,
            player_index,
            active_index,
            current_winner,
            board_scale_pct=board_scale_pct,
            aspect_ratio=board_aspect_ratio,
            viewer_hand_label=viewer_hand_label,
            text_scale_pct=board_text_scale_pct,
        )

    def render_table_panel():
        leader_index = state["leader_index"]
        trump_suit, trump_rank = state["trump_card"]
        trump_card = Card(Suit(trump_suit), int(trump_rank))
        trump_col, trick_col = st.columns([1, 3], vertical_alignment="center")
        with trump_col:
            st.markdown("**Trump card**")
            render_hand_cards(
                [trump_card],
                compact=not st.session_state.get(f"show_card_faces_{code}", True),
            )
        with trick_col:
            render_play_sequence(current_plays, "Cards played this trick — in play order")
            if current_winner is not None:
                st.caption(f"Currently winning this trick: {players[current_winner]}")
        st.write(f"**Led by:** {players[leader_index]}")
        if active_index is not None:
            phase_label = "Bid turn" if state["status"] == "bidding" else "Current turn"
            st.write(f"**{phase_label}:** {players[active_index]}")
        else:
            st.write(f"**Phase:** {state['status'].replace('_', ' ').title()}")
        render_player_table(
            state, players, leader_index, active_index, current_winner, current_plays
        )

    if view_mode == "Visual game mat":
        # The keyed container is the full felt surface, including the board, hand,
        # bidding/trick controls, and hand-size slider. Its width follows the mat slider.
        mat_key = f"visual_game_mat_{code}"
        mat_width = max(50, min(100, int(board_scale_pct)))
        st.markdown(
            f"""
            <style>
            .st-key-{mat_key} {{
                display:block !important;
                flex:0 1 auto !important;
                align-self:center !important;
                width:{mat_width}% !important;
                max-width:1400px !important;
                min-width:0 !important;
                margin-left:auto !important;
                margin-right:auto !important;
                box-sizing:border-box !important;
                background:radial-gradient(circle at 50% 46%, #2c7653 0%, #1b5a3e 56%, #103c2b 100%);
                border:6px solid #8b6c46; border-radius:28px;
                padding:12px 16px 18px; box-shadow:inset 0 0 0 3px #ffffff30, 0 5px 15px #0004;
                color:#fff;
                --fb-mat-widget-bg:#ffffff;
                --fb-mat-widget-fg:#172019;
                --fb-mat-widget-border:#5f7568;
                --fb-mat-widget-placeholder:#64736a;
            }}
            [data-theme="dark"] .st-key-{mat_key},
            .stApp[data-theme="dark"] .st-key-{mat_key} {{
                --fb-mat-widget-bg:#17251f;
                --fb-mat-widget-fg:#f4faf6;
                --fb-mat-widget-border:#9bb8a7;
                --fb-mat-widget-placeholder:#a9c1b3;
            }}
            .st-key-{mat_key} [data-testid="stMarkdownContainer"] h3,
            .st-key-{mat_key} [data-testid="stMarkdownContainer"] p,
            .st-key-{mat_key} [data-testid="stWidgetLabel"] p,
            .st-key-{mat_key} [data-testid="stCaptionContainer"] {{ color:#fff !important; }}
            .st-key-{mat_key} .fb-hand-heading {{
                color:#fff2bd; font-size:.62rem; font-weight:850; letter-spacing:.055em;
                line-height:1.1; margin:2px 0 6px; text-transform:uppercase;
            }}
            .st-key-{mat_key} [data-testid="stAlert"] {{
                background:var(--fb-mat-widget-bg) !important;
                color:var(--fb-mat-widget-fg) !important;
                border:1px solid var(--fb-mat-widget-border) !important;
                border-radius:8px !important;
            }}
            .st-key-{mat_key} [data-testid="stAlert"] p,
            .st-key-{mat_key} [data-testid="stAlert"] span,
            .st-key-{mat_key} [data-testid="stAlert"] div,
            .st-key-{mat_key} [data-testid="stAlert"] svg {{
                color:var(--fb-mat-widget-fg) !important;
                fill:var(--fb-mat-widget-fg) !important;
            }}
            .st-key-{mat_key} [data-testid="stNumberInput"] input,
            .st-key-{mat_key} [data-testid="stTextInput"] input,
            .st-key-{mat_key} [data-testid="stSelectbox"] [data-baseweb="select"] > div {{
                background:var(--fb-mat-widget-bg) !important;
                color:var(--fb-mat-widget-fg) !important;
                -webkit-text-fill-color:var(--fb-mat-widget-fg) !important;
                border-color:var(--fb-mat-widget-border) !important;
            }}
            .st-key-{mat_key} [data-testid="stSelectbox"] [data-baseweb="select"] *,
            .st-key-{mat_key} [data-testid="stNumberInput"] button {{
                color:var(--fb-mat-widget-fg) !important;
                fill:var(--fb-mat-widget-fg) !important;
            }}
            .st-key-{mat_key} [data-testid="stNumberInput"] input::placeholder,
            .st-key-{mat_key} [data-testid="stTextInput"] input::placeholder {{
                color:color-mix(in srgb, var(--fb-mat-widget-fg) 62%, transparent) !important;
                -webkit-text-fill-color:color-mix(in srgb, var(--fb-mat-widget-fg) 62%, transparent) !important;
            }}
            .st-key-{mat_key} [data-testid="stWidgetLabel"] {{ color:#fff !important; }}
            .st-key-{mat_key} [data-testid="stButton"] button[kind="primary"] {{
                background:#f4e7bd !important; color:#2b2415 !important;
                -webkit-text-fill-color:#2b2415 !important; border:1px solid #c9b477 !important;
            }}
            .st-key-{mat_key} [data-testid="stButton"] button:not([kind="primary"]) {{
                background:var(--fb-mat-widget-bg) !important;
                color:var(--fb-mat-widget-fg) !important;
                -webkit-text-fill-color:var(--fb-mat-widget-fg) !important;
                border:1px solid var(--fb-mat-widget-border) !important;
            }}
            .st-key-{mat_key} div[class*="st-key-play_card"] [data-testid="stButton"] button {{
                background:#fff !important; color:#171717 !important;
                -webkit-text-fill-color:#171717 !important;
            }}
            .st-key-{mat_key} div[class*="st-key-play_card"] [data-testid="stButton"] button:disabled {{
                opacity:.34 !important; filter:grayscale(.65) !important;
                background:#d8d8d8 !important; color:#777 !important;
                -webkit-text-fill-color:#777 !important; border-color:#999 !important;
            }}
            .st-key-{mat_key} div[class*="st-key-confirm_play_card"] [data-testid="stButton"] button {{
                background:#176b42 !important; color:#fff !important;
                -webkit-text-fill-color:#fff !important;
            }}
            @media (max-width:640px) {{
                .st-key-{mat_key} {{ border-width:4px; padding:8px 8px 12px; }}
            }}
            </style>
            """,
            unsafe_allow_html=True,
        )
        with st.container(key=mat_key):
            render_visual_board(
                state,
                players,
                player_index,
                active_index,
                current_winner,
                board_scale_pct=board_scale_pct,
                aspect_ratio=board_aspect_ratio,
                viewer_hand_label="YOUR HAND",
                integrated_mat=True,
            )
            # This slider sits immediately below the visual board and directly controls
            # the native card buttons rendered below it.
            hand_size_pct = st.slider(
                "Hand card size",
                min_value=70,
                max_value=135,
                value=100,
                step=5,
                key=f"visual_hand_size_v2_{code}",
                help="Adjusts the actual width and height of each card in your hand.",
            )
            base_card_width = 64 if mobile_client else 88
            mat_card_factor = 0.78 + (0.22 * board_scale_pct / 100)
            hand_card_width = round(base_card_width * mat_card_factor * hand_size_pct / 100)
            hand_card_width = max(40, min(120, hand_card_width))
            if mobile_client:
                cards_per_row = 3 if mat_width <= 65 else 5
            else:
                cards_per_row = max(3, min(8, round(4 + (mat_width - 50) / 12.5)))
            render_hand_panel(
                compact_hand=not st.session_state.get(f"show_card_faces_{code}", True),
                embedded_in_board=True,
                card_width_px=hand_card_width,
                max_cards_per_row=cards_per_row,
            )
    elif view_mode == "Split screen: hand + game mat":
        if mobile_client:
            render_hand_panel(
                compact_hand=not st.session_state.get(f"show_card_faces_{code}", True)
            )
            render_visual_panel("YOUR HAND · PLAYABLE HAND ABOVE")
        else:
            hand_col, game_col = st.columns([ratio, 100 - ratio], gap="medium")
            with hand_col:
                render_hand_panel(
                    compact_hand=(
                        ratio < 45 or not st.session_state.get(f"show_card_faces_{code}", True)
                    )
                )
            with game_col:
                render_visual_panel("YOUR HAND · LEFT PANEL")
    else:
        if mobile_client:
            render_hand_panel(
                compact_hand=not st.session_state.get(f"show_card_faces_{code}", True)
            )
            render_table_panel()
        else:
            hand_col, game_col = st.columns([ratio, 100 - ratio], gap="medium")
            with hand_col:
                render_hand_panel(
                    compact_hand=(
                        ratio < 45 or not st.session_state.get(f"show_card_faces_{code}", True)
                    )
                )
            with game_col:
                render_table_panel()

    render_round_feedback_and_history(state, players, round_no, current_plays)


if "room_code" in st.session_state:

    @st.fragment(run_every="3s")
    def live_room(code: str, name: str):
        render_room(code, name)

    live_room(st.session_state["room_code"], st.session_state["player_name"])
else:
    render_landing_page()
