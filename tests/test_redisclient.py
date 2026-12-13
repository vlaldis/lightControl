import json
from unittest import mock

from src.core.redisclient import (DetectionSubscription, RedisClient,
                                  parseDetectionMessage)

DETECTIONS = {"0": {"class": "person", "score": 0.9, "box": [0.1, 0.2, 0.3, 0.4]}}


def make_client(session="default"):
    client = RedisClient("redis:6379", session=session)
    client.redis = mock.MagicMock()
    return client


def test_publish_sends_detections_to_session_channel():
    client = make_client(session="garden")

    client.publishDetections(7, DETECTIONS, timestamp=100.0)

    channel, data = client.redis.publish.call_args[0]
    assert channel == "garden:detections"
    assert json.loads(data) == {"frameId": 7, "timestamp": 100.0, "detections": DETECTIONS}


def test_publish_adds_current_timestamp():
    client = make_client()

    with mock.patch("src.core.redisclient.time.time", return_value=123.5):
        client.publishDetections(1, {})

    _, data = client.redis.publish.call_args[0]
    assert json.loads(data)["timestamp"] == 123.5


def test_subscribe_ignores_confirmations_and_uses_channel():
    client = make_client(session="garden")

    subscription = client.subscribeDetections()

    client.redis.pubsub.assert_called_once_with(ignore_subscribe_messages=True)
    client.redis.pubsub.return_value.subscribe.assert_called_once_with("garden:detections")
    assert isinstance(subscription, DetectionSubscription)


def message(timestamp, detections=DETECTIONS):
    return json.dumps({"frameId": 1, "timestamp": timestamp, "detections": detections})


def test_parse_returns_fresh_detections():
    assert parseDetectionMessage(message(100.0), maxAge=5, now=104.0) == DETECTIONS


def test_parse_drops_stale_message():
    assert parseDetectionMessage(message(100.0), maxAge=5, now=106.0) is None


def test_parse_without_max_age_never_drops():
    assert parseDetectionMessage(message(0.0), maxAge=None, now=1e9) == DETECTIONS


def test_parse_accepts_bytes_and_empty_detections():
    assert parseDetectionMessage(message(100.0, {}).encode(), maxAge=5, now=100.0) == {}


def test_parse_drops_malformed_message():
    assert parseDetectionMessage(b"not json") is None
    assert parseDetectionMessage(json.dumps({"timestamp": 1.0})) is None
    assert parseDetectionMessage(json.dumps([1, 2])) is None


def test_next_returns_detections_from_message():
    pubsub = mock.MagicMock()
    pubsub.get_message.return_value = {"type": "message", "data": message(100.0)}

    assert DetectionSubscription(pubsub).next(timeout=0.5) == DETECTIONS
    pubsub.get_message.assert_called_once_with(timeout=0.5)


def test_next_returns_none_without_message():
    pubsub = mock.MagicMock()
    pubsub.get_message.return_value = None

    assert DetectionSubscription(pubsub).next() is None


def test_next_drops_stale_message():
    pubsub = mock.MagicMock()
    pubsub.get_message.return_value = {"type": "message", "data": message(100.0)}

    with mock.patch("src.core.redisclient.time.time", return_value=200.0):
        assert DetectionSubscription(pubsub).next(maxAge=5) is None


def test_next_ignores_non_message_types():
    pubsub = mock.MagicMock()
    pubsub.get_message.return_value = {"type": "subscribe", "data": 1}

    assert DetectionSubscription(pubsub).next() is None


def test_client_enables_connection_health_check():
    assert RedisClient("redis:6379").redis.connection_pool.connection_kwargs["health_check_interval"] == 30
