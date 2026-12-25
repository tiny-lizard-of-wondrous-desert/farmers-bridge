"""Launch or resume a local Pygame game created from the Streamlit lobby."""

from __future__ import annotations

import argparse
import sys
from functools import partial
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from .engine import Game  # noqa: E402
from .online import OnlineRoomStore  # noqa: E402
from .storage import CSVStore  # noqa: E402


def save_checkpoint_and_activity(
    data_store: CSVStore,
    room_store: OnlineRoomStore,
    room_code: str,
    host_name: str,
    active_game: Game,
) -> None:
    """Persist a Pygame checkpoint and refresh its room's inactivity timestamp."""
    data_store.save_checkpoint(active_game)
    room_store.touch_local_pygame_activity(room_code, host_name)


def main() -> int:
    """Load the saved local game, launch Pygame, and persist its final state."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--room-code", required=True)
    parser.add_argument("--host-name", required=True)
    args = parser.parse_args()

    data_store = CSVStore()
    game = data_store.load_checkpoint()
    if game is None:
        print("No saved local game was found to launch or resume.", file=sys.stderr)
        return 2

    try:
        from .interfaces.pygame_ui import PygameTable
    except ImportError as exc:
        print(str(exc), file=sys.stderr)
        return 3

    room_store = OnlineRoomStore()

    checkpoint_callback = partial(
        save_checkpoint_and_activity,
        data_store,
        room_store,
        args.room_code,
        args.host_name,
    )
    completed = PygameTable(game, on_round_complete=checkpoint_callback).run()
    if completed:
        room_store.complete_local_pygame(args.room_code, args.host_name, game)
        data_store.clear_checkpoint()
        print("Game completed and saved to player history.")
    else:
        data_store.save_checkpoint(game)
        print("Game paused. Reopen the local lobby to resume the saved game.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
