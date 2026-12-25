## [Unreleased]

### Fixed
- Replaced the hand's responsive `st.columns` rows with a wrapping, overlapping flex fan of native card buttons; each card keeps a usable exposed tap target, selected cards rise above neighbors, and illegal cards remain visibly disabled.
- Replaced hard-coded alert colors with Streamlit's resolved theme variables for status messages, inputs and placeholders, improving contrast when the browser switches between light and dark mode.
- Added a visible explanation when player count forces a larger minimum board width or height to prevent seats and labels from overlapping.
- Corrected the board renderer's stale reference to the removed `height_vh` variable, which could raise `NameError` before the visual board rendered.
- Made text scaling effective across the full 60–180% range and consolidated board font sizes into one tested helper; increased baseline label sizes for readability.
- Widened the independent board-width and board-height ranges, versioned the Streamlit widget keys so previous values do not mask the updated controls, and made the full visual view use one integrated felt surface.
- Increased spacing and minimum height around the hand heading so it cannot overlap the first card row.

### Added
- Host-controlled rematches within the same room: the previous game is saved to history, room players and credentials are retained, the host chooses a new round range and duplicate-maximum setting, and the room returns to an open lobby with fresh zeroed scores.
- Lobby players can leave before the next start; the host can remove players, and new players can join while the rematch lobby remains open.
- The full visual game mat now displays the actual playable hand and phase inputs on the felt surface; a compact checkmark beside the cards submits the selected play, and tapping the selected card again clears it.
- Added an adjustable hand-card-size slider alongside the other display controls, with card dimensions scaled against board/panel size and responsive defaults for desktop and mobile.
- Interactive cards now retain a playing-card face and aspect ratio instead of stretching into wide buttons; illegal cards remain visible but disabled/greyed out.
- Added a game-mat text-size slider and horizontal board scrolling for larger player counts; reduced the hand heading size and styled phase/status alerts and inputs with theme-aware foreground/background colors.
- Made the Compact/Wide device-layout override visible outside the collapsed settings panel so tablets using desktop-mode user agents can still select the touch layout.
- Kept the private hand/action panel sticky and independently scrollable on touch layouts, including tablets in landscape, with safe-area padding and scroll anchoring.
- Compact 7+ player seats into a keyboard-scrollable clockwise roster; all names, scores, bids, tricks, remaining-card counts, current plays and applicable markers remain available.
- Keep gameplay state changes inside the live-room fragment and use stable widget keys so selecting cards and submitting bids/plays does not rerun the whole page or routinely jump to the document top.

### Fixed
- Refresh local Pygame room inactivity timestamps alongside per-card/per-trick recovery checkpoints so an active local game is not treated as abandoned.
- Reset round history, bids, tricks, hands, trump and cumulative scores when opening a rematch, and restart the two-hour lobby retention timestamp.

# Farmer's Bridge Changelog

Notable changes to gameplay, scoring, interfaces and developer tooling.

## 0.2.0 — 2026-11-25 to 2026-11-xx

### Added
- Shared `workflows.py` for bid/trick collection, review and correction across interfaces.
- Separate `validate_bids()` and `validate_tricks()` engine validation methods.
- Normal game-completion state via `is_complete` and `current_round is None`.
- `Suit` enum, immutable slotted `Card` model and card-rule unit tests; Pygame card artwork is sourced from `pygame-cards`, while the engine retains its independent lightweight card model.
- Three-mode setup: in-person, local Pygame pass-and-play, and a Streamlit multi-browser online-play MVP with room PINs, private hand display, bidding, trick play, corrections, scoring and CSV export.
- CSV fields for starting/ending hand size and dense player rank.
- Automatic migration of older CSV headers while preserving existing rows.
- pytest unit/integration tests, Ruff configuration, uv project metadata and tox environments.
- Online-play scope and free-hosting architecture notes.
- CSV export from completed online games into the shared history format.

### Changed
- Bid and trick correction now asks for overall approval and then offers individual player corrections.
- Manual and Pygame interfaces use the same bid/trick workflow functions.
- Pygame shutdown is handled through a normal close signal and `finally: pygame.quit()`.
- Round schedule remains fixed at game creation; dealer rotation and scoring stay in the engine.
- Player creation now reuses an existing case-insensitive name rather than rejecting it.

### Fixed
- Game completion no longer requires catching a `RuntimeError` from `deal_round()` or `accept_round()`.
- Bids and trick totals can be checked independently immediately after their respective entry phases.
- Tied players share a rank, and the next distinct score receives the next consecutive rank.
- CSV schema updates no longer discard previously recorded game rows.

### Documentation
- Replaced the template contributing guide with development and architecture rules.
- Added setup, optional dependency, test, lint, formatting and tox instructions.
- Added `ONLINE_PLAY.md` with local setup, free-hosting guidance and the remaining production hardening steps.


## Pre-0.2.0
- Initial score calculations and round/dealer progression.
- Added player directory and CSV game history.
- Added manual score entry and local Pygame pass-and-play prototype.


## Unreleased

### Added
- Automatic room retention cleanup: unstarted lobbies expire 2 hours after creation; all other rooms expire after 14 days without game-state activity.
- Host-only discard for completed, unsaved games; discarded rooms are removed without adding rows to player history.
- A two-step join flow that verifies the room code before displaying username, color and conditional PIN fields; the landing page defaults to joining and newly created rooms default to no PIN.
- Rectangular visual game mats with independent panel-share and mat-scale controls; the logged-in player's hand is shown face-up at their seat.
- Player-table rendering through an isolated HTML component so the grouped table remains a table inside split-screen layouts.

