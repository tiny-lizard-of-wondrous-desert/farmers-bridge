# Online play and free hosting

## Current online mode

`streamlit_app.py` is a playable multi-browser MVP backed by `cardgame/online.py`:

- Create a room and optionally generate a private PIN for each named player.
- Each player connects from a separate browser using the room code, their name and PIN.
- The host starts the game; bidding starts left of the dealer and the dealer bids last.
- Each player sees only their own hand. The server-side room state contains all hands, but the UI only renders the connected player's hand.
- The app enforces turn order and follow-suit, calculates trick winners, and displays trump, bids, trick totals, played cards and scores. Players can choose a full-width visual game mat, a split hand + visual mat layout, or a split hand + original player-table layout. The mat supports landscape/portrait aspect ratios and a scale slider; split hand + mat mode also has a panel-share slider, and both controls apply together. The logged-in player's hand is rendered at their seat on the felt; opponents' card faces remain hidden. The chosen layout persists between rounds.
- There is a bid-review phase in which the host reviews and can correct any player's bid before confirming the round.
- There is a trick-review phase in which the host can correct trick totals; totals must still equal the number of tricks in the round.
- At game completion, the host can save the game into the same `data/game_history.csv` format used by the local modes.

The app uses SQLite transactions (Python standard library) for live room state and CSV for player identities and game history. Streamlit fragments refresh the shared game view every three seconds. The SQLite room database records every bid, correction, card play and scoring transition. The landing page defaults to **Join a lobby**: players verify a room code before the username, available color and conditional PIN form appears. New rooms default to PIN protection off. The **Reconnect to a game** screen lists unfinished rooms, then restricts the player selector to names already in the selected room and requests a PIN only when enabled. Selecting the original host's name restores host permissions. A player can reconnect after a browser refresh or server restart if the data directory is restored.

Room retention is automatic: a room still in the `lobby` state is deleted two hours after its creation. Any room in another state is deleted after fourteen days without a game-state change. Room mutations (joining, starting, bidding, corrections, card plays and scoring) refresh the inactivity timestamp. Local Pygame also refreshes its room activity timestamp whenever its checkpoint is saved after a card or trick. The Create a lobby screen displays this policy. After a game completes, the host can either save it to player history or discard the unsaved room; discarding does not add CSV history rows and cannot be undone.

For a public Streamlit deployment, the app can back up its SQLite and CSV files to a **separate private GitHub repository**. This is an optional durable storage adapter implemented with Python's standard library; it does not require Supabase, Postgres or another Python package. A backup is committed after each room-state mutation and after player/history CSV changes. The private repository must be created separately and must not be the public source-code repository.

## Free deployment

A low-dependency deployment is:

- **Streamlit Community Cloud** for hosting the Streamlit application.
- **SQLite + CSV** for the app's local data format.
- **A separate private GitHub repository** as the optional durable backup target.

Streamlit Community Cloud supports free app deployment. <https://docs.streamlit.io/deploy/streamlit-community-cloud>. Its app filesystem should not be treated as durable storage: without an external backup, room state and CSV files may disappear after a restart or redeploy. The private backup adapter restores data on startup and uploads a fresh snapshot after every room mutation and CSV update. This is crash/restart recovery, not a high-availability multi-region database: it depends on GitHub availability, API limits, and a single active app instance. For larger traffic or simultaneous multi-instance hosting, use a transactional managed database instead.

## Deploy the Streamlit app for free

1. Push this project to a GitHub repository.
2. Create a Streamlit Community Cloud account and deploy `streamlit_app.py` from that repository.
3. Community Cloud reads `requirements.txt`, which includes Streamlit.
4. For persistent shared rooms, create a separate **private** GitHub repository for backups and configure the Streamlit secrets below before inviting players.

Streamlit documents the free Community Cloud deployment flow here: <https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy>.

## Run locally

```bash
uv sync --no-default-groups --extra online
uv run --no-sync streamlit run streamlit_app.py
```

