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


def test_animated_effects_covers_everything_except_static():
    assert set(spectrum.EFFECTS) - set(spectrum.ANIMATED_EFFECTS) == {"static"}


def test_effect_params_passes_through_speed_for_speed_effects():
    # Non-directional speed effects get the configured speed verbatim.
    # Covers every speed-using effect that is not direction-compensated.
    # An earlier rewrite of this test silently narrowed it from nine names
    # to four, dropping screw-rainbow, color-change and type with no
    # replacement anywhere in the suite.
    for name in ("ripple", "rain", "color-pulse", "smooth",
                 "screw-rainbow", "color-change", "type"):
        assert spectrum.effect_params(name, 2)["speed"] == 2, name


def test_effect_params_compensates_horizontal_waves_for_the_longer_axis():
    # A horizontal wave crosses 20 columns against a vertical wave's 8 rows,
    # so at the same setting it reads as sluggish. It gets one step of the
    # 0-4 scale back; higher is faster.
    for name in ("color-wave", "rainbow-wave"):
        params = spectrum.effect_params(name, 2)
        assert params["direction"] in (spectrum.DIRECTION_LEFT, spectrum.DIRECTION_RIGHT)
        assert params["speed"] == 3


def test_effect_params_never_exceeds_the_speed_ceiling():
    assert spectrum.effect_params("color-wave", spectrum.MAX_SPEED)["speed"] == spectrum.MAX_SPEED


def test_effect_params_zeroes_speed_for_non_speed_effects():
    for name in ("audio-bounce", "audio-ripple", "static"):
        assert spectrum.effect_params(name, 3)["speed"] == 0


def test_effect_params_gives_direction_effects_a_valid_direction():
    for name in ("color-wave", "rainbow-wave"):
        direction = spectrum.effect_params(name, 0)["direction"]
        assert 1 <= direction <= 4


def test_effect_params_zeroes_direction_for_non_direction_effects():
    assert spectrum.effect_params("ripple", 0)["direction"] == 0


def test_effect_params_gives_screw_rainbow_a_nonzero_clockwise():
    assert spectrum.effect_params("screw-rainbow", 0)["clockwise"] != 0


def test_effect_params_zeroes_clockwise_for_non_clockwise_effects():
    assert spectrum.effect_params("ripple", 0)["clockwise"] == 0