### Added
- Streamlit player table split into four strongly separated groups: player identity; cumulative score/bid/tricks; current card/current markers; and last-trick card/LED/WON markers.
- Current-trick markers can be shown together (LEAD, TURN, WILL WIN); the last-trick markers show LED and WON without a turn marker.
- Round bid-total feedback reports overcalled, undercalled or exactly called after all bids are submitted.
- Players choose a unique room color when creating or joining a lobby. Color assignments persist in the room state and are shown in the lobby and player table; a 52-color palette covers the deck-limited player count.

- Added automatic local game checkpoints, including card-by-card Pygame recovery.
- Added optional private GitHub file backups for Streamlit SQLite and CSV persistence; no Supabase/Postgres dependency is required.
- Added automatic three-second Streamlit game-mat refresh and player win/score statistics tied to stable player IDs.
- Made online player PINs optional at room creation.
- Changed rankings to dense ranking (ties do not leave rank gaps).
- Switched Pygame card artwork to the `pygame-cards` standard 52-card set.
- Grouped developer tools in the `dev` uv dependency group and Pygame/Streamlit into `local` and `online` extras; added a pre-commit uv lock/export hook.
- Anchored project data and test imports to the project path rather than the current working directory.

- Updated the Streamlit landing flow so create/join is the first screen and disappears after joining a room.
- Added an adjustable hand/game-mat split, full-panel views, a score dialog and a continuously visible game table with round direction, bids, tricks, leader and turn.
- Added current-round direction and score-table context to the in-person and Pygame interfaces.
- Consolidated pip requirements into one all-groups `requirements.txt`; uv dependency groups remain independently selectable and tox uses those groups.
- Reworked online lobby registration so the host enters only their own username and selects the number of seats; each other player joins with their own username, and the host sees joined players versus open seats.
- Added a trick-winner popup showing the winning player and cards played.
- Formatted face cards as J, Q, K and A; sorted online hands by suit and rank.
- Added cumulative score to the bids/tricks table while retaining the current-scores dialog.
- Added visual/layout proposals for the next table iteration to the README.

- Added physical-card score entry and local Pygame pass-and-play as game types in the same Streamlit lobby used for online play. Local lobbies let the host add players on the shared computer, retain player IDs/colors, and start with two or more players.
- Added resumable Pygame launcher for local lobby games; a window close preserves the local checkpoint and completed games are saved to the shared CSV history.
- Added SQLite-backed bid/trick review and scoring phases for the physical-card score-entry lobby.
- Restored reconnect, descriptive player colors with legacy-color compatibility, mobile Hand/Game Mat checkboxes, and staged card selection (select, optional clear/swap, Submit card).
- Aligned uv setup with `uv sync --all-extras`: `dev` remains a dependency group; `local` and `online` are optional project extras. The single `requirements.txt` export includes dev tools and all extras.


### Fixed and aligned with the updated release checklist
- Restored descriptive player color names while retaining compatibility with rooms saved using legacy color labels.
- Restored reconnect to active rooms using the existing room code and player authentication; reconnection does not add a second player record to the room.
- Removed the extra explicit rerun after selecting a card to reduce unwanted scrolling to the top of the page.
- Restored mobile Hand and Game Mat checkboxes (either or both panels can be displayed), staged card selection with clear/swap and Submit card, and visible disabled illegal cards.
- Added local physical-card score entry and local Pygame pass-and-play choices to the same initial **Create a lobby** workflow as online games. The host adds local players and starts with at least two players.
- Added host-reviewed manual bid/trick phases for physical-card score-entry games and a resumable Pygame launcher for local pass-and-play.
- Updated `uv` configuration to use the `dev` dependency group and `local`/`online` optional extras, with one combined `requirements.txt` export.

- Mobile online view now defaults to showing the player's hand and game mat together.
- Improved dark-theme contrast for compact suit symbols, card buttons and played-card displays.
- Added a larger ordered current-trick card display beside the trump card and a collapsed per-round history grouped by trick.
- Added an optional online visual board showing the trump card centrally, players around a square felt-style mat, public bid/trick/card counts, and current played cards. Opponents' private card faces are never exposed.
- Reordered default player-color choices for greater visual separation while preserving saved color names and legacy color-index mappings.

## Unreleased — Streamlit layout and reconnect refinements

### Added / changed
- Added full-width Visual game mat, split hand + visual mat, and split hand + original table layouts. The selected layout persists between rounds.
- Added a configurable visual-board width slider and displayed cumulative scores beside player names on the board.
- In full-board mode, the logged-in player's private hand and bid/card/trick controls appear inside the same felt mat surface. The inline checkmark submits a selected card.
- Reconnect now lists unfinished rooms, restricts player selection to the room's existing roster, and prompts for a PIN only when enabled. Authenticating as the original host restores host permissions.
- Dealer bidding now displays the exact prohibited bid when applicable, or explains that any legal bid is allowed.
- Player and score tables now size to their content and scroll horizontally only when needed. Current black-suit cards use a high-contrast badge in light and dark themes.
