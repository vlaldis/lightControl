import argparse
import sys
import time
import traceback
from datetime import datetime

from src.core.credentials import maskArgs, maskCredentials
from src.core.nighttime import NightTime
from src.core.redisclient import RedisClient
from src.objectdetector.detections import (DEFAULT_JETSON_LOG_LEVEL,
                                           JETSON_LOG_LEVELS, TimingStats,
                                           formatTimings, sourceUri,
                                           toDetectionDict, videoSourceArgv)

hour = 3600  # seconds

# Built-in jetson-inference model: SSD-Mobilenet-v2 trained on COCO (TensorRT, FP16 on the Nano).
NETWORK = "ssd-mobilenet-v2"
# How long one Capture() waits for a new frame.
CAPTURE_TIMEOUT_MS = 1000
# Consecutive failed captures after which the video source is closed and opened again.
MAX_FAILED_CAPTURES = 10
# Pause after the video source could not be opened.
RECONNECT_DELAY = 5  # seconds
# Number of frames over which average timings are logged.
TIMING_WINDOW = 100


def parseArgs(argv=None):
    parser = argparse.ArgumentParser(
        description="Detect objects in a video stream with jetson-inference detectNet ({}).".format(NETWORK))
    parser.add_argument('-i', '--input', metavar='rtsp://my.video.source/', type=str, default='0',
                        help="Video source: RTSP URL, video file path or camera index (0 means /dev/video0)."
                        " Default '0'.")
    parser.add_argument('--delay', metavar='N.N', type=float, default=1.0,
                        help="Delay in seconds between two processed frames. Frames arriving in between are skipped."
                        " Default 1.0 .")
    parser.add_argument('-r', '--redis-server', metavar='server:port', type=str, default='redis:6379',
                        help="URL to redis server. Default 'redis:6379'.")
    parser.add_argument('-s', '--session', metavar='session-name', type=str, default='default',
                        help="Session identification. Frames will be stored in redis under 'session-name:key'."
                        "Default 'default'.")
    parser.add_argument('-d', '--debug', action='store_true', help="Write debug messages to console.")
    parser.add_argument("-t", "--threshold", type=float, default=0.5, help="Minimum detection threshold to use")
    parser.add_argument("-f", "--run-at-day", action='store_true', help="Run during day, not only at night")
    parser.add_argument("--jetson-log-level", choices=JETSON_LOG_LEVELS, default=DEFAULT_JETSON_LOG_LEVEL,
                        type=str.lower,
                        help="Log level of jetson-utils (videoSource). 'success' and more verbose levels print"
                        " the source URI including the password; error messages may contain it too."
                        " Default '{}'.".format(DEFAULT_JETSON_LOG_LEVEL))
    return parser.parse_args(argv)


DEBUG = False


def debug(text):
    if DEBUG:
        print("{}: {}".format(datetime.now(), text), flush=True)


def importJetson():
    """Return the (inference, utils) modules of jetson-inference.

    JetPack 4.6 (L4T r32.6.1) ships them as jetson.inference / jetson.utils;
    newer releases also provide jetson_inference / jetson_utils.
    """
    try:
        import jetson_inference as inference
        import jetson_utils as utils
    except ImportError:
        import jetson.inference as inference
        import jetson.utils as utils
    return inference, utils


class Camera:
    """jetson-utils videoSource (hardware decoding) that reconnects when the stream fails."""

    def __init__(self, utils, uri, logLevel=DEFAULT_JETSON_LOG_LEVEL, sleep=time.sleep):
        self.utils = utils
        self.uri = uri
        self.argv = videoSourceArgv(logLevel)
        self.sleep = sleep
        self.source = None
        self.failures = 0

    def open(self):
        # jetson-utils parses options (--log-level) from argv[1:]. The log level is global in
        # jetson-utils, so it also applies to detectNet messages logged after the first open.
        self.source = self.utils.videoSource(self.uri, argv=self.argv)
        self.failures = 0
        print("Opened video source {}.".format(maskCredentials(self.uri)), flush=True)

    def close(self):
        if self.source is None:
            return
        try:
            self.source.Close()
        except Exception as e:
            print("Error while closing video source: {}".format(maskCredentials(e)), flush=True)
        self.source = None

    def capture(self):
        """Return the latest frame as an RGB cudaImage, or None if there is none (yet)."""
        if self.source is None:
            try:
                self.open()
            except Exception as e:
                print("Can not open video source: {}. Retrying in {} s.".format(
                    maskCredentials(e), RECONNECT_DELAY), flush=True)
                self.sleep(RECONNECT_DELAY)
                return None

        try:
            # r32.6.1 raises on timeout, newer releases return None.
            image = self.source.Capture(format="rgb8", timeout=CAPTURE_TIMEOUT_MS)
        except Exception as e:
            debug("Capture failed: {}".format(maskCredentials(e)))
            image = None

        if image is not None:
            self.failures = 0
            return image

        self.failures += 1
        if self.failures >= MAX_FAILED_CAPTURES or not self.isStreaming():
            print("Video stream is closed or stalled. Reconnecting in {} s ...".format(RECONNECT_DELAY), flush=True)
            self.close()
            self.sleep(RECONNECT_DELAY)
        return None

    def isStreaming(self):
        try:
            return bool(self.source.IsStreaming())
        except Exception:
            return False


