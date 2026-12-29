"""Light switching: GPIO output and the timer that keeps the lights on.

Importable without Jetson.GPIO; the GPIO module is imported only when a pin is used.
"""
import time
from threading import Thread

NA_GPIO = -1


class GpioOutput:
    """Callable switching `pin` HIGH (lights on) / LOW (off); release() switches the lights off for good."""

    def __init__(self, gpio, pin):
        self.gpio = gpio
        self.pin = pin
        # The pin stays exported after a previous run (see release()); re-using it is expected.
        gpio.setwarnings(False)
        gpio.setmode(gpio.BOARD)
        gpio.setup(pin, gpio.OUT, initial=gpio.LOW)

    def __call__(self, on):
        self.gpio.output(self.pin, self.gpio.HIGH if on else self.gpio.LOW)

    def release(self):
        # Deliberately no GPIO.cleanup(): unexporting returns the pin to its special function (e.g. I2S/PWM),
        # so nothing drives it LOW any more and a relay without a pull-down could switch the lights on.
        self.gpio.output(self.pin, self.gpio.LOW)


def gpioOutput(pin):
    """Return a GpioOutput for `pin`, or None if no pin is set."""
    if pin <= NA_GPIO:
        return None

    import Jetson.GPIO as GPIO

    return GpioOutput(GPIO, pin)


class Timer:
    """Keeps the lights on for `defaultPeriodInSeconds`; start() while on extends the period.

    `setLights(on)` drives the output; None means no output (only "Lights on!/off!" is logged).
    """

    def __init__(self, defaultPeriodInSeconds, setLights=None, log=print, tick=1.0):
        self.defaultPeriod = defaultPeriodInSeconds
        self.currentPeriod = self.defaultPeriod
        self.setLights = setLights
        self.log = log
        self.tick = tick  # seconds per period unit
        self.running = False
        self.thread = None

    def run(self):
        self.log("Lights on!")
        self.set_output(True)
        while self.running and self.currentPeriod:
            time.sleep(self.tick)
            self.currentPeriod -= 1
        self.set_output(False)
        self.log("Lights off!")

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

    def set_output(self, on):
        if self.setLights is not None:
            self.setLights(on)
