import pytest

from scfm.policy.shared import alarm, deployable, fuel, stock, status
from scfm.state.tri import UNKNOWN, UNSUPPORTED, Known


def shape(led):
    return led.color, led.pattern


STATUS = [
    ("NOMINAL", ("green", "solid")), ("OFF", ("off", "solid")),
    ("MINOR_ON", ("amber", "solid")), ("MINOR_FLASHING", ("amber", "slow")),
    ("MAJOR_ON", ("red", "solid")), ("MAJOR_FLASHING", ("red", "fast")),
]


@pytest.mark.parametrize("name,expected", STATUS)
def test_status_severity(name, expected):
    led = status("shld", Known(name))
    assert shape(led) == expected
    assert "shld" in led.reason and name in led.reason


@pytest.mark.parametrize("name,expected", STATUS)
def test_alarm_severity_is_status_with_nominal_dark(name, expected):
    expected = ("off", "solid") if name == "NOMINAL" else expected
    assert shape(alarm("prox", Known(name))) == expected


@pytest.mark.parametrize("fn", [status, alarm])
def test_severity_unknown_and_unsupported_are_off_and_say_which(fn):
    assert shape(fn("prox", UNKNOWN)) == ("off", "solid") and "unknown" in fn("prox", UNKNOWN).reason
    assert shape(fn("prox", UNSUPPORTED)) == ("off", "solid")
    assert "unsupported" in fn("prox", UNSUPPORTED).reason


@pytest.mark.parametrize("fn", [status, alarm])
def test_an_unrecognised_enum_name_is_off_not_a_crash(fn):
    led = fn("prox", Known("SOMETHING_NEW"))
    assert shape(led) == ("off", "solid") and "SOMETHING_NEW" in led.reason


@pytest.mark.parametrize("name,expected", [
    ("DEPLOYED", ("green", "solid")), ("DEPLOYING", ("alt", "fast")),
    ("RETRACTING", ("alt", "fast")), ("RETRACTED", ("off", "solid")),
])
def test_deployable(name, expected):
    led = deployable("gear", Known(name))
    assert shape(led) == expected and "gear" in led.reason and name in led.reason


def test_deployable_unknown_unsupported_off():
    assert shape(deployable("gear", UNKNOWN)) == ("off", "solid")
    assert "unsupported" in deployable("gear", UNSUPPORTED).reason


@pytest.mark.parametrize("value,expected", [
    (1.0, ("green", "solid")), (0.9, ("green", "solid")), (0.2501, ("green", "solid")),
    (0.25, ("amber", "slow")), (0.10, ("amber", "slow")),
    (0.0999, ("red", "fast")), (0.01, ("red", "fast")),
    (1.0001, ("off", "solid")), (5000.0, ("off", "solid")),
])
def test_fuel_bands(value, expected):
    assert shape(fuel("quantum_fuel", Known(value))) == expected


def test_fuel_wrong_scale_says_so():
    assert "unexpected scale" in fuel("quantum_fuel", Known(80.0)).reason


def test_fuel_unknown_and_unsupported_are_off():
    assert shape(fuel("q", UNKNOWN)) == ("off", "solid")
    assert "unsupported" in fuel("q", UNSUPPORTED).reason


@pytest.mark.parametrize("n,expected", [
    (0, ("red", "slow")), (1, ("amber", "solid")), (2, ("amber", "solid")),
    (3, ("green", "solid")), (40, ("green", "solid")),
])
def test_stock(n, expected):
    led = stock("decoys", Known(n))
    assert shape(led) == expected and "decoys" in led.reason and str(n) in led.reason


def test_stock_unknown_and_unsupported_are_off():
    assert shape(stock("decoys", UNKNOWN)) == ("off", "solid")
    assert "unsupported" in stock("decoys", UNSUPPORTED).reason
