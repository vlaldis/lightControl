import signal
import time
from datetime import datetime

import argparse

from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError

from src.lightcontrol.rules import DEFAULT_MIN_AREA, relevantObjects
from src.core.credentials import maskArgs, maskCredentials
from src.core.redisclient import RedisClient
from src.core.nighttime import NightTime
from src.lightcontrol.lights import NA_GPIO, Timer, gpioOutput

hour = 3600 # seconds
RECONNECT_DELAY = 5  # seconds

parser = argparse.ArgumentParser(description="Turn on lights if person/car/bicycle is detected.")
parser.add_argument('-r', '--redis-server', metavar='server:port', type=str, default='redis:6379',
                    help="URL to redis server. Default 'redis:6379'.")
parser.add_argument('-s', '--session', metavar='session-name', type=str, default='default',
                    help="Session identification. Frames will be stored in redis under 'session-name:key'."
                    "Default 'default'.")
parser.add_argument('-d', '--debug', action='store_true', help="Write debug messages to console.")
parser.add_argument('-p', '--period', type=int, default=5, help="For how long should be the lights on.")
parser.add_argument('--max-age', type=float, default=5.0,
                    help="Ignore detections older than this many seconds. Default 5.0.")
parser.add_argument('--min-area', type=float, default=DEFAULT_MIN_AREA,
                    help="Ignore objects whose box covers less than this fraction of the image. "
                    "Default {} ({:g} %%).".format(DEFAULT_MIN_AREA, DEFAULT_MIN_AREA * 100))
parser.add_argument('-c', '--control-pin', metavar='N', type=int, default=NA_GPIO,
                    help='Pin for light control. Value specifies output GPIO. \
                        If set to High, lights are on. Default {0} (do not use).'.format(NA_GPIO))

args = parser.parse_args()
print("Arguments:")
print(maskArgs(args))

# objects of interes
OOI = ['person', 'car', 'bicycle']


def hasRelevantObject(detections):
    return len(relevantObjects(detections, OOI, args.min_area, log=debug)) > 0


def debug(text):
    if args.debug:
        print("{}: {}".format(datetime.now(), text))

def wait_routine(nightTime):
    secondsTillNight = nightTime.secondsTillNight()
    delay = secondsTillNight if secondsTillNight < hour  else hour
    debug("Hey, it's a day! I'll take a nap for {0} seconds ...".format(delay))
    time.sleep(delay)


def stopOnSigterm(signum, frame):
    # docker stop sends SIGTERM; exiting this way runs main()'s finally block (lights off, pin left LOW).
    raise SystemExit(0)


def closeSubscription(subscription):
    if subscription is not None:
        subscription.close()
    return None


def main():
    signal.signal(signal.SIGTERM, stopOnSigterm)
    output = gpioOutput(args.control_pin)
    timer = Timer(args.period, output, log=debug)
    redis = RedisClient(args.redis_server, session=args.session)
    nightTime = NightTime()
    subscription = None

    try:
        while True:
            if not nightTime.isNight():
                # Unsubscribe so no detections pile up while sleeping through the day.
                subscription = closeSubscription(subscription)
                wait_routine(nightTime)
                continue

            try:
                if subscription is None:
                    subscription = redis.subscribeDetections()
                    debug("Subscribed to '{}'.".format(redis.detectionsChannel))

                # Blocks until a detection arrives (or 1 s passes, to re-check night time).
                detections = subscription.next(timeout=1.0, maxAge=args.max_age)
            except (RedisConnectionError, RedisTimeoutError) as e:
                print("Redis connection lost: {}. Reconnecting in {} s.".format(maskCredentials(e), RECONNECT_DELAY))
                subscription = closeSubscription(subscription)
                time.sleep(RECONNECT_DELAY)
                continue

            if hasRelevantObject(detections):
                debug("Relevant object detected: {}".format(detections))
                timer.start()

    except Exception as e:
        print(maskCredentials(e))
    finally:
        debug("Exiting...")
        closeSubscription(subscription)
        timer.stop()
        if output is not None:
            output.release()


if __name__ == '__main__':
    main()
