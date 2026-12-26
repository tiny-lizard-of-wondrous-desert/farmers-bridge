"""DISPLAY / STREAMLIT functionality. Game rules live in cardgame/ (back end).

Sections: styles · cards · shared number entry · scores · table · local scoring
"""

import html

import streamlit as st

from cardgame import view
from cardgame.online import player_color_hex

SYMBOLS = {"Clubs": "♣︎", "Diamonds": "♦︎", "Hearts": "♥︎", "Spades": "♠︎"}
RANKS = {11: "J", 12: "Q", 13: "K", 14: "A"}

# ---------- styles ----------
CSS = """<style>
.block-container{padding:3rem .6rem 1rem;max-width:900px}
.fb-mat{container-type:inline-size;margin-bottom:8px}
.fb-seats{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:1.5cqw;padding:2cqw;
 color:#fff}
.st-key-mat{border:5px solid #8b6c46;border-radius:28px;padding:10px;gap:.5rem;
 background:radial-gradient(circle,#2c7653,#1b5a3e 55%,#103c2b)}
.fb-seat,.fb-centre{align-self:center;font-size:calc(clamp(.55rem,3.4cqw,.9rem) * var(--fb-scale,1))}
.fb-centre{display:flex;flex-direction:column;align-items:center;text-align:center}
.fb-centre .fb-card{width:3.4em;height:4.6em;font-size:1.35em}
.fb-back{display:inline-block;width:.8em;height:1.1em;vertical-align:middle;border:1px solid #fff;
 border-radius:2px;background:repeating-linear-gradient(45deg,#164d7d 0 2px,#fff 2px 3px)}
.fb-seat{min-width:0;border:2px solid;border-radius:10px;padding:4px;text-align:center;
 line-height:1.35;background:#092c21;overflow-wrap:anywhere}
.fb-turn{background:#f4e7bd;color:#211a08}
.fb-card{display:inline-flex;flex-direction:column;justify-content:center;align-items:center;
 width:42px;height:56px;margin:2px;border-radius:6px;background:#fff;color:#111;
 border:1px solid #888;font:800 1.06rem/1.15 Arial,sans-serif;overflow:hidden}
.fb-red{color:#c0171f}
[class*="st-key-card_"] button{width:clamp(44px,12vw,68px);height:clamp(64px,17vw,96px);padding:0;
 background:#fff!important;border:2px solid #888;color:#111!important}
[class*="st-key-card_Hearts"] button,[class*="st-key-card_Diamonds"] button{color:#c0171f!important}
[class*="st-key-card_"] button p{font:800 calc(clamp(17px,4.6vw,24px) * var(--fb-scale,1))/1.15 Arial,sans-serif;color:inherit}
[class*="_sel"] button{background:#ffe27a!important;border:3px solid #e0a100;transform:translateY(-6px)}
[class*="st-key-card_"] button:disabled{background:#aab3ae!important;opacity:.55}
.st-key-split [data-testid="stHorizontalBlock"]{flex-wrap:nowrap;gap:.4rem}
.st-key-split [data-testid="stColumn"]{min-width:0!important}
.fb-trick{display:flex;flex-wrap:wrap;gap:8px;justify-content:center}
.fb-trick>div{display:flex;flex-direction:column;align-items:center;font-size:.85rem;max-width:7rem;
 overflow-wrap:anywhere;text-align:center}
</style>"""


def render_options():
    """Per-device display choices."""
    with st.expander("Display options"):
        size = st.slider("Text size", 80, 180, 100, step=10, format="%d%%", key="text_size")
        st.toggle("Show how many cards each player holds", value=False, key="show_counts")
    st.markdown(
        f"<style>html{{font-size:{size}%}}:root{{--fb-scale:{size / 100}}}</style>",
        unsafe_allow_html=True,
    )


# ---------- cards ----------
def card_html(suit: str, rank: int) -> str:
    red = " fb-red" if suit in ("Hearts", "Diamonds") else ""
    return f'<span class="fb-card{red}"><span>{RANKS.get(rank, rank)}</span><span>{SYMBOLS[suit]}</span></span>'


def _toggle(key, value):
    st.session_state[key] = None if st.session_state.get(key) == value else value


def render_hand(code, name, state, index, store):
    """The viewer's cards in a wrapping row; tappable only on their turn."""
    hand = view.sorted_hand(state, index)
    if not hand:
        return
    if state["status"] != "playing" or state["current_turn"] != index:
        cards = "".join(card_html(c.suit.value, c.rank) for c in hand)
        st.markdown(f'<div style="text-align:center">{cards}</div>', unsafe_allow_html=True)
        return
    allowed = view.playable(state, hand)
    key = f"pick_{code}_{state['round_index']}_{index}"
    picked = st.session_state.get(key)
    with st.container(horizontal=True, horizontal_alignment="center", gap="small"):
        for c in hand:
            value = (c.suit.value, c.rank)
            st.button(
                f"{RANKS.get(c.rank, c.rank)}  \n{SYMBOLS[c.suit.value]}",
                key=f"card_{c.suit.value}_{c.rank}" + ("_sel" if value == picked else ""),
                disabled=value not in allowed,
                on_click=_toggle,
                args=(key, value),
            )
    last = len(hand) == 1
    if last:
        picked = (hand[0].suit.value, hand[0].rank)
    if st.button(
        "Throw in last card" if last else "Play selected card",
        type="primary",
        disabled=picked not in allowed,
        use_container_width=True,
    ):
        try:
            store.play_card(code, name, *picked)
            st.session_state.pop(key, None)
            st.rerun()
        except ValueError as exc:
            st.error(str(exc))


