"""Round trip through a real Redis. Runs only when TEST_REDIS_SERVER (host:port) is set."""
import os
import threading
import time

import pytest

from src.core.redisclient import RedisClient

SERVER = os.environ.get("TEST_REDIS_SERVER")
pytestmark = pytest.mark.skipif(not SERVER, reason="TEST_REDIS_SERVER not set")


def test_published_detections_reach_subscriber():
    publisher = RedisClient(SERVER, session="it")
    subscription = RedisClient(SERVER, session="it").subscribeDetections()
    try:
        subscription.next(timeout=0.5)  # let the subscription become active
        detections = {"0": {"class": "car", "score": 0.8, "box": [0, 0, 1, 1]}}

        threading.Timer(0.2, publisher.publishDetections, args=(1, detections)).start()
        started = time.time()
        received = None
        while received is None and time.time() - started < 3:
            received = subscription.next(timeout=1.0, maxAge=5)

        assert received == detections
    finally:
        subscription.close()


def test_other_session_does_not_receive():
    publisher = RedisClient(SERVER, session="it-a")
    subscription = RedisClient(SERVER, session="it-b").subscribeDetections()
    try:
        subscription.next(timeout=0.5)
        publisher.publishDetections(1, {"0": {"class": "person", "score": 1.0, "box": [0, 0, 1, 1]}})
        assert subscription.next(timeout=1.0) is None
    finally:
        subscription.close()
