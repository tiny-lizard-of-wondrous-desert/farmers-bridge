# Farmer's Bridge

A Python implementation of Farmer's Bridge with a shared game engine and three intended gameplay modes.



### Possible considerations (reviewed)

Online players can choose among three layouts: **Visual game mat** (full-width board with the logged-in player's face-up hand shown at their seat on the felt), **Split screen: hand + game mat** (private hand beside the visual board), and **Split screen: hand + table** (private hand beside the original detailed player table). The visual mat places trump in the center, seats players clockwise, shows each player's current score, bid/tricks and remaining-card backs, and places face-up cards near the player who played them. Only the logged-in player's own hand is rendered to that player; opponents' private card faces are never rendered. The mat supports adjustable width and rectangular aspect ratios. In split hand + game mat mode, the panel-share slider and mat-size slider work together: the first changes the hand/game panel widths, and the second scales the mat within its available panel. The selected layout remains selected between rounds.

The visual board is a presentation layer over the existing room state and does not change dealing, turn order, legal-play checks or scoring. It is most readable with two to eight players; the original Player table remains preferable for larger groups. On mobile, split layouts stack vertically and the player's hand remains visible. Reconnect lists unfinished rooms, then asks the returning player to choose an existing username from that room and enter a PIN only when that player's PIN is enabled. Reconnecting as the original host restores host controls. Selecting a card stages it without an extra full-page rerun; the player can change or clear the selection before submitting.

A collapsed **All cards played this round** history now groups cards chronologically by trick, showing play order, leader and winner. This makes previously played cards easier to review without keeping a long list permanently open. The trade-off is an additional expander when players want to inspect prior tricks.

## Project layout

- `cardgame/models.py`: `Suit` enum, `Card`, `Player`, legal plays and trick winner. The game engine keeps its own lightweight domain-card model; Pygame artwork comes from the `pygame-cards` standard 52-card set.
- `cardgame/engine.py`: round schedule, dealer rotation, bid/trick validation, dealing, scoring and rankings.
- `cardgame/workflows.py`: shared bid/trick collection and correction workflows.
- `cardgame/interfaces/manual.py`: in-person mode; players use physical cards and enter totals.
- `cardgame/interfaces/pygame_ui.py`: local pass-and-play card interface.
- `cardgame/local_launcher.py`: launches or resumes Pygame games created from the shared Streamlit lobby.
- `cardgame/storage.py`: player directory, game-history CSV persistence and local recovery checkpoints.
- `cardgame/backup.py`: optional standard-library backup/restore to a separate private GitHub repository.
- `streamlit_app.py` and `cardgame/online.py`: cross-session room, private hands, bidding, card play, trick calculation and scoring using a shared SQLite room store.
- `tests/`: unit, component integration and full-game integration tests.

## Requirements and setup

Python 3.11–3.13. Install [uv](https://docs.astral.sh/uv/), then from the project directory:

```powershell
uv lock
uv sync --no-default-groups                         # console score-entry mode; standard library only
uv sync --no-default-groups --extra local           # Pygame pass-and-play
uv sync --no-default-groups --extra online          # Streamlit lobby and online play
uv sync --no-default-groups --extra local --extra online  # Streamlit lobby launching local Pygame
uv sync --group dev                                 # tests, coverage, Ruff, tox and pre-commit
uv sync --all-extras                                # release-check: dev tools + both runtime extras
```

The base engine uses only the Python standard library. `dev` is a uv dependency group;
`local` (Pygame and pygame-cards) and `online` (Streamlit) are optional project extras.
The default uv group is `dev`, so `uv run pytest` and `uv run ruff check .` use the
project's development tools. `requirements.txt` is one generated pip export containing
the dev group and every optional runtime extra. Normal use can select only the needed
extras with `uv sync --no-default-groups --extra ...`.

Run the console in-person game after the base environment is synced:

```bash
uv run --no-sync python main.py
```

The Streamlit app now uses one shared **Create a lobby** flow for three game types:

- **Online:** each player joins from their own device/browser.
- **Local — physical cards with score entry:** the host adds everyone in the lobby, then enters bids and trick totals; the app does not deal or determine trump.
- **Local — pass-and-play:** the host adds everyone in the same lobby, then starts a separate Pygame window on the computer running Streamlit. Players pass that computer to play privately.

Run the Streamlit lobby locally with:

```bash
uv sync --no-default-groups --extra online
uv run --no-sync streamlit run streamlit_app.py
```

To enable the local Pygame option from that same lobby, install both extras:

```bash
uv sync --no-default-groups --extra online --extra local
```

The Pygame window is launched on the machine running the Streamlit process. It is for a
locally hosted Streamlit app, not Streamlit Community Cloud; on a remote host the window
would open on the server rather than on a player's device. The original console entry
point (`main.py`) remains available for all local workflows.

## Tests, lint and formatting

```bash
uv run pytest
uv run pytest --cov=cardgame --cov-report=term-missing
uv run ruff check .
uv run ruff format --check .
uv run ruff format .
uv run tox
uv run pre-commit install
```

`tox` delegates dependency selection to uv: `dev` runs tests and Ruff, `local`
adds the Pygame extra, and `online` adds the Streamlit extra. `uv.lock` pins the
selected development group and extras. A pre-commit hook runs `uv lock` and exports
the dev group plus every optional extra into the single `requirements.txt` before
each commit, then stages the updated lock and export. Install it once with
`uv run pre-commit install`.

## Gameplay modes

1. **Physical cards / score entry:** players use a physical deck. The program records bids and each player's total tricks; it does not deal cards or determine trump. This is available through the console interface and through the local score-entry choice in the shared Streamlit lobby.
2. **Pygame pass-and-play:** the program deals cards, reveals trump, enforces follow-suit and calculates trick winners. It is available from the console entry point or from the local pass-and-play choice in the Streamlit lobby; the latter launches a separate Pygame window on the host computer.
3. **Online web:** `streamlit_app.py` supports room creation, optional player PINs, separate browser sessions, private hands, bidding, legal card play, trick calculation, a live-refreshing game mat and scores. It uses standard-library SQLite and CSV; see [ONLINE_PLAY.md](ONLINE_PLAY.md) for durable hosting.

## Rules implemented

- Bidding starts left of dealer; dealer bids last and cannot make the total bids equal the number of tricks.
- The first lead is left of dealer; subsequent tricks are led by the previous trick winner.
- Players must follow suit if possible, otherwise may play any card.
- Highest trump wins if any trump is played; otherwise highest card of the led suit wins.
- Rank order is 2–10, J, Q, K, A.
- A standard 52-card deck is shuffled each round; one remaining card is turned up as trump in Pygame mode.
- The round schedule is generated once at game creation.
- Rankings use dense ranking: ties share a rank and the next distinct score increments by one (e.g. [1, 1, 2, 3] and [1, 2, 2, 3, 4]).

## Data

`data/players.csv` stores stable player IDs and usernames. `data/game_history.csv` stores one row per player per game, including date/number, hand-size range, round count, bids, tricks, final score, dense rank and winner flag. Older CSV headers are migrated without discarding rows. These files, SQLite databases and recovery checkpoints are ignored by Git; keep usernames pseudonymous and never commit real player data.

## Documentation

See [CONTRIBUTING.md](CONTRIBUTING.md), [CHANGELOG.md](CHANGELOG.md), and [ONLINE_PLAY.md](ONLINE_PLAY.md).


## Recovery and cloud persistence

- In-person games automatically checkpoint after each completed round.
- Pygame games checkpoint after every card play and trick, so the current hand and partial trick can be restored.
- Online rooms persist each state transition in SQLite. Players reconnect by selecting an unfinished room, choosing an existing player name in that room and entering the PIN only if enabled; reconnecting as the original host restores host controls.
- For Streamlit hosting, configure the optional private GitHub backup in `ONLINE_PLAY.md`. It snapshots the SQLite room database and player/history CSV files after changes. This uses Python's standard library; no Postgres or Supabase dependency is required.

### Lobby modes, usernames and player count

The same Streamlit landing flow creates an online room or a local room. For local rooms,
the host adds the other players on the shared computer; the room is still stored in the
same SQLite format. Physical-card score-entry rooms do not deal cards. Local Pygame rooms
launch a separate pass-and-play window on the Streamlit host computer. Online rooms remain
joinable from separate devices. All modes require at least two players and use the open
lobby until the host starts. Usernames are normalized to letters, numbers, spaces, and
common punctuation/emoticon symbols (for example `:)` and `<3`) before being saved.
In the online hand panel, card faces are shown when the panel has enough width; compact
rank/suit notation is used in narrow split-screen layouts.

### Current Streamlit layout updates
- Added three persistent game layouts: full-width Visual game mat, split hand + visual game mat, and split hand + original player table.
- Added a configurable visual-board maximum width (420–1400 px); the board scales down to fit its available panel.
- In full-board mode, the viewer's playable private hand and bid/card/trick controls render inside the same felt game-mat surface. The hand is interactive there; a compact checkmark beside the cards submits the selected card.
- Added each player's cumulative score beside their name on the visual board.
- Dealer bid UI now states the exact forbidden bid or confirms that any legal bid is allowed.
- Reconnect lists unfinished rooms and restricts the player selector to names already in that room; PIN entry is shown only when required. Reconnecting as the first (host) player restores host privileges.
- Player tables render as HTML tables in an isolated component frame, preserving the grouped table layout inside narrow split-screen columns; content-width columns and horizontal scrolling are retained.
- Black-suit current cards use a high-contrast dark badge for both light and dark themes.
- The landing page defaults to **Join a lobby**. Joining first verifies the room code, then asks for a username and available color, and shows a PIN field only when the room requires one. PIN protection defaults to off when creating a lobby.
- Unstarted lobby rooms are automatically removed 2 hours after creation. Any room that has started is removed after 14 days without a game-state change. The Create a lobby screen explains this policy.
- Hosts can discard an unsaved completed game instead of adding it to player history; discarding removes the completed room and cannot be undone.
- Selecting a card no longer calls an additional explicit rerun, reducing the page-scroll jump when staging a card.
- Completed online, physical-card and Pygame games can be followed by another game in the same room. The host chooses the new start/max hand size and whether to duplicate the maximum; the previous game is saved first, room players and credentials are retained, scores and round state reset, and the lobby reopens for players to join or leave before the next start.
- In full Visual game mat mode, the viewer's actual playable hand is displayed on the felt surface, with bid and trick-review controls on that same mat. A small checkmark beside the cards submits the selected card; selecting it again clears the selection. Split-screen visual mode keeps the hand in its adjacent hand panel.
