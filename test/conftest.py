import pytest
from lib import spectrum


class FakeIo:
    """Records writes; replays a queued response for each read."""

    def __init__(self, responses=None):
        self.writes = []
        self.responses = list(responses or [])

    def set_feature(self, data):
        assert len(data) == spectrum.REPORT_SIZE
        self.writes.append(bytes(data))

    def get_feature(self):
        return self.responses.pop(0) if self.responses else bytes(spectrum.REPORT_SIZE)


@pytest.fixture
def fake_io():
    return FakeIo
