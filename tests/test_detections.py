from collections import namedtuple

import pytest

from src.objectdetector.detections import (JETSON_LOG_LEVELS, TimingStats,
                                           formatTimings, normalizeBox,
                                           sourceUri, toDetectionDict,
                                           videoSourceArgv)

# Same attribute names as jetson.inference.detectNet.Detection.
Detection = namedtuple("Detection", "ClassID Confidence Left Top Right Bottom")

# First labels of networks/SSD-Mobilenet-v2/ssd_coco_labels.txt (index = ClassID).
LABELS = ["unlabeled", "person", "bicycle", "car", "motorcycle"]


def classDesc(classId):
    return LABELS[classId]


@pytest.mark.parametrize("source, expected", [
    ("0", "/dev/video0"),
    ("1", "/dev/video1"),
    (" 2 ", "/dev/video2"),
    (0, "/dev/video0"),
    ("rtsp://user:pass@10.0.0.1:554/stream", "rtsp://user:pass@10.0.0.1:554/stream"),
    ("/video.mp4", "/video.mp4"),
    ("csi://0", "csi://0"),
    ("/dev/video0", "/dev/video0"),
])
def test_source_uri(source, expected):
    assert sourceUri(source) == expected


def test_normalize_box_returns_ymin_xmin_ymax_xmax():
    assert normalizeBox(left=160, top=120, right=480, bottom=360, width=640, height=480) == \
        [0.25, 0.25, 0.75, 0.75]


def test_normalize_box_clamps_to_image():
    assert normalizeBox(left=-10, top=-5, right=700, bottom=500, width=640, height=480) == [0.0, 0.0, 1.0, 1.0]


def test_normalize_box_rejects_empty_image():
    with pytest.raises(ValueError):
        normalizeBox(0, 0, 1, 1, width=0, height=480)


def test_to_detection_dict_matches_redis_format():
    raw = [
        Detection(ClassID=1, Confidence=0.9, Left=64, Top=48, Right=320, Bottom=240),
        Detection(ClassID=3, Confidence=0.75, Left=0, Top=0, Right=640, Bottom=480),
    ]

    result = toDetectionDict(raw, width=640, height=480, classDesc=classDesc, threshold=0.5)

    assert result == {
        0: {"class": "person", "score": 0.9, "box": [0.1, 0.1, 0.5, 0.5]},
        1: {"class": "car", "score": 0.75, "box": [0.0, 0.0, 1.0, 1.0]},
    }


def test_to_detection_dict_keeps_only_scores_above_threshold_and_reindexes():
    raw = [
        Detection(ClassID=1, Confidence=0.4, Left=0, Top=0, Right=10, Bottom=10),
        Detection(ClassID=2, Confidence=0.5, Left=0, Top=0, Right=10, Bottom=10),
        Detection(ClassID=3, Confidence=0.51, Left=0, Top=0, Right=10, Bottom=10),
    ]

    result = toDetectionDict(raw, width=100, height=100, classDesc=classDesc, threshold=0.5)

    assert list(result.keys()) == [0]
    assert result[0]["class"] == "car"


def test_to_detection_dict_values_are_plain_python_types():
    raw = [Detection(ClassID=2, Confidence=0.8, Left=1, Top=2, Right=3, Bottom=4)]

    result = toDetectionDict(raw, width=10, height=10, classDesc=classDesc, threshold=0.1)

    entry = result[0]
    assert type(entry["score"]) is float
    assert all(type(v) is float for v in entry["box"])
    assert entry["class"] == "bicycle"


def test_to_detection_dict_empty():
    assert toDetectionDict([], width=10, height=10, classDesc=classDesc, threshold=0.5) == {}


def test_timing_stats_averages_over_window():
    stats = TimingStats(window=2)

    assert stats.add({"capture": 2.0, "inference": 40.0}) is None
    assert stats.add({"capture": 4.0, "inference": 60.0}) == {"capture": 3.0, "inference": 50.0}
    # window restarts
    assert stats.add({"capture": 1.0, "inference": 1.0}) is None


def test_format_timings_adds_inference_fps():
    assert formatTimings({"inference": 50.0, "capture": 2.0}) == "capture 2.0 ms, inference 50.0 ms (20.0 FPS)"


def test_video_source_argv_default_hides_info_logs():
    assert videoSourceArgv() == ["objectdetector", "--log-level=warning"]


@pytest.mark.parametrize("level", JETSON_LOG_LEVELS)
def test_video_source_argv_levels(level):
    assert videoSourceArgv(level)[1] == "--log-level=" + level


def test_video_source_argv_rejects_unknown_level():
    with pytest.raises(ValueError):
        videoSourceArgv("loud")
