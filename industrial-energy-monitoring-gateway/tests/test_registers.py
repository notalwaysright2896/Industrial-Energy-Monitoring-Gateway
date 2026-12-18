"""Decoding tests based on the synthetic register responses in exporter-ecoadapt.py."""
import pytest

from ecoadapt_exporter.registers import (
    REG_FREQUENCY,
    REG_RMS_VOLTAGE,
    WORDS_FLOAT32,
    decode_float32,
    decode_mac_address,
    decode_software_version,
    encode_float32,
    register_address,
)


def test_address_of_first_channel():
    assert register_address(REG_RMS_VOLTAGE, 1, 1, WORDS_FLOAT32) == 352
    assert register_address(REG_FREQUENCY, 1, 1, WORDS_FLOAT32) == 424


def test_address_of_last_channel_matches_end_of_range_in_manual():
    # Manual: RMS voltage range is 352..387, frequency 424..459
    assert register_address(REG_RMS_VOLTAGE, 6, 3, WORDS_FLOAT32) + 1 == 387
    assert register_address(REG_FREQUENCY, 6, 3, WORDS_FLOAT32) + 1 == 459


def test_decode_sample_voltage():
    # (352, 12) sample: [49709, 17262, ...] -> connector 1 channel 1
    assert decode_float32([49709, 17262]) == pytest.approx(238.76, abs=0.01)


def test_decode_sample_frequency():
    # (424, 12) sample: [54339, 16973, ...]
    assert decode_float32([54339, 16973]) == pytest.approx(51.46, abs=0.01)


def test_wrong_word_order_would_give_garbage():
    # Documents why the word order matters: swapped words -> -43.3
    assert decode_float32([17262, 49709]) == pytest.approx(-43.3, abs=0.1)


def test_decode_float32_rejects_wrong_length():
    with pytest.raises(ValueError):
        decode_float32([1, 2, 3])


def test_decode_sample_software_version():
    assert decode_software_version(514) == "2.2"  # 0x0202


def test_decode_sample_mac_address():
    assert decode_mac_address([30, 44285, 17639]) == "00:1E:AC:FD:44:E7"


def test_encode_is_the_inverse_of_decode():
    sample = [49709, 17262]
    assert encode_float32(decode_float32(sample)) == sample
    assert decode_float32(encode_float32(50.0)) == 50.0
