# Farmer's Bridge

A Python implementation of Farmer's Bridge with a shared game engine and three intended gameplay modes.


## To-dos for "Ready"

### First considerations fixes

- [x] Colors show descriptive names, not only hex codes (for example, Crimson Red, Seafoam and Cobalt Blue).
- [x] Mobile defaults to showing both panels, with **Your hand** checked by default and separate Hand and Game Mat checkboxes; players can select either or both.
- [x] Card selection displays the rank and suit clearly in the card face.
- [x] Selecting a card stages it; players can change or clear the selection before pressing **Submit card**.
- [x] Cards that cannot legally be played remain visible but greyed out and disabled.

### Next

- [x] Highlight the current player independently of the leader: next bidder during bidding, next player during card play.
- [x] Reconnect to an in-progress game after a browser/device interruption. A player selects **Reconnect to a game**, enters the room code and their existing username/PIN, and resumes the existing session without becoming a duplicate player. Local shared-computer games can be re-opened by the host on the same computer.


### Possible considerations (reviewed)

The player table remains the detailed default, and online players can now switch the game mat to a second **Visual board** view. The board places the trump card in the center, seats players clockwise around a felt-style square, shows each player's bid/tricks and remaining-card backs, and places face-up cards near the player who played them. The logged-in player's own hand remains in the private Hand panel; opponents' card faces are never rendered.

The visual board is a moderate-complexity presentation layer because it reuses the existing room state and does not change dealing, turn order, legal-play checks or scoring. It is most readable with two to eight players; the existing Player table remains preferable for larger groups and narrow devices. The board adds a more intuitive spatial view but uses more screen space and may need further visual tuning after real-device testing.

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
- Online rooms persist each state transition in SQLite. Players reconnect with their room code, username and (if enabled) PIN.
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
