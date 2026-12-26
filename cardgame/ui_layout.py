"""Responsive display calculations shared by Farmer's Bridge interfaces.

This module deliberately contains no Streamlit imports. Keeping layout arithmetic here
makes the responsive rules easy to test without installing the optional web interface.
"""

from __future__ import annotations

import math


def clamp_display_value(value: int | float, minimum: int, maximum: int) -> int:
    """Convert a display setting to an integer inside its supported range."""
    return max(minimum, min(maximum, int(round(value))))


def scaled_font_px(base_size_px: int | float, scale_pct: int | float) -> int:
    """Return an explicit pixel font size for a percentage text-scale setting.

    Explicit pixel values are used instead of multiplying CSS lengths inside ``calc``.
    That keeps the text slider reliable in mobile browsers with older CSS math support.
    """
    scale = clamp_display_value(scale_pct, 60, 180) / 100
    return max(8, int(round(float(base_size_px) * scale)))


def visual_board_font_sizes(text_scale_pct: int | float) -> dict[str, int]:
    """Return the scaled pixel sizes for all labels and cards on the visual board.

    Every board text element uses this map, so changing the text-size slider affects
    player names, scores, bids, tricks, markers, card ranks and the center status together.
    """
    return {
        "seat": scaled_font_px(14.5, text_scale_pct),
        "player": scaled_font_px(16, text_scale_pct),
        "score": scaled_font_px(13.5, text_scale_pct),
        "stats": scaled_font_px(13.5, text_scale_pct),
        "own_played": scaled_font_px(12, text_scale_pct),
        "own_played_small": scaled_font_px(10.5, text_scale_pct),
        "card_count": scaled_font_px(12, text_scale_pct),
        "marker": scaled_font_px(10.5, text_scale_pct),
        "order": scaled_font_px(12.5, text_scale_pct),
        "played_rank": scaled_font_px(17, text_scale_pct),
        "played_suit": scaled_font_px(30, text_scale_pct),
        "center": scaled_font_px(14, text_scale_pct),
        "trump_rank": scaled_font_px(16.5, text_scale_pct),
        "trump_suit": scaled_font_px(30, text_scale_pct),
        "winner": scaled_font_px(12.5, text_scale_pct),
    }


def calculate_hand_card_width(
    hand_size_pct: int,
    board_width_px: int,
    mobile_client: bool,
    panel_width_pct: int = 100,
) -> int:
    """Return card width scaled by hand preference, board width, and panel width.

    The base dimensions are smaller on phones. The board and split-panel multipliers
    make cards respond to the space actually available, while the hand-size slider
    remains the main user-controlled adjustment.
    """
    hand_scale = clamp_display_value(hand_size_pct, 60, 160) / 100
    board_scale = normalize_board_width(board_width_px) / 2000
    panel_scale = clamp_display_value(panel_width_pct, 25, 100) / 100
    base_width = 64 if mobile_client else 92
    mat_factor = 0.70 + (0.30 * board_scale)
    panel_factor = 0.62 + (0.38 * min(1.0, panel_scale / 0.55))
    return clamp_display_value(base_width * mat_factor * panel_factor * hand_scale, 40, 150)


def card_fan_overlap_px(card_width_px: int | float) -> int:
    """Return a fan overlap that leaves a practical touch target exposed.

    The exposed step remains at least 44 px whenever the card itself is wide enough.
    Smaller cards use little or no overlap rather than making the selectable area
    unreasonably narrow. The overlap is capped so every card still reads as a card.
    """
    width = clamp_display_value(card_width_px, 40, 150)
    desired_overlap = round(width * 0.35)
    maximum_for_touch_target = max(0, width - 44)
    return max(0, min(desired_overlap, maximum_for_touch_target, 42))


def card_fan_advance_px(card_width_px: int | float) -> int:
    """Return the horizontal distance occupied by one overlapped card in a fan."""
    width = clamp_display_value(card_width_px, 40, 150)
    return max(18, width - card_fan_overlap_px(width))


def normalize_board_width(value: int | float) -> int:
    """Normalize the board's maximum width in pixels (320–2000 px)."""
    return clamp_display_value(value, 320, 2000)


def normalize_board_height(value: int | float) -> int:
    """Normalize the board's independent height in pixels (380–1400 px)."""
    return clamp_display_value(value, 380, 1400)


def normalize_board_text_scale(value: int | float) -> int:
    """Normalize the board text scale percentage used by every board label."""
    return clamp_display_value(value, 60, 180)


