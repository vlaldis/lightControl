"""Main loop of the object detector with jetson-inference, CUDA, OpenCV and Redis replaced by fakes."""
from collections import namedtuple
from unittest import mock

import pytest

from src.objectdetector import __main__ as od

Detection = namedtuple("Detection", "ClassID Confidence Left Top Right Bottom")
LABELS = ["unlabeled", "person", "bicycle", "car"]


class FakeImage:
    width = 640
    height = 480


class FakeNet:
    def __init__(self, detections):
        self.detections = detections
        self.overlay = None

    def Detect(self, image, overlay="box,labels,conf"):
        self.overlay = overlay
        return self.detections

    def GetClassDesc(self, classId):
        return LABELS[classId]


class FakeSource:
    def __init__(self, frames, streaming=True):
        self.frames = list(frames)
        self.streaming = streaming
        self.closed = False
        self.captureArgs = None

    def Capture(self, format="rgb8", timeout=-1):
        self.captureArgs = (format, timeout)
        frame = self.frames.pop(0) if self.frames else None
        if isinstance(frame, Exception):
            raise frame
        return frame

    def IsStreaming(self):
        return self.streaming

    def Close(self):
        self.closed = True


class FakeUtils:
    def __init__(self, sources):
        self.sources = list(sources)
        self.opened = []

    def videoSource(self, uri, argv=None):
        self.opened.append((uri, argv))
        source = self.sources.pop(0)
        if isinstance(source, Exception):
            raise source
        return source


def makeArgs(**overrides):
    args = od.parseArgs([])
    for key, value in overrides.items():
        setattr(args, key, value)
    return args


def makeDetector(detections, threshold=0.5):
    inference = mock.MagicMock()
    inference.detectNet.return_value = FakeNet(detections)
    detector = od.Detector(inference, mock.MagicMock(), threshold)
    detector.toJpeg = mock.MagicMock(return_value=b"jpeg")
    return detector, inference


class Night:
    def __init__(self, night=True, secondsTillNight=100):
        self.night = night
        self.seconds = secondsTillNight

    def isNight(self):
        return self.night

    def secondsTillNight(self):
        return self.seconds


def makeRedis(lastFrameId=None):
    redis = mock.MagicMock()
    redis.getLastFrameId.return_value = lastFrameId
    return redis


def test_parse_args_defaults():
    args = od.parseArgs([])
    assert args.input == "0"
    assert args.threshold == 0.5
    assert args.delay == 1.0
    assert not args.run_at_day


def test_detector_loads_builtin_network_with_threshold():
    _, inference = makeDetector([], threshold=0.4)
    inference.detectNet.assert_called_once_with("ssd-mobilenet-v2", threshold=0.4)


def test_detector_converts_detections_without_overlay():
    detector, _ = makeDetector([
        Detection(ClassID=1, Confidence=0.9, Left=64, Top=48, Right=320, Bottom=240),
        Detection(ClassID=17, Confidence=0.3, Left=0, Top=0, Right=10, Bottom=10),
    ])

    result = detector.detect(FakeImage())

    assert detector.net.overlay == "none"
    assert result == {0: {"class": "person", "score": 0.9, "box": [0.1, 0.1, 0.5, 0.5]}}


def test_process_frame_stores_and_publishes_with_next_frame_id():
    detector, _ = makeDetector([Detection(ClassID=3, Confidence=0.8, Left=0, Top=0, Right=640, Bottom=480)])
    camera = mock.MagicMock()
    camera.capture.return_value = FakeImage()
    redis = makeRedis(lastFrameId=41)
    clock = iter([10.0, 10.005, 10.055, 10.060])
    detector_ = od.ObjectDetector(makeArgs(), camera, detector, redis, Night(), sleep=mock.Mock(),
                                  clock=lambda: next(clock))

    assert detector_.processFrame() is True

    expected = {0: {"class": "car", "score": 0.8, "box": [0.0, 0.0, 1.0, 1.0]}}
    redis.addFrame.assert_called_once_with(42, b"jpeg")
    redis.addDetections.assert_called_once_with(42, expected)
    redis.publishDetections.assert_called_once_with(42, expected, timestamp=10.005)
    assert detector_.frameId == 43


def test_frame_ids_start_at_zero_without_history():
    detector, _ = makeDetector([])
    loop = od.ObjectDetector(makeArgs(), mock.MagicMock(), detector, makeRedis(None), Night())
    assert loop.frameId == 0


