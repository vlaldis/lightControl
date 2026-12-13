import time
from datetime import datetime
from threading import Thread

import argparse

from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError

from src.lightcontrol.rules import DEFAULT_MIN_AREA, relevantObjects
from src.core.redisclient import RedisClient
from src.core.nighttime import NightTime

NA_GPIO = -1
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
print(args)

if args.control_pin > NA_GPIO:
    import Jetson.GPIO as GPIO

    GPIO.setmode(GPIO.BOARD)
    pin = args.control_pin
    GPIO.setup(pin, GPIO.OUT)

# objects of interes
OOI = ['person', 'car', 'bicycle']


def hasRelevantObject(detections):
    return len(relevantObjects(detections, OOI, args.min_area, log=debug)) > 0


def debug(text):
    if args.debug:
        print("{}: {}".format(datetime.utcnow(), text))

def wait_routine(nightTime):
    secondsTillNight = nightTime.secondsTillNight()
    delay = secondsTillNight if secondsTillNight < hour  else hour
    debug("Hey, it's a day! I'll take a nap for {0} seconds ...".format(delay))
    time.sleep(delay)

class Timer:
    def __init__(self, defaultPeriodInSeconds, gpio):
        self.defaultPeriod = defaultPeriodInSeconds
        self.currentPeriod = self.defaultPeriod
        self.gpio = gpio
        self.running = False
        self.thread = None
        if self.gpio > NA_GPIO:
           GPIO.setup(self.gpio, GPIO.OUT)

    def run(self):
        debug("Lights on!")
        self.set_output(GPIO.HIGH)
        while self.running and self.currentPeriod:
            time.sleep(1)
            self.currentPeriod -= 1
        self.set_output(GPIO.LOW)
        debug("Lights off!")

    def start(self):
        self.running = True
        self.currentPeriod = self.defaultPeriod

        if self.thread is None or not self.thread.is_alive():
            self.thread = Thread(target=self.run, args=())
            self.thread.daemon = True
            self.thread.start()

    def stop(self):
        self.running = False
        self.currentPeriod = 0
        if self.thread:
            self.thread.join()            
        pass

    def set_output(self, value):
        if self.gpio > NA_GPIO:
            GPIO.output(pin, value)

def closeSubscription(subscription):
    if subscription is not None:
        subscription.close()
    return None


def main():
    timer = Timer(args.period, args.control_pin)
    redis = RedisClient(args.redis_server)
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
                print("Redis connection lost: {}. Reconnecting in {} s.".format(e, RECONNECT_DELAY))
                subscription = closeSubscription(subscription)
                time.sleep(RECONNECT_DELAY)
                continue

            if hasRelevantObject(detections):
                debug("Relevant object detected: {}".format(detections))
                timer.start()

    except Exception as e:
        print(str(e))
    finally:
        debug("Exiting...")
        closeSubscription(subscription)
        timer.stop()


if __name__ == '__main__':
    main()
