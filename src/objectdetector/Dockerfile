# jetson-inference (detectNet, videoSource, TensorRT) for JetPack 4.6 / L4T r32.6.1.
# The image also provides numpy and OpenCV (cv2) for Python 3.6.
FROM dustynv/jetson-inference:r32.6.1

ENV SOURCE=0
ENV DELAY=1.0
ENV REDIS_SERVER=redis:6379
ENV SESSION=default
ENV THREASHOLD=0.5
# jetson-utils log level; success and more verbose levels print the camera URL with its password.
ENV JETSON_LOG_LEVEL=warning
ENV PYTHONPATH="/data:/usr/lib/python3.6/dist-packages/"

# The base image contains no models. Bake SSD-Mobilenet-v2 (COCO, UFF) into the directory
# where detectNet looks for it (/usr/local/bin/networks links to /jetson-inference/data/networks).
# The TensorRT engine is built from it on the first start and cached in the same directory,
# which docker-compose keeps in a named volume.
ARG MODEL_URL=https://github.com/dusty-nv/jetson-inference/releases/download/model-mirror-190618/SSD-Mobilenet-v2.tar.gz
ARG MODEL_SHA256=7e61c5e52eda86537fb0d89fff4c2bd0c0ff997d084ad4cf0b23d46f58a3fc6a
RUN mkdir -p /jetson-inference/data/networks && \
    cd /jetson-inference/data/networks && \
    wget --quiet "${MODEL_URL}" -O SSD-Mobilenet-v2.tar.gz && \
    echo "${MODEL_SHA256}  SSD-Mobilenet-v2.tar.gz" | sha256sum -c - && \
    tar -xzf SSD-Mobilenet-v2.tar.gz && \
    rm SSD-Mobilenet-v2.tar.gz

# tzdata makes the TZ variable from docker-compose take effect (local log times, midnight cutoff).
RUN apt-get update && \
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends tzdata && \
    rm -rf /var/lib/apt/lists/*

RUN python3 -m pip install --upgrade pip

RUN mkdir -p /data/src && \
    touch /data/src/__init__.py

ADD ./objectdetector/requirements.txt /data/src/objectdetector/requirements.txt
RUN python3 -m pip install -r /data/src/objectdetector/requirements.txt

ADD ./objectdetector /data/src/objectdetector
ADD ./core /data/src/core

# cv2 is imported after jetson-inference has loaded its libraries; on aarch64 the static TLS
# space is then used up and "import cv2" fails with "libgomp.so.1: cannot allocate memory in
# static TLS block". Preloading libgomp gives it its TLS block at process start. Set after the
# build steps so they are not affected; it applies to every process in the container (harmless).
# The check fails the build if the library moves, instead of the preload being silently ignored.
RUN test -f /usr/lib/aarch64-linux-gnu/libgomp.so.1
ENV LD_PRELOAD=/usr/lib/aarch64-linux-gnu/libgomp.so.1

# Relative model paths ("networks/...") also resolve from here.
WORKDIR /jetson-inference/data

ENTRYPOINT exec python3 /data/src/objectdetector/__main__.py -i "${SOURCE}" -t ${THREASHOLD} -r ${REDIS_SERVER} -s ${SESSION} -d --delay ${DELAY} --jetson-log-level "${JETSON_LOG_LEVEL}"