def test_process_frame_without_image_stores_nothing():
    detector, _ = makeDetector([])
    camera = mock.MagicMock()
    camera.capture.return_value = None
    redis = makeRedis()
    loop = od.ObjectDetector(makeArgs(), camera, detector, redis, Night())

    assert loop.processFrame() is False
    redis.addFrame.assert_not_called()
    redis.publishDetections.assert_not_called()
    assert loop.frameId == 0


def test_step_sleeps_delay_after_frame():
    detector, _ = makeDetector([])
    camera = mock.MagicMock()
    camera.capture.return_value = FakeImage()
    sleep = mock.Mock()
    loop = od.ObjectDetector(makeArgs(delay=2.5), camera, detector, makeRedis(), Night(), sleep=sleep)

    loop.step()

    sleep.assert_called_once_with(2.5)


def test_day_releases_camera_and_naps_until_night():
    detector, _ = makeDetector([])
    camera = mock.MagicMock()
    sleep = mock.Mock()
    loop = od.ObjectDetector(makeArgs(), camera, detector, makeRedis(), Night(night=False, secondsTillNight=600),
                             sleep=sleep)

    loop.step()

    camera.close.assert_called_once_with()
    camera.capture.assert_not_called()
    sleep.assert_called_once_with(600)


def test_day_nap_is_at_most_one_hour():
    detector, _ = makeDetector([])
    sleep = mock.Mock()
    loop = od.ObjectDetector(makeArgs(), mock.MagicMock(), detector, makeRedis(),
                             Night(night=False, secondsTillNight=5 * 3600), sleep=sleep)

    loop.step()

    sleep.assert_called_once_with(3600)


def test_run_at_day_processes_frames_during_day():
    detector, _ = makeDetector([])
    camera = mock.MagicMock()
    camera.capture.return_value = FakeImage()
    loop = od.ObjectDetector(makeArgs(run_at_day=True), camera, detector, makeRedis(), Night(night=False),
                             sleep=mock.Mock())

    loop.step()

    camera.close.assert_not_called()
    camera.capture.assert_called_once_with()


def test_camera_reopens_after_day_nap():
    """Regression: the old wait_routine kept using the released stream."""
    first, second = FakeSource([FakeImage()]), FakeSource([FakeImage()])
    utils = FakeUtils([first, second])
    camera = od.Camera(utils, "rtsp://camera/stream", sleep=mock.Mock())

    assert camera.capture() is not None
    camera.close()
    assert first.closed
    assert camera.capture() is not None
    assert len(utils.opened) == 2


def test_camera_passes_uri_and_capture_options():
    source = FakeSource([FakeImage()])
    utils = FakeUtils([source])
    camera = od.Camera(utils, "/dev/video0", sleep=mock.Mock())

    camera.capture()

    assert utils.opened == [("/dev/video0", ["objectdetector", "--log-level=warning"])]
    assert source.captureArgs == ("rgb8", od.CAPTURE_TIMEOUT_MS)


def test_camera_treats_capture_exception_as_timeout():
    source = FakeSource([Exception("videoSource failed to capture image"), FakeImage()])
    camera = od.Camera(FakeUtils([source]), "uri", sleep=mock.Mock())

    assert camera.capture() is None
    assert camera.source is source
    assert camera.capture() is not None
    assert camera.failures == 0


def test_camera_reconnects_when_stream_ended():
    ended = FakeSource([None], streaming=False)
    utils = FakeUtils([ended, FakeSource([FakeImage()])])
    sleep = mock.Mock()
    camera = od.Camera(utils, "/video.mp4", sleep=sleep)

    assert camera.capture() is None
    assert ended.closed
    sleep.assert_called_once_with(od.RECONNECT_DELAY)
    assert camera.source is None
    assert camera.capture() is not None


def test_camera_reconnects_after_too_many_failures():
    stalled = FakeSource([None] * od.MAX_FAILED_CAPTURES)
    camera = od.Camera(FakeUtils([stalled]), "uri", sleep=mock.Mock())

    for _ in range(od.MAX_FAILED_CAPTURES - 1):
        assert camera.capture() is None
        assert camera.source is stalled
    assert camera.capture() is None
    assert stalled.closed
    assert camera.source is None


def test_camera_waits_when_source_cannot_be_opened():
    sleep = mock.Mock()
    camera = od.Camera(FakeUtils([Exception("failed to create input stream")]), "uri", sleep=sleep)

    assert camera.capture() is None
    sleep.assert_called_once_with(od.RECONNECT_DELAY)