class Detector:
    """detectNet wrapper returning detections in the Redis format."""

    def __init__(self, inference, utils, threshold, network=NETWORK):
        self.utils = utils
        self.threshold = threshold
        # The first run builds the TensorRT engine (minutes) and caches it next to the model.
        self.net = inference.detectNet(network, threshold=threshold)

    def detect(self, image):
        rawDetections = self.net.Detect(image, overlay="none")
        return toDetectionDict(rawDetections, image.width, image.height, self.net.GetClassDesc, self.threshold)

    def toJpeg(self, image):
        """Encode an RGB cudaImage as JPEG bytes (BGR channel order, as cv2 and the visualizer expect)."""
        import cv2

        self.utils.cudaDeviceSynchronize()
        rgb = self.utils.cudaToNumpy(image)
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        ok, jpeg = cv2.imencode(".jpg", bgr)
        if not ok:
            raise RuntimeError("JPEG encoding failed")
        return jpeg.tobytes()


def getNextFrameId(redis):
    lastId = redis.getLastFrameId()
    return lastId + 1 if lastId is not None else 0


def elapsedMs(start, end):
    return (end - start) * 1000.0


class ObjectDetector:
    def __init__(self, args, camera, detector, redis, nightTime, sleep=time.sleep, clock=time.time):
        self.args = args
        self.camera = camera
        self.detector = detector
        self.redis = redis
        self.nightTime = nightTime
        self.sleep = sleep
        self.clock = clock
        self.frameId = getNextFrameId(redis)
        self.stats = TimingStats(TIMING_WINDOW)

    def run(self):
        while True:
            self.step()

    def step(self):
        if not self.args.run_at_day and not self.nightTime.isNight():
            self.waitForNight()
            return
        self.processFrame()
        self.sleep(self.args.delay)

    def waitForNight(self):
        # Release the camera while sleeping; capture() opens it again at night.
        self.camera.close()
        delay = max(0, min(self.nightTime.secondsTillNight(), hour))
        debug("It's a day! Taking nap for {} seconds.".format(delay))
        self.sleep(delay)

    def processFrame(self):
        start = self.clock()
        image = self.camera.capture()
        captured = self.clock()
        if image is None:
            debug("Got no image")
            return False

        detections = self.detector.detect(image)
        inferred = self.clock()

        self.redis.addFrame(self.frameId, self.detector.toJpeg(image))
        self.redis.addDetections(self.frameId, detections)
        self.redis.publishDetections(self.frameId, detections, timestamp=captured)
        stored = self.clock()

        timings = {
            "capture": elapsedMs(start, captured),
            "inference": elapsedMs(captured, inferred),
            "store": elapsedMs(inferred, stored),
        }
        debug("Frame {:d}: {} objects {}; {}".format(
            self.frameId, len(detections), [d["class"] for d in detections.values()], formatTimings(timings)))
        averages = self.stats.add(timings)
        if averages is not None:
            print("Average over {} frames: {}".format(TIMING_WINDOW, formatTimings(averages)), flush=True)

        self.frameId += 1
        return True


def main(argv=None):
    global DEBUG
    args = parseArgs(argv)
    DEBUG = args.debug
    print("Arguments:")
    print(maskArgs(args), flush=True)

    inference, utils = importJetson()
    camera = Camera(utils, sourceUri(args.input), logLevel=args.jetson_log_level)
    try:
        detector = Detector(inference, utils, args.threshold)
        redis = RedisClient(args.redis_server, session=args.session)
        debug("Successfully connected to Redis.")
        ObjectDetector(args, camera, detector, redis, NightTime()).run()
    except Exception:
        # Full traceback and a non-zero exit code, so failures (e.g. engine build) are visible and docker restarts us.
        # Masked like every other log line: the exception text may contain the source URL.
        print(maskCredentials(traceback.format_exc()), file=sys.stderr, flush=True)
        sys.stdout.flush()
        sys.exit(1)
    finally:
        debug("Exiting...")
        camera.close()


if __name__ == '__main__':
    main()
