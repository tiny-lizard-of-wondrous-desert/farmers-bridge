"""Tests for local Pygame room checkpoint callbacks."""

from cardgame.local_launcher import save_checkpoint_and_activity


class FakeCheckpointStore:
    """Capture the most recent checkpoint passed to the launcher callback."""

    def __init__(self) -> None:
        self.saved_game = None

    def save_checkpoint(self, game) -> None:
        self.saved_game = game


class FakeRoomStore:
    """Capture activity updates for a local Pygame room."""

    def __init__(self) -> None:
        self.touched = None

    def touch_local_pygame_activity(self, room_code: str, host_name: str) -> None:
        self.touched = (room_code, host_name)


def test_round_checkpoint_also_refreshes_local_room_activity() -> None:
    """Round checkpoints update both recovery data and the room inactivity clock."""
    checkpoint_store = FakeCheckpointStore()
    room_store = FakeRoomStore()
    active_game = object()

    save_checkpoint_and_activity(
        checkpoint_store,
        room_store,
        "ROOM42",
        "Host",
        active_game,
    )

    assert checkpoint_store.saved_game is active_game
    assert room_store.touched == ("ROOM42", "Host")