# ---------- shared number entry (bids, tricks and fixes all use this) ----------
def number_box(label, round_no, key, value=0) -> int:
    return int(st.number_input(label, 0, round_no, int(value), key=key, width=140))


def number_entry(players, round_no, key, values=None):
    """Small +/- boxes in a wrapping row, one per player."""
    with st.container(horizontal=True, gap="small"):
        return {
            p: number_box(p, round_no, f"{key}_{p}", (values or {}).get(p, 0))
            for p in players
        }


def render_fixes(code, host, state, players, store):
    """Host-only, optional. view.fix_window decides what can still be changed."""
    window = view.fix_window(state)
    if not window:
        return
    with st.popover(f"Fix {window}" if window == "bids" else "Fix last round's tricks"):
        key = f"fix_{code}_{len(state.get('round_results', []))}_{window}"
        if window == "bids":
            round_no = state["round_sequence"][state["round_index"]]
            values = number_entry(players, round_no, key, state["bids"])
        else:
            last = state["round_results"][-1]
            values = number_entry(players, last["round"], key, last["tricks"])
        if st.button("Save fix", type="primary"):
            try:
                store.fix_round(code, host, **{window: values})
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))


# ---------- scores ----------
def render_scores(state, players):
    """One row per round: bid/tricks and running total; Ⓓ marks the dealer."""
    head = "".join(f"<th>{html.escape(p)}</th>" for p in players)
    rows = ""
    for r in state.get("round_results", []):
        cells = "".join(
            f"<td>{r['bids'][p]}/{r['tricks'][p]} → <b>{r['scores'][p]}</b>"
            f"{' Ⓓ' if r.get('dealer') == p else ''}</td>"
            for p in players
        )
        rows += f"<tr><td>{r['round']}</td>{cells}</tr>"
    st.markdown(
        f'<div style="overflow-x:auto"><table><tr><th>Cards</th>{head}</tr>{rows}</table></div>',
        unsafe_allow_html=True,
    )


