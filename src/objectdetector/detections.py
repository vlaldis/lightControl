"""Pure helpers for the object detector.

Nothing here imports jetson-inference, TensorRT, CUDA or OpenCV, so the module
can be unit tested on any machine.
"""


def sourceUri(source):
    """Map the --input value to a jetson-utils videoSource URI.

    A bare camera index ('0', '1', ...) becomes the V4L2 device path
    ('/dev/video0'); anything else (RTSP URL, file path, csi://0, ...) is passed through.
    """
    source = str(source).strip()
    if source.isdigit():
        return "/dev/video{}".format(int(source))
    return source


# Log levels of jetson-utils (--log-level), from quietest to most verbose.
JETSON_LOG_LEVELS = ("silent", "error", "warning", "success", "info", "verbose", "debug")
# 'warning' hides the success/info-level messages in which jetson-utils prints the source URI
# ("created ... from <uri>", videoOptions dump, GStreamer pipeline). Errors may still contain it.
DEFAULT_JETSON_LOG_LEVEL = "warning"


def videoSourceArgv(logLevel=DEFAULT_JETSON_LOG_LEVEL):
    """Return the argv for jetson-utils videoSource; argv[0] is the program name."""
    if logLevel not in JETSON_LOG_LEVELS:
        raise ValueError("Unknown jetson-utils log level {!r}, expected one of {}.".format(
            logLevel, ", ".join(JETSON_LOG_LEVELS)))
    return ["objectdetector", "--log-level={}".format(logLevel)]


def clamp(value, low=0.0, high=1.0):
    return max(low, min(high, value))


def normalizeBox(left, top, right, bottom, width, height):
    """Convert a pixel box to [ymin, xmin, ymax, xmax] normalized to 0..1.

    This is the box layout the TF Object Detection API produced and that the
    visualizer expects (it multiplies the box by [height, width, height, width]).
    """
    if width <= 0 or height <= 0:
        raise ValueError("Image size must be positive, got {}x{}.".format(width, height))
    return [
        clamp(float(top) / height),
        clamp(float(left) / width),
        clamp(float(bottom) / height),
        clamp(float(right) / width),
    ]


def toDetectionDict(rawDetections, width, height, classDesc, threshold):
    """Convert jetson-inference detections to the Redis detection format.

    rawDetections: iterable of objects with ClassID, Confidence, Left, Top, Right, Bottom
                   (pixels), as returned by detectNet.Detect().
    classDesc:     function mapping a class id to its label (detectNet.GetClassDesc).
    threshold:     only detections with a score strictly above it are kept.

    Returns {index: {"class": label, "score": float, "box": [ymin, xmin, ymax, xmax]}}
    with consecutive indexes starting at 0.
    """
    result = {}
    for detection in rawDetections:
        score = float(detection.Confidence)
        if score <= threshold:
            continue
        result[len(result)] = {
            "class": classDesc(int(detection.ClassID)),
            "score": score,
            "box": normalizeBox(detection.Left, detection.Top, detection.Right, detection.Bottom, width, height),
        }
    return result


class TimingStats:
    """Average per-frame timings (milliseconds) over a window of frames."""

    def __init__(self, window=100):
        self.window = window
        self.reset()

    def reset(self):
        self.frames = 0
        self.totals = {}

    def add(self, timings):
        """Add one frame's timings (dict name -> ms). Return averages when the window is full, else None."""
        self.frames += 1
        for name, value in timings.items():
            self.totals[name] = self.totals.get(name, 0.0) + value
        if self.frames < self.window:
            return None
        averages = {name: total / self.frames for name, total in self.totals.items()}
        self.reset()
        return averages


def formatTimings(timings):
    """Format a dict of name -> ms, e.g. 'capture 3.1 ms, inference 45.0 ms (22.2 FPS)'."""
    parts = []
    for name in sorted(timings):
        value = timings[name]
        text = "{} {:.1f} ms".format(name, value)
        if name == "inference" and value > 0:
            text += " ({:.1f} FPS)".format(1000.0 / value)
        parts.append(text)
    return ", ".join(parts)
