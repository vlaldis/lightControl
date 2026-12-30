"""Hide passwords in URLs before they are logged.

Pure Python, no third-party imports, so it is unit tested on any machine.
"""
import argparse
import re

MASK = "***"

# scheme://userinfo@ ... The userinfo is matched greedily up to the last '@' before whitespace, so
# an unencoded '@', '/', ':' or quote in the password is masked too. At worst too much is masked
# (e.g. the host when two URLs are not separated by whitespace), never too little.
# Credentials in a query string (?password=...) are not recognized.
_URL = re.compile(r"(?P<scheme>[A-Za-z][A-Za-z0-9+.\-]*://)(?P<userinfo>\S*)@")


def _maskUserinfo(match):
    user, separator, _ = match.group("userinfo").partition(":")
    if not separator:
        return match.group(0)  # user only, no password
    return "{}{}:{}@".format(match.group("scheme"), user, MASK)


def maskCredentials(text):
    """Return text with the password of every URL replaced by '***'.

    'rtsp://user:secret@192.0.2.10/1' -> 'rtsp://user:***@192.0.2.10/1'. User and host stay
    visible; URLs without a password and non-URL text ('0', '/video.mp4') are returned unchanged.
    """
    return _URL.sub(_maskUserinfo, str(text))


def maskValue(value):
    """Mask the password of a single option value; non-string values are returned unchanged."""
    if not isinstance(value, str):
        return value
    return _URL.sub(_maskUserinfo, value)


def maskArgs(args):
    """Return a printable copy of an argparse Namespace with passwords in its values masked."""
    return argparse.Namespace(**{name: maskValue(value) for name, value in vars(args).items()})
