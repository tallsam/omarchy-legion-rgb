import pytest
from lib import layout, spectrum
from conftest import FakeIo


def make_device(responses=None):
    events = []
    def sleep_func(secs):
        events.append(("sleep", secs))
    dev = spectrum.Device(FakeIo(responses, events=events), sleep=sleep_func)
    return dev, events


def test_select_profile_writes_0xc8_then_sleeps_200ms():
    dev, events = make_device()
    dev.select_profile(7)
    assert dev.io.writes[0][:5] == bytes([0x07, 0xC8, 0xC0, 0x03, 7])
    # Verify ordering: write first, then sleep
    assert events == [("write", dev.io.writes[0]), ("sleep", 0.2)]


def test_select_profile_rejects_out_of_range_profile():
    dev, _ = make_device()
    with pytest.raises(ValueError, match="profile"):
        dev.select_profile(0)
    with pytest.raises(ValueError, match="profile"):
        dev.select_profile(8)


def test_write_effects_selects_the_profile_before_writing():
    dev, events = make_device()
    eff = spectrum.build_effect(1, spectrum.EFFECTS["static"], [(1, 2, 3)], [0x0001])
    dev.write_effects(7, [eff])
    # Verify write order: 0xC8 (OP_PROFILE_CHANGE) → sleep 0.2 → 0xCB (OP_EFFECT_CHANGE)
    assert len(events) == 3
    assert events[0][0] == "write" and events[0][1][1] == spectrum.OP_PROFILE_CHANGE
    assert events[1] == ("sleep", 0.2)
    assert events[2][0] == "write" and events[2][1][1] == spectrum.OP_EFFECT_CHANGE
    assert events[2][1][4] == 7


def test_write_effects_refuses_a_profile_outside_1_to_7():
    dev, _ = make_device()
    eff = spectrum.build_effect(1, spectrum.EFFECTS["static"], [(1, 2, 3)], [0x0001])
    with pytest.raises(ValueError, match="profile"):
        dev.write_effects(9, [eff])


def test_set_brightness_clamps_to_0_9():
    dev, _ = make_device()
    dev.set_brightness(42)
    assert dev.io.writes[0][4] == 9
    dev.set_brightness(-3)
    assert dev.io.writes[1][4] == 0


def test_read_effect_returns_the_device_response():
    raw = open("docs/superpowers/specs/fixture-effect-readback.bin", "rb").read()
    dev, _ = make_device([raw])
    assert spectrum.parse_keycodes(dev.read_effect())[0] == 0x0001


def test_current_profile_reads_byte_4_of_the_0xca_response():
    resp = bytes([0x07, 0xCA, 0x01, 0x00, 3]) + bytes(spectrum.REPORT_SIZE - 5)
    dev, _ = make_device([resp])
    assert dev.current_profile() == 3


def test_device_identity_constants_match_the_target_hardware():
    assert layout.VENDOR_ID == 0x048D
    assert layout.PRODUCT_ID == 0xC988
