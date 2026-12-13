"""Every service must pass its --session to RedisClient (issue #10).

The service modules parse argv and import heavy dependencies (TensorFlow, OpenCV,
Jetson.GPIO) at import time, so the check inspects their source instead.
"""
import ast
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVICES = ["objectdetector", "lightcontrol", "visualizer"]


def redis_client_calls(path):
    with open(path) as f:
        tree = ast.parse(f.read(), path)
    return [node for node in ast.walk(tree)
            if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "RedisClient"]


def is_args_session(node):
    return (isinstance(node, ast.Attribute) and node.attr == "session"
            and isinstance(node.value, ast.Name) and node.value.id == "args")


@pytest.mark.parametrize("service", SERVICES)
def test_service_passes_session_to_redis_client(service):
    calls = redis_client_calls(os.path.join(ROOT, "src", service, "__main__.py"))

    assert calls, "{} creates no RedisClient".format(service)
    for call in calls:
        session = [kw.value for kw in call.keywords if kw.arg == "session"] + call.args[1:2]
        assert len(session) == 1 and is_args_session(session[0]), \
            "{} line {}: RedisClient must get session=args.session".format(service, call.lineno)
