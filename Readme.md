# Light control using person/car detection

I'm pissed by motion sensor triggered by cats, birds and hedgehogs. Lights are going crazy during night.

I'll be using security camera to switch on lights when **person** OR **car** is detected.

Solution is designed to run on Nvidia Jetson Nano due to its computing abilities.


## Why?
**Because Why NOT?**

## Modules

### Camera source
```
usage: . [-h] [-i http://my.video.source.com/] [-f N] [-r server:port] [-s session-name] [-d]

Parse video input to separate frames.

optional arguments:
  -h, --help            show this help message and exit
  -i http://my.video.source.com/, --input http://my.video.source.com/
                        Source can be id of connected web camera or stream URL. Default '0' (internal web camera id).
  -f N, --fps N         Framerate per second. Default 1.
  -r server:port, --redis-server server:port
                        URL to redis server. Default 'redis:6379'.
  -s session-name, --session session-name
                        Session identification. Frames will be stored in redis under session-name:key. Default 'default'.
  -d, --debug           Write debug messages to console.
```

### Object detector

`src/objectdetector` detects objects with NVIDIA [jetson-inference](https://github.com/dusty-nv/jetson-inference)
`detectNet` (`ssd-mobilenet-v2` on TensorRT, FP16) and decodes the camera stream in hardware. It stores each processed
frame (JPEG) and its detections in Redis and publishes the detections on `<session>:detections`.

Run it with docker-compose on the Jetson (JetPack 4.6):

```
cd deploy
cp .example.env .env      # then set CAMERA_SOURCE
docker-compose up -d --build
docker logs -f objectdetector
```

**First start is slow.** TensorRT builds an engine for the Jetson from the model, which takes several minutes;
no detections are made meanwhile. The engine is cached in the docker volume `jetson-networks`, so later starts take
seconds. A TensorRT/JetPack upgrade rebuilds the engine automatically (the engine file name contains the TensorRT
version). **After changing the model in the image, remove the volume**, otherwise the old volume content hides the
new model: stop the service and run `docker volume rm deploy_jetson-networks`.

The log prints average capture, inference and store times (and inference FPS) every 100 frames; with `-d` every frame
is logged. Set `DELAY` to `0` to measure the maximum throughput.

### Light control

`src/lightcontrol` subscribes to `<session>:detections` and switches the lights on (GPIO pin HIGH) for `PERIOD` seconds
when a person, car or bicycle is detected at night. Objects smaller than `MIN_AREA` of the image are ignored.

It runs as the `lightcontrol` service in docker-compose. Set the pin in `deploy/.env`:

```
LIGHT_CONTROL_PIN=<board-pin>   # physical pin number on the 40-pin header (BOARD numbering)
```

The container gets GPIO access without privileged mode: Jetson.GPIO 2.0.21 uses sysfs, so `/sys/class/gpio` and the
GPIO controller `/sys/devices/6000d000.gpio` are mounted, AppArmor is unconfined for the container and
`JETSON_MODEL_NAME=JETSON_NANO` replaces the board detection. On `docker stop` the lights are switched off and the pin
stays an output driven LOW (it is not released, so a relay without a pull-down cannot float on).

If GPIO access fails, mount `/sys/devices:/sys/devices` instead of the controller directory; as a last resort add
`privileged: true` to the `lightcontrol` service.
