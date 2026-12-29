"""Rules deciding which detections switch the lights on.

Pure functions; importable without parsing arguments or importing Jetson.GPIO.
"""

# Minimum box area as a fraction of the image (0.4 %); the visualizer marks smaller boxes as too small.
DEFAULT_MIN_AREA = 0.004


def boxArea(box):
    """Area fraction of a normalized box [ymin, xmin, ymax, xmax] (coordinates 0..1)."""
    ymin, xmin, ymax, xmax = box
    return abs(ymax - ymin) * abs(xmax - xmin)


def relevantObjects(detections, classes, minArea=DEFAULT_MIN_AREA, log=None):
    """Return detected objects of the given classes whose box covers at least `minArea` of the image.

    Smaller objects of those classes are ignored (reported via `log` if given).
    """
    if not detections:
        return []

    relevant = []
    for detection in detections.values():
        if detection['class'] not in classes:
            continue

        area = boxArea(detection['box'])
        if area < minArea:
            if log is not None:
                log("Ignoring too small {} (area {:.4f} < {}): {}".format(
                    detection['class'], area, minArea, detection))
            continue

        relevant.append(detection)

    return relevant
