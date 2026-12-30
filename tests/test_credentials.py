import argparse

import pytest

from src.core.credentials import maskArgs, maskCredentials, maskValue


@pytest.mark.parametrize("text, expected", [
    # user and password
    ("rtsp://user:secret@192.0.2.10/1", "rtsp://user:***@192.0.2.10/1"),
    ("rtsp://user:secret@192.0.2.10:554/Streaming/Channels/101",
     "rtsp://user:***@192.0.2.10:554/Streaming/Channels/101"),
    # any scheme
    ("http://admin:secret@camera.example/snapshot.jpg", "http://admin:***@camera.example/snapshot.jpg"),
    ("redis://:secret@redis:6379/0", "redis://:***@redis:6379/0"),
    # user only: nothing secret to hide
    ("rtsp://user@192.0.2.10/1", "rtsp://user@192.0.2.10/1"),
    # no credentials
    ("rtsp://192.0.2.10/1", "rtsp://192.0.2.10/1"),
    ("rtsp://192.0.2.10:554/path?user=x", "rtsp://192.0.2.10:554/path?user=x"),
    # URL-encoded and special characters in the password
    ("rtsp://user:s%40cr%26t%23@192.0.2.10/1", "rtsp://user:***@192.0.2.10/1"),
    ("rtsp://user:p@ss:w/rd@192.0.2.10/1", "rtsp://user:***@192.0.2.10/1"),
    ("rtsp://user:a$b!c&d#e@192.0.2.10/1", "rtsp://user:***@192.0.2.10/1"),
    # non-URL sources
    ("0", "0"),
    ("/dev/video0", "/dev/video0"),
    ("/video.mp4", "/video.mp4"),
    ("csi://0", "csi://0"),
    ("user@example.com", "user@example.com"),
    ("", ""),
])
def test_mask_credentials(text, expected):
    assert maskCredentials(text) == expected


def test_mask_credentials_in_log_line():
    line = "Can not open video source rtsp://user:secret@192.0.2.10/1 (timeout), also 'http://a:b@192.0.2.11/x'"

    masked = maskCredentials(line)

    assert masked == ("Can not open video source rtsp://user:***@192.0.2.10/1 (timeout),"
                      " also 'http://a:***@192.0.2.11/x'")


@pytest.mark.parametrize("text", [
    'x "rtsp://user:it\'s@192.0.2.10/1"',
    '(rtsp://user:p"x@192.0.2.10/1)',
    "Namespace(debug=True, input='rtsp://user:secret@192.0.2.10/1', session='default')",
])
def test_mask_credentials_with_quotes_around_or_in_password(text):
    masked = maskCredentials(text)

    assert "user:***@192.0.2.10/1" in masked
    assert "it's" not in masked and 'p"x' not in masked and "secret" not in masked


def test_mask_credentials_accepts_non_strings():
    assert maskCredentials(ValueError("rtsp://user:secret@192.0.2.10/1")) == "rtsp://user:***@192.0.2.10/1"
    assert maskCredentials(0) == "0"


def test_mask_value_keeps_non_strings():
    assert maskValue(0.5) == 0.5
    assert maskValue(True) is True
    assert maskValue(None) is None


def test_mask_value_with_quote_in_password():
    assert maskValue("rtsp://user:it's@192.0.2.10/1") == "rtsp://user:***@192.0.2.10/1"


def test_mask_args_namespace_print():
    args = argparse.Namespace(input="rtsp://user:secret@192.0.2.10/1", threshold=0.5, debug=True,
                              redis_server="redis:6379", session="default")

    printed = str(maskArgs(args))

    assert "secret" not in printed
    assert "input='rtsp://user:***@192.0.2.10/1'" in printed
    assert "threshold=0.5" in printed and "redis_server='redis:6379'" in printed
    # the original arguments are not modified
    assert args.input == "rtsp://user:secret@192.0.2.10/1"