For local backup testing, set `FARMERS_BRIDGE_BACKUP_REPO`, `FARMERS_BRIDGE_BACKUP_TOKEN`
and optionally `FARMERS_BRIDGE_BACKUP_BRANCH` as environment variables. The same adapter works
locally and on Streamlit.

Open the displayed local URL in separate browser windows/devices. Create an online room, optionally share each player's PIN privately, and connect each player. The first listed player is the host.

## Local game modes through the same lobby

The Streamlit **Create a lobby** screen also supports two shared-computer game types:

- **Physical cards with score entry:** the host adds each player in the lobby, starts once at least two are present, then records and reviews every player's bids and trick totals. The app does not deal cards, choose trump or determine trick winners in this mode.
- **Pygame pass-and-play:** the host adds players in the same lobby, then the app launches a separate Pygame window on the computer running Streamlit. Players pass that computer to enter bids and play their hands. Install both the `online` and `local` extras (`uv sync --no-default-groups --extra online --extra local`).

Pygame must run on the same machine as the Streamlit server for this workflow. It is intended for a locally hosted app, not Streamlit Community Cloud: a Pygame window launched by a cloud server would appear on that server, not on a remote player's computer. The original console mode in `main.py` remains available independently.


## Recovery behaviour

- **In person:** local JSON checkpoint after every completed round. Resume from the last completed round after restarting the program.
- **Pygame:** local JSON checkpoint after every card play and trick. It restores hands, bids, trick leader and a partially played trick.
- **Online:** SQLite transaction after every state change. Reconnect with the same room code and username/PIN. With private backup configured, the database and CSVs are restored after a Streamlit restart/redeploy.
- If the process stops during manual bid/trick entry, that unfinished input phase must be re-entered; the last completed round remains saved.

The GitHub backup is intended for one running Streamlit app instance and small game-night datasets. It is not a high-availability database: it depends on GitHub availability, API limits and a single active app instance. Add stronger authentication, host handoff, rate limits and concurrency tests before exposing the app widely.

## Privacy note

The app's rendering layer only displays the connected player's hand, but the SQLite-backed prototype is not a security boundary against a malicious host or a compromised app server. Do not use real-money stakes or sensitive account data with this prototype.


## Lobby joining

Online rooms are open-ended: the host creates the room with their own username, and each
other player joins with the room code and their own username. If PINs are enabled, each
joining player chooses their own PIN. The host can start once at least two players have
joined; there is no fixed seat count. Local rooms use the same lobby state and let the
host add each player on the shared computer. Use pseudonymous usernames rather than real names.


## Starting another game in the same room

When a game is complete, the host can open another game without creating a new room.
The previous result is saved to the shared player history first (automatically when
necessary). The host chooses the next game's starting hand size, maximum hand size and
whether the maximum is played twice. The room then returns to its lobby with the same
room code, player IDs, colors and PIN credentials, but with scores, bids, tricks, cards
and round history reset. The two-hour lobby-retention timer starts again.

Players remain in the lobby by default. Online players may leave before the host starts;
the host may remove a player, and additional players may join through the normal Join a
lobby flow. Once the host starts, the regular game-start and turn rules apply.

In full Visual game mat mode, the board, interactive hand, and phase controls share one
continuous felt surface. The cards displayed there are the actual playable hand; there is
no separate inert copy. Players select a card from that hand and use the compact checkmark
button beside the cards to submit it. Selecting the chosen card again clears the selection.
Bidding, bid review, and host trick-review controls are displayed on the same mat beneath
the hand. Split-screen layouts retain their dedicated hand panel.


### Visual game-mat hand sizing and readability

In full Visual game mat mode, the hand heading is intentionally compact. The **Your hand card size** slider appears directly below the board and scales the card dimensions relative to the selected mat size; mobile uses a smaller default card width while retaining the same adjustment control. Selectable cards keep a playing-card aspect ratio and a small checkmark confirms the selected card. Cards that cannot legally be played remain visible but disabled. Status alerts and input controls inside the felt use Streamlit theme colors for readable light/dark-mode contrast. The **Game mat text size** slider scales seat/center labels; boards with more than eight players can scroll horizontally to avoid hiding seat information.
