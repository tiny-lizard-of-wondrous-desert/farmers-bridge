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
.fb-seats{display:grid;grid-template-columns:repeat(auto-fit,minmax(92px,1fr));gap:5px}
.fb-seat{border:2px solid;border-radius:10px;padding:4px;text-align:center;font-size:.85rem;
 line-height:1.35;background:#092c21;overflow-wrap:anywhere}
.fb-turn{background:#f4e7bd;color:#211a08}
.fb-card{display:inline-flex;flex-direction:column;justify-content:center;align-items:center;
 width:42px;height:56px;margin:2px;border-radius:6px;background:#fff;color:#111;
 border:1px solid #888;font:800 17px/1.15 Arial,sans-serif;overflow:hidden}
.fb-red{color:#c0171f}
[class*="st-key-card_"] button{width:clamp(44px,12vw,68px);height:clamp(64px,17vw,96px);padding:0;
 background:#fff!important;border:2px solid #888;color:#111!important}
[class*="st-key-card_Hearts"] button,[class*="st-key-card_Diamonds"] button{color:#c0171f!important}
[class*="st-key-card_"] button p{font:800 clamp(17px,4.6vw,24px)/1.15 Arial,sans-serif;color:inherit}
[class*="_sel"] button{background:#ffe27a!important;border:3px solid #e0a100;transform:translateY(-6px)}
[class*="st-key-card_"] button:disabled{background:#aab3ae!important;opacity:.55}
.st-key-split [data-testid="stHorizontalBlock"]{flex-wrap:nowrap;gap:.4rem}
.st-key-split [data-testid="stColumn"]{min-width:0!important}
</style>"""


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
        st.markdown("".join(card_html(c.suit.value, c.rank) for c in hand), unsafe_allow_html=True)
        return
    allowed = view.playable(state, hand)
    key = f"pick_{code}_{state['round_index']}_{index}"
    picked = st.session_state.get(key)
    with st.container(horizontal=True, gap="small"):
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
def number_entry(players, round_no, key, values=None):
    """Small +/- boxes in a wrapping row, one per player."""
    with st.container(horizontal=True, gap="small"):
        return {
            p: int(st.number_input(
                p, 0, round_no, int((values or {}).get(p, 0)), key=f"{key}_{p}", width=140
            ))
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
def render_mat(state, players):
    """Round banner, trump and one seat per player."""
    active = (
        state["bid_order"][state["bid_turn"]] if state["status"] == "bidding" else state["current_turn"]
    )
    history, plays = state["trick_history"], state["trick_plays"]
    shown = plays or (history[-1]["plays"] if history else [])
    by_player = {p["player_index"]: p for p in shown}
    winning = view.current_winner(state)
    seats = (
        f'<div style="grid-column:1/-1;text-align:center"><b>{view.round_label(state)}</b>'
        f" &nbsp; Trump {card_html(*state['trump_card'])}</div>"
    )
    for i, p in enumerate(players):
        play = by_player.get(i)
        seats += (
            f'<div class="fb-seat{" fb-turn" if i == active else ""}" '
            f'style="border-color:{player_color_hex(state["players"][i].get("color"))}">'
            f"<b>{html.escape(p)}</b>{' Ⓓ' if i == state['dealer_index'] else ''}<br>"
            f"Score {state['scores'].get(p, 0)}<br>"
            f"Bid {state['bids'].get(p, '–')} · Won {state['tricks'].get(p, 0)}<br>"
            f"{card_html(play['suit'], play['rank']) if play else ''}"
            f"{'<br>winning' if i == winning else ''}</div>"
        )
    st.markdown(f'<div class="fb-seats">{seats}</div>', unsafe_allow_html=True)
    if history and not plays:
        st.caption(f"Cards shown are the last trick, won by {history[-1]['winner']}.")
    last = state.get("last_trick")
    if last and not history and not plays:
        st.markdown(
            f"Last round's final trick, won by {html.escape(last['winner'])}: {trick_html(last)}",
            unsafe_allow_html=True,
        )
    if state["status"] != "bidding":
        st.caption(view.call_summary(state))
    st.markdown(f"**Turn: {html.escape(players[active])}**")


def trick_html(trick):
    return " ".join(
        f"{html.escape(p['player'])} {card_html(p['suit'], p['rank'])}" for p in trick["plays"]
    )


def render_actions(code, name, state, players, store):
    """Your hand, plus your bid when it is your turn."""
    me = players.index(name)
    render_hand(code, name, state, me, store)
    if state["status"] != "bidding" or state["bid_order"][state["bid_turn"]] != me:
        return
    round_no = state["round_sequence"][state["round_index"]]
    st.caption(view.round_label(state))
    bid = number_entry([name], round_no, f"bid_{code}_{state['round_index']}")[name]
    forbidden = view.forbidden_bid(state, me)
    if forbidden is not None:
        st.caption(f"As dealer you can't bid {forbidden}.")
    if st.button("Submit bid", type="primary", disabled=bid == forbidden):
        try:
            store.submit_bid(code, name, bid)
            st.rerun()
        except ValueError as exc:
            st.error(str(exc))


def render_table(code, name, state, players, store):
    layout = st.radio("Layout", ["Single screen", "Split screen"], horizontal=True,
                      key="layout", label_visibility="collapsed")
    if layout == "Split screen":
        with st.container(key="split"):
            hand_side, mat_side = st.columns(2)
        with hand_side:
            render_actions(code, name, state, players, store)
        with mat_side:
            render_mat(state, players)
    else:
        render_mat(state, players)
        render_actions(code, name, state, players, store)
    with st.expander("Scores and played tricks"):
        render_scores(state, players)
        for n, trick in enumerate(state["trick_history"], 1):
            st.markdown(
                f"Trick {n}, {html.escape(trick['winner'])} won: {trick_html(trick)}",
                unsafe_allow_html=True,
            )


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
