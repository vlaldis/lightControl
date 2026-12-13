import json
import time

import numpy as np

from redis import Redis

# Seconds of idle time after which the connection is pinged, so a silently dropped
# connection (no FIN/RST) is detected instead of a subscriber waiting forever.
HEALTH_CHECK_INTERVAL = 30

class RedisClient:
    formatKey = lambda self, frameKey: '{}:{}'.format(self.session, frameKey)
    FRAME = "image"
    DETECTIONS = "detections"
    DETECTIONS_CHANNEL = "detections"

    def __init__(self, serverUrl, session='default', ttl=600):
        if ':' in serverUrl:
            server, port = serverUrl.split(':')
            self.redis = Redis(host=server, port=port, health_check_interval=HEALTH_CHECK_INTERVAL)
        else:
            self.redis = Redis(host=serverUrl, health_check_interval=HEALTH_CHECK_INTERVAL)
        
        self.ttl = ttl
        self.session = session
        self.lastFrameKey = '{}:lastframeid'.format(session)
        self.lastDetectionKey = '{}:lastdetectionid'.format(session)
        self.detectionsChannel = self.formatKey(self.DETECTIONS_CHANNEL)
         
    def addFrame(self, frameId, frame):
        self.addData(frameId, frame, self.FRAME, self.lastFrameKey)
        
    def addDetections(self, frameId, detections):
        jsonDetections = json.dumps(detections)
        self.addData(frameId, jsonDetections, self.DETECTIONS, self.lastDetectionKey)

    def addData(self, frameId, data, hKeyName, lastKeyName):
        key = self.formatKey(frameId)
        self.redis.hset(key, hKeyName, data)
        self.redis.expire(key, self.ttl)
        self.redis.setex(lastKeyName, self.ttl, frameId)

    def getFrame(self, frameId):
        imageBytes = self.getData(frameId, self.FRAME)
        return np.frombuffer(imageBytes, dtype=np.int8)

    def getDetections(self, frameId):
        return self.getFrame(frameId), json.loads(self.getData(frameId, self.DETECTIONS))

    def getData(self, frameId, hKeyName):
        key = self.formatKey(frameId)
        data = self.redis.hget(key, hKeyName)
        return data
    
    def getLastFrameId(self):
        return self.getLast(self.lastFrameKey)

    def getLastDetectionId(self):
        return self.getLast(self.lastDetectionKey)

    def getLast(self, lastKeyName):
        id = self.redis.get(lastKeyName)
        return int(id) if id else None

    def publishDetections(self, frameId, detections, timestamp=None):
        """Push detections of one frame to subscribers of '<session>:detections'."""
        message = json.dumps({
            "frameId": frameId,
            "timestamp": time.time() if timestamp is None else timestamp,
            "detections": detections,
        })
        self.redis.publish(self.detectionsChannel, message)

    def subscribeDetections(self):
        pubsub = self.redis.pubsub(ignore_subscribe_messages=True)
        pubsub.subscribe(self.detectionsChannel)
        return DetectionSubscription(pubsub)


def parseDetectionMessage(data, maxAge=None, now=None):
    """Return detections from a published message, or None if it is stale or malformed."""
    try:
        message = json.loads(data)
        detections = message["detections"]
        timestamp = float(message["timestamp"])
    except (ValueError, KeyError, TypeError) as e:
        print("Ignoring malformed detection message: {!r}".format(e))
        return None

    if maxAge is not None:
        now = time.time() if now is None else now
        age = now - timestamp
        if age > maxAge:
            print("Ignoring stale detection: {:.1f} s old, max age {} s.".format(age, maxAge))
            return None

    return detections


class DetectionSubscription:
    def __init__(self, pubsub):
        self.pubsub = pubsub

    def next(self, timeout=1.0, maxAge=None):
        """Block up to `timeout` seconds; return detections or None (no message, stale or malformed)."""
        message = self.pubsub.get_message(timeout=timeout)
        if message is None or message.get("type") != "message":
            return None
        return parseDetectionMessage(message["data"], maxAge)

    def close(self):
        try:
            self.pubsub.close()
        except Exception:
            pass
