import pytest
from lib import spectrum


class FakeIo:
    """Records writes and events; replays a queued response for each read."""

    def __init__(self, responses=None, events=None):
        self.writes = []  # Kept for backward compatibility (Task 7)
        self.responses = list(responses or [])
        self.events = events if events is not None else []

    def set_feature(self, data):
        assert len(data) == spectrum.REPORT_SIZE
        data_bytes = bytes(data)
        self.writes.append(data_bytes)
        self.events.append(("write", data_bytes))

    def get_feature(self):
        return self.responses.pop(0) if self.responses else bytes(spectrum.REPORT_SIZE)


@pytest.fixture
def fake_io():
    return FakeIo
