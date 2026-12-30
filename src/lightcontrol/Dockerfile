# lightcontrol: switches the lights (GPIO) when objectdetector publishes a person/car/bicycle.
# No GPU needed, so a plain multi-arch Python 3.6 image is enough (arm64 on the Jetson).
FROM python:3.6-slim

ENV REDIS_SERVER=redis:6379 \
    SESSION=default \
    CONTROL_PIN=-1 \
    PERIOD=5 \
    MIN_AREA=0.004 \
    PYTHONPATH=/data \
    PYTHONUNBUFFERED=1

RUN mkdir -p /data/src && touch /data/src/__init__.py

COPY ./lightcontrol/requirements.txt /data/src/lightcontrol/requirements.txt
RUN python3 -m pip install --no-cache-dir -r /data/src/lightcontrol/requirements.txt

COPY ./core /data/src/core
COPY ./lightcontrol /data/src/lightcontrol

# exec: python gets SIGTERM from docker stop and switches the lights off before exiting.
ENTRYPOINT exec python3 /data/src/lightcontrol/__main__.py -r "${REDIS_SERVER}" -s "${SESSION}" -c "${CONTROL_PIN}" -p "${PERIOD}" --min-area "${MIN_AREA}" -d