def normalize_hand_size(value: int | float) -> int:
    """Normalize the hand-card size percentage used for split and mat views."""
    return clamp_display_value(value, 60, 160)


def board_minimum_height_px(
    player_count: int,
    text_scale_pct: int | float,
    *,
    compact_seats: bool = False,
) -> int:
    """Give the board enough vertical room for seats at the selected text scale."""
    if player_count < 1:
        return 420
    if compact_seats:
        # Compact layouts place opponents in two columns, the trump panel between
        # them and the viewer seat, and the viewer seat at the bottom. Keep all seats
        # in normal document flow (not an inner scroller) so mobile has one vertical
        # scroll surface. Add one seat-row height per extra opponent row.
        opponent_rows = max(1, math.ceil((player_count - 1) / 2))
        extra_text = max(0, normalize_board_text_scale(text_scale_pct) - 100) * 1.4
        required = 38 + opponent_rows * 82 + 108 + 96 + extra_text
        return min(1200, max(380, int(round(required))))
    extra_players = max(0, player_count - 6) * 55
    extra_text = max(0, normalize_board_text_scale(text_scale_pct) - 100) * 1.8
    return min(1100, max(380, int(round(380 + extra_players + extra_text))))


def board_minimum_width_px(player_count: int, *, compact_seats: bool = False) -> int:
    """Add horizontal scroll space for large tables instead of overlapping seats."""
    if compact_seats:
        return 0
    if player_count <= 6:
        return 0
    return min(2500, player_count * 108)


def use_compact_player_seats(player_count: int, compact_layout: bool = False) -> bool:
    """Use a compact seat roster for crowded games and smaller touch layouts.

    Seven or more players always use the roster. Every phone/tablet layout uses the
    compact two-column opponent grid and a dedicated viewer seat at the bottom; this
    prevents the radial seats from colliding with the trump panel on narrow screens.
    """
    return compact_layout or player_count >= 7


def detect_compact_client(user_agent: str) -> bool:
    """Identify common phone and tablet user agents for the automatic layout mode.

    User-agent detection is only a starting point. The app also exposes a manual
    Compact/Wide override because iPadOS desktop browsing can identify as macOS.
    """
    agent = (user_agent or "").lower()
    if any(
        token in agent for token in ("iphone", "ipod", "mobile", "ipad", "tablet", "kindle", "silk")
    ):
        return True
    return "android" in agent and "mobile" not in agent


def resolve_compact_layout(layout_preference: str, user_agent: str) -> bool:
    """Resolve Automatic, Compact, or Wide layout preference to a boolean."""
    preference = (layout_preference or "Automatic").strip().lower()
    if preference.startswith("compact"):
        return True
    if preference.startswith("wide"):
        return False
    return detect_compact_client(user_agent)


def player_seat_position(
    player_count: int,
    seat_offset: int,
    *,
    viewer_seat: bool = False,
) -> tuple[float, float]:
    """Place the viewer at the bottom and opponents along the upper semicircle.

    A top-arc layout reserves the lower part of the felt for the current player's hand
    and keeps opponent seats away from that hand. Larger tables gain horizontal scroll
    width separately so their labels do not collide.
    """
    if player_count < 1:
        raise ValueError("A game board requires at least one player.")
    if not 0 <= seat_offset < player_count:
        raise ValueError("Seat offset must identify a player in the board.")
    if viewer_seat:
        return 50.0, 87.0
    opponent_count = player_count - 1
    if opponent_count == 1:
        return 50.0, 14.0
    angle = math.pi - ((seat_offset - 1) * math.pi / (opponent_count - 1))
    return 50 + 36 * math.cos(angle), 50 - 36 * math.sin(angle)


def played_card_position(player_count: int, seat_offset: int) -> tuple[float, float]:
    """Place played cards between each opponent seat and the central trump panel."""
    if player_count < 1:
        raise ValueError("A game board requires at least one player.")
    if not 0 <= seat_offset < player_count:
        raise ValueError("Seat offset must identify a player in the board.")
    opponent_count = player_count - 1
    if opponent_count == 1:
        return 50.0, 31.0
    angle = math.pi - ((seat_offset - 1) * math.pi / (opponent_count - 1))
    return 50 + 20 * math.cos(angle), 50 - 19 * math.sin(angle)


def board_seat_width_percent(player_count: int) -> float:
    """Choose narrower seat widths for large games, with a readable lower bound."""
    if player_count < 1:
        return 20.0
    return max(5.5, min(23.0, 72.0 / player_count))
