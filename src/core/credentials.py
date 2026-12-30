"""Hide passwords in URLs before they are logged.

Pure Python, no third-party imports, so it is unit tested on any machine.
"""
import argparse
import re

MASK = "***"

# scheme://userinfo@ ... The userinfo is matched greedily up to the last '@' of the token, so an
# unencoded '@', '/' or ':' in the password is masked too (at worst a bit too much is masked).
_SCHEME = r"(?P<scheme>[A-Za-z][A-Za-z0-9+.\-]*://)"
# In free text a URL ends at whitespace or a quote (e.g. inside a repr()).
_URL_IN_TEXT = re.compile(_SCHEME + r"(?P<userinfo>[^\s'\"]*)@")
# A single value (e.g. one argparse option) is one URL; only whitespace ends it.
_URL_VALUE = re.compile(_SCHEME + r"(?P<userinfo>\S*)@")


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
    return _URL_IN_TEXT.sub(_maskUserinfo, str(text))


def maskValue(value):
    """Mask the password of a single option value; non-string values are returned unchanged."""
    if not isinstance(value, str):
        return value
    return _URL_VALUE.sub(_maskUserinfo, value)


def maskArgs(args):
    """Return a printable copy of an argparse Namespace with passwords in its values masked."""
    return argparse.Namespace(**{name: maskValue(value) for name, value in vars(args).items()})
