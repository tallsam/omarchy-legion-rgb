import pytest
from lib import layout, spectrum


def test_request_is_always_960_bytes_with_correct_header():
    pkt = spectrum.request(spectrum.OP_BRIGHTNESS, bytes([9]))
    assert len(pkt) == spectrum.REPORT_SIZE
    assert pkt[:4] == bytes([0x07, 0xCE, 0xC0, 0x03])
    assert pkt[4] == 9
    assert pkt[5:] == bytes(spectrum.REPORT_SIZE - 5)


def test_build_effect_layout_static_one_colour():
    eff = spectrum.build_effect(1, spectrum.EFFECTS["static"], [(255, 0, 0)], [0x0001, 0x0002])
    assert eff[0] == 1                                   # effect number
    assert eff[1:14] == bytes([0x06, 0x01, 11, 0x02, 0, 0x03, 0, 0x04, 0, 0x05, 0x02, 0x06, 0x00])
    assert eff[14] == 1                                  # colour count
    assert eff[15:18] == bytes([255, 0, 0])
    assert eff[18] == 2                                  # keycode count
    assert eff[19:23] == bytes([0x01, 0x00, 0x02, 0x00])  # little-endian u16


def test_build_effect_uses_colour_mode_1_when_no_colours():
    eff = spectrum.build_effect(1, spectrum.EFFECTS["ripple"], [], [0x0001])
    assert eff[10] == 0x05 and eff[11] == 0x01


def test_build_effect_rejects_unverified_keycodes():
    with pytest.raises(layout.UnknownKeycodeError):
        spectrum.build_effect(1, spectrum.EFFECTS["static"], [(1, 2, 3)], [0x05DD])


def test_build_effect_packet_prefixes_profile_and_fits_report():
    eff = spectrum.build_effect(1, spectrum.EFFECTS["static"], [(1, 2, 3)], layout.ALL_KEYS)
    pkt = spectrum.build_effect_packet(7, [eff])
    assert len(pkt) == spectrum.REPORT_SIZE
    assert pkt[:4] == bytes([0x07, 0xCB, 0xC0, 0x03])
    assert pkt[4:7] == bytes([7, 0x01, 0x01])


def test_build_effect_packet_raises_when_too_large_to_fit():
    eff = spectrum.build_effect(1, spectrum.EFFECTS["static"], [(1, 2, 3)], layout.ALL_KEYS)
    with pytest.raises(ValueError, match="exceeds"):
        spectrum.build_effect_packet(7, [eff] * 8)


def test_request_raises_when_payload_exceeds_report_size():
    oversized_payload = bytes(960)  # Payload alone is already 960 bytes
    with pytest.raises(ValueError, match="exceeds"):
        spectrum.request(spectrum.OP_BRIGHTNESS, oversized_payload)


def test_parse_keycodes_reads_the_captured_device_response():
    raw = open("docs/superpowers/specs/fixture-effect-readback.bin", "rb").read()
    codes = spectrum.parse_keycodes(raw)
    assert len(codes) == 101
    assert codes[0] == 0x0001