def test_import_jetson_falls_back_to_legacy_module_names():
    legacyInference, legacyUtils = mock.MagicMock(), mock.MagicMock()
    jetson = mock.MagicMock(inference=legacyInference, utils=legacyUtils)
    modules = {
        "jetson_inference": None,  # None in sys.modules makes the import raise ImportError
        "jetson_utils": None,
        "jetson": jetson,
        "jetson.inference": legacyInference,
        "jetson.utils": legacyUtils,
    }
    with mock.patch.dict("sys.modules", modules):
        assert od.importJetson() == (legacyInference, legacyUtils)


def test_import_jetson_prefers_new_module_names():
    newInference, newUtils = mock.MagicMock(), mock.MagicMock()
    with mock.patch.dict("sys.modules", {"jetson_inference": newInference, "jetson_utils": newUtils}):
        assert od.importJetson() == (newInference, newUtils)


def test_detector_to_jpeg_converts_rgb_to_bgr():
    np = pytest.importorskip("numpy")
    cv2 = pytest.importorskip("cv2")
    utils = mock.MagicMock()
    rgb = np.zeros((2, 2, 3), dtype=np.uint8)
    rgb[:, :, 0] = 255  # pure red in RGB
    utils.cudaToNumpy.return_value = rgb
    inference = mock.MagicMock()
    detector = od.Detector(inference, utils, 0.5)

    jpeg = detector.toJpeg(FakeImage())

    decoded = cv2.imdecode(np.frombuffer(jpeg, dtype=np.uint8), cv2.IMREAD_COLOR)
    assert decoded[0, 0, 2] > 200 and decoded[0, 0, 0] < 50  # red lands in the BGR red channel
    utils.cudaDeviceSynchronize.assert_called_once_with()


def test_main_exits_non_zero_and_closes_camera_on_error():
    camera = mock.Mock()
    with mock.patch.object(od, "importJetson", return_value=(mock.Mock(), mock.Mock())), \
            mock.patch.object(od, "Camera", return_value=camera), \
            mock.patch.object(od, "Detector", side_effect=RuntimeError("engine build failed")):
        with pytest.raises(SystemExit) as exit_info:
            od.main(["-i", "/video.mp4"])

    assert exit_info.value.code == 1
    camera.close.assert_called_once_with()


def test_main_prints_arguments_without_password(capsys):
    with mock.patch.object(od, "importJetson", return_value=(mock.Mock(), mock.Mock())), \
            mock.patch.object(od, "Camera", return_value=mock.Mock()), \
            mock.patch.object(od, "Detector", side_effect=RuntimeError("stop")):
        with pytest.raises(SystemExit):
            od.main(["-i", "rtsp://user:secret@192.0.2.10/1"])

    out = capsys.readouterr().out
    assert "secret" not in out
    assert "input='rtsp://user:***@192.0.2.10/1'" in out


def test_camera_masks_password_in_logs(capsys):
    uri = "rtsp://user:secret@192.0.2.10/1"
    error = Exception("failed to create decoder for {}".format(uri))
    camera = od.Camera(FakeUtils([error, FakeSource([FakeImage()])]), uri, sleep=mock.Mock())

    assert camera.capture() is None
    assert camera.capture() is not None

    out = capsys.readouterr().out
    assert "secret" not in out
    assert "failed to create decoder for rtsp://user:***@192.0.2.10/1" in out
    assert "Opened video source rtsp://user:***@192.0.2.10/1." in out


def test_camera_passes_jetson_log_level():
    utils = FakeUtils([FakeSource([FakeImage()])])
    camera = od.Camera(utils, "/video.mp4", logLevel="error", sleep=mock.Mock())

    camera.capture()

    assert utils.opened == [("/video.mp4", ["objectdetector", "--log-level=error"])]


def test_jetson_log_level_option():
    assert od.parseArgs([]).jetson_log_level == "warning"
    assert od.parseArgs(["--jetson-log-level", "info"]).jetson_log_level == "info"
    with pytest.raises(SystemExit):
        od.parseArgs(["--jetson-log-level", "loud"])


def test_main_masks_password_in_traceback(capsys):
    uri = "rtsp://user:secret@192.0.2.10/1"
    with mock.patch.object(od, "importJetson", return_value=(mock.Mock(), mock.Mock())), \
            mock.patch.object(od, "Camera", return_value=mock.Mock()), \
            mock.patch.object(od, "Detector", side_effect=RuntimeError("cannot use " + uri)):
        with pytest.raises(SystemExit):
            od.main(["-i", uri])

    captured = capsys.readouterr()
    assert "secret" not in captured.out + captured.err
    assert "RuntimeError: cannot use rtsp://user:***@192.0.2.10/1" in captured.err


def test_jetson_log_level_is_case_insensitive():
    assert od.parseArgs(["--jetson-log-level", "WARNING"]).jetson_log_level == "warning"
