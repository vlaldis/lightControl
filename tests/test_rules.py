import pytest

from src.lightcontrol.rules import DEFAULT_MIN_AREA, boxArea, relevantObjects

OOI = ['person', 'car', 'bicycle']


def detection(cls, box, score=0.9):
    return {'class': cls, 'score': score, 'box': box}


def test_box_area_is_fraction_of_image():
    assert boxArea([0.1, 0.2, 0.6, 0.4]) == pytest.approx(0.5 * 0.2)
    assert boxArea([0.0, 0.0, 1.0, 1.0]) == pytest.approx(1.0)


def test_box_area_ignores_coordinate_order():
    assert boxArea([0.6, 0.4, 0.1, 0.2]) == pytest.approx(0.1)


def test_default_min_area_is_point_four_percent():
    # Keep in sync with the visualizer's "too small" threshold (not imported: it needs cv2).
    assert DEFAULT_MIN_AREA == 0.004


def test_large_object_of_interest_is_relevant():
    person = detection('person', [0.1, 0.1, 0.6, 0.3])

    assert relevantObjects({'0': person}, OOI) == [person]


def test_small_object_of_interest_is_ignored_and_logged():
    log = []
    tiny = detection('person', [0.5, 0.5, 0.55, 0.55])  # 0.25 % of the image

    assert relevantObjects({'0': tiny}, OOI, 0.004, log=log.append) == []
    assert len(log) == 1 and 'person' in log[0]


def test_object_exactly_at_threshold_is_relevant():
    car = detection('car', [0.0, 0.0, 0.5, 0.5])

    assert relevantObjects({'0': car}, OOI, 0.25) == [car]


def test_other_classes_are_ignored_regardless_of_size():
    cat = detection('cat', [0.0, 0.0, 1.0, 1.0])

    assert relevantObjects({'0': cat}, OOI) == []


def test_mixed_detections_keep_only_large_objects_of_interest():
    big_car = detection('car', [0.2, 0.2, 0.5, 0.6])
    detections = {
        '0': detection('bird', [0.0, 0.0, 0.9, 0.9]),
        '1': detection('person', [0.9, 0.9, 0.92, 0.92]),
        '2': big_car,
    }

    assert relevantObjects(detections, OOI) == [big_car]


def test_min_area_zero_keeps_every_object_of_interest():
    tiny = detection('bicycle', [0.5, 0.5, 0.5, 0.5])

    assert relevantObjects({'0': tiny}, OOI, 0.0) == [tiny]


@pytest.mark.parametrize('detections', [None, {}])
def test_no_detections(detections):
    assert relevantObjects(detections, OOI) == []