# ---------- online table ----------
def seat_slots(count):
    """(row, column) for each seat, clockwise from the viewer at bottom centre."""
    rows = max(3, count // 2)  # edge of a 3-column grid holds 2 * rows + 2 seats
    slots = (
        [(rows, 2), (rows, 1)]
        + [(r, 1) for r in range(rows - 1, 0, -1)]
        + [(1, 2)]
        + [(r, 3) for r in range(1, rows + 1)]
    )
    spread = {2: [0, 4], 3: [0, 3, 5], 4: [0, 2, 4, 6], 5: [0, 2, 3, 5, 6],
              6: [0, 1, 3, 4, 5, 7], 7: [0, 1, 2, 3, 5, 6, 7]}
    return [slots[n] for n in spread.get(count, range(count))], rows


def render_mat(state, players, me):
    """Felt table: players around the edge, face-up trump in the middle."""
    active = (
        state["bid_order"][state["bid_turn"]] if state["status"] == "bidding" else state["current_turn"]
    )
    pause = paused(state)
    shown = pause["trick"]["plays"] if pause else state["trick_plays"]
    by_player = {p["player_index"]: p for p in shown}
    winning = view.current_winner(state)
    if pause:
        active = None
        winning = players.index(pause["trick"]["winner"])
    slots, rows = seat_slots(len(players))
    middle = "2" if rows == 3 else f"2 / {rows}"
    seats = (
        f'<div class="fb-centre" style="grid-area:{middle} / 2">'
        f"<b>{view.round_label(state)}</b>{card_html(*state['trump_card'])}<span>Trump</span></div>"
    )
    for offset, (row, column) in enumerate(slots):
        i = (me + offset) % len(players)
        p, play = players[i], by_player.get(i)
        held = len(state["hands"].get(str(i), []))
        seats += (
            f'<div class="fb-seat{" fb-turn" if i == active else ""}" style="grid-area:{row} / {column};'
            f'border-color:{player_color_hex(state["players"][i].get("color"))}">'
            f"<b>{html.escape(p)}</b>{' Ⓓ' if i == state['dealer_index'] else ''}<br>"
            f"Score {state['scores'].get(p, 0)}<br>"
            f"Bid {state['bids'].get(p, '–')} · Won {state['tricks'].get(p, 0)}<br>"
            + (f'<span class="fb-back"></span> ×{held}<br>' if st.session_state.get("show_counts") else "")
            + ""
            f"{card_html(play['suit'], play['rank']) if play else ''}"
            f"{('<br>won' if pause else '<br>winning') if i == winning else ''}</div>"
        )
    st.markdown(f'<div class="fb-mat"><div class="fb-seats">{seats}</div></div>', unsafe_allow_html=True)
    if pause:
        return
    if state["status"] != "bidding":
        st.caption(view.call_summary(state))
    st.markdown(f"**Turn: {html.escape(players[active])}**")


def paused(state):
    return view.active_pause(state, st.session_state.get("skipped_pause"))


def trick_html(trick):
    """A trick as cards with each player's name underneath."""
    cards = "".join(
        f"<div>{card_html(p['suit'], p['rank'])}<span>{html.escape(p['player'])}"
        f"{' ★' if p['player'] == trick['winner'] else ''}</span></div>"
        for p in trick["plays"]
    )
    return f'<div class="fb-trick">{cards}</div>'


def render_last_trick(state):
    """Below the mat: the most recent finished trick."""
    history = state.get("trick_history")
    trick = history[-1] if history else state.get("last_trick")
    if trick:
        label = "Last trick" if history else "Last round's final trick"
        st.markdown(f"**{label}** · ★ {html.escape(trick['winner'])} won")
        st.markdown(trick_html(trick), unsafe_allow_html=True)


def render_pause(state, players, pause):
    st.session_state["showing_pause"] = pause["id"]
    winner = html.escape(pause["trick"]["winner"])
    st.markdown(f"**{winner} won {'the last trick of the round' if pause['round_end'] else 'the trick'}**")
    if pause["round_end"]:
        render_scores(state, players)
    st.button(
        "Continue",
        type="primary",
        on_click=st.session_state.__setitem__,
        args=("skipped_pause", pause["id"]),
        use_container_width=True,
    )
    st.caption(f"Continues by itself after {pause['seconds']} seconds.")


def render_actions(code, name, state, players, store):
    """Your hand, plus your bid when it is your turn."""
    me = players.index(name)
    pause = paused(state)
    if pause:
        render_pause(state, players, pause)
        return
    render_hand(code, name, state, me, store)
    if state["status"] != "bidding" or state["bid_order"][state["bid_turn"]] != me:
        return
    round_no = state["round_sequence"][state["round_index"]]
    forbidden = view.forbidden_bid(state, me)
    with st.container(horizontal=True, horizontal_alignment="center", vertical_alignment="bottom"):
        label = f"Your bid ({round_no} card{'s' if round_no != 1 else ''})"
        bid = number_box(label, round_no, f"bid_{code}_{state['round_index']}_{name}")
        sent = st.button("Submit bid", type="primary", disabled=bid == forbidden)
    if forbidden is not None:
        st.caption(f"As dealer you can't bid {forbidden}.")
    if sent:
        try:
            store.submit_bid(code, name, bid)
            st.rerun()
        except ValueError as exc:
            st.error(str(exc))


def render_table(code, name, state, players, store):
    layout = st.radio("Layout", ["Single screen", "Split screen"], horizontal=True,
                      key="layout", label_visibility="collapsed")
    with st.container(key="mat"):
        if layout == "Split screen":
            with st.container(key="split"):
                hand_side, mat_side = st.columns(2, vertical_alignment="center")
            with hand_side:
                render_actions(code, name, state, players, store)
            with mat_side:
                render_mat(state, players, players.index(name))
        else:
            render_mat(state, players, players.index(name))
            render_actions(code, name, state, players, store)
    if not paused(state):
        render_last_trick(state)
    with st.expander("Scores and played tricks"):
        render_scores(state, players)
        for n, trick in enumerate(state["trick_history"], 1):
            st.markdown(f"Trick {n} · ★ {html.escape(trick['winner'])}")
            st.markdown(trick_html(trick), unsafe_allow_html=True)


# ---------- local (physical cards) scoring ----------
def render_local(code, name, state, players, store):
    round_no = state["round_sequence"][state["round_index"]]
    dealer = players[state["dealer_index"]]
    st.markdown(
        f"**{view.round_label(state)} · Dealer: {dealer}**"
    )
    render_scores(state, players)
    bidding = state["status"] == "manual_bidding"
    if not bidding:
        st.caption("Bids: " + " · ".join(f"{p} {state['bids'][p]}" for p in players))
    if name != players[0]:
        st.info("The host enters the scores.")
        return
    label = "bid" if bidding else "tricks"
    key = f"{label}_{code}_{state.get('game_number', 1)}_{state['round_index']}"
    with st.form(key):
        st.caption(f"Each player's {label}")
        values = number_entry(players, round_no, key)
        sent = st.form_submit_button(f"Save {'bids' if bidding else 'tricks'}", type="primary")
    if sent:
        try:
            submit = store.submit_manual_bids if bidding else store.submit_manual_tricks
            submit(code, name, values)
            st.rerun()
        except ValueError as exc:
            st.error(str(exc))
