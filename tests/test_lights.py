import sys
import time
from unittest import mock

from src.lightcontrol.lights import NA_GPIO, Timer, gpioOutput


def wait_until(condition, timeout=2.0):
    deadline = time.time() + timeout
    while not condition() and time.time() < deadline:
        time.sleep(0.005)
    return condition()


def test_gpio_output_without_pin_does_not_import_gpio():
    with mock.patch.dict(sys.modules, {"Jetson": None, "Jetson.GPIO": None}):
        assert gpioOutput(NA_GPIO) is None


def test_gpio_output_drives_given_pin():
    gpio = mock.MagicMock()
    jetson = mock.MagicMock(GPIO=gpio)
    with mock.patch.dict(sys.modules, {"Jetson": jetson, "Jetson.GPIO": gpio}):
        setLights = gpioOutput(12)
        setLights(True)
        setLights(False)

    gpio.setmode.assert_called_once_with(gpio.BOARD)
    gpio.setup.assert_called_once_with(12, gpio.OUT, initial=gpio.LOW)
    assert gpio.output.call_args_list == [mock.call(12, gpio.HIGH), mock.call(12, gpio.LOW)]


def test_timer_without_output_logs_on_and_off():
    log = []
    timer = Timer(2, setLights=None, log=log.append, tick=0.01)

    timer.start()
    assert wait_until(lambda: log == ["Lights on!", "Lights off!"])
    assert not timer.thread.is_alive()


def test_timer_switches_output_on_then_off():
    outputs = []
    timer = Timer(2, setLights=outputs.append, log=lambda _: None, tick=0.01)

    timer.start()
    assert wait_until(lambda: outputs == [True, False])


def test_timer_start_while_on_extends_period_in_same_thread():
    outputs = []
    timer = Timer(20, setLights=outputs.append, log=lambda _: None, tick=0.01)

    timer.start()
    assert wait_until(lambda: timer.currentPeriod < 15)
    thread = timer.thread
    timer.start()

    assert timer.thread is thread
    assert timer.currentPeriod > 15
    assert wait_until(lambda: outputs == [True, False])


def test_timer_stop_switches_off_and_joins():
    outputs = []
    timer = Timer(1000, setLights=outputs.append, log=lambda _: None, tick=0.01)

    timer.start()
    assert wait_until(lambda: outputs == [True])
    timer.stop()

    assert outputs == [True, False]
    assert not timer.thread.is_alive()


def test_timer_stop_before_start_is_noop():
    Timer(5, setLights=None, log=lambda _: None).stop()


def test_gpio_output_release_switches_off_and_keeps_pin_driven_low():
    gpio = mock.MagicMock()
    with mock.patch.dict(sys.modules, {"Jetson": mock.MagicMock(GPIO=gpio), "Jetson.GPIO": gpio}):
        output = gpioOutput(12)
        output(True)
        output.release()

    assert gpio.output.call_args_list[-1] == mock.call(12, gpio.LOW)
    gpio.cleanup.assert_not_called()  # unexporting would leave the relay input undriven
