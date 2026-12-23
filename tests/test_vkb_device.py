import subprocess
import sys

import pytest

from scfm.vkb.device import LedWriter, enumerate_vkb, feature_report_ids
from scfm.vkb.protocol import MAX_CONFIGS, Bicolor, Pattern, bicolor, build_report


class FakeSink:
    """Stands in for a HID handle: records the reports it is sent."""
    def __init__(self, fail=False):
        self.sent, self.fail = [], fail

    def send_feature_report(self, data):
        if self.fail:
            return -1
        self.sent.append(bytes(data))
        return len(data)


def led(i, color=Bicolor.GREEN):
    return bicolor(i, color, Pattern.CONSTANT)


def test_first_write_sends_everything():
    sink = FakeSink()
    LedWriter(sink).apply([led(10), led(11)])
    assert sink.sent == [build_report([led(10), led(11)])]


def test_unchanged_leds_are_not_resent():
    sink = FakeSink()
    w = LedWriter(sink)
    w.apply([led(10), led(11)])
    w.apply([led(10), led(11)])
    assert len(sink.sent) == 1


def test_only_changed_leds_are_sent():
    sink = FakeSink()
    w = LedWriter(sink)
    w.apply([led(10), led(11)])
    w.apply([led(10), led(11, Bicolor.RED)])
    assert sink.sent[-1] == build_report([led(11, Bicolor.RED)])


def test_large_updates_are_split_into_several_reports():
    sink = FakeSink()
    LedWriter(sink).apply([led(i) for i in range(MAX_CONFIGS + 3)])
    assert len(sink.sent) == 2


def test_failed_send_is_retried_next_time():
    sink = FakeSink(fail=True)
    w = LedWriter(sink)
    assert w.apply([led(10)]) is False
    sink.fail = False
    assert w.apply([led(10)]) is True
    assert sink.sent == [build_report([led(10)])]


def test_reset_forgets_state_so_a_reconnect_resends_all():
    sink = FakeSink()
    w = LedWriter(sink)
    w.apply([led(10)])
    w.reset()
    w.apply([led(10)])
    assert len(sink.sent) == 2


def test_enumerate_filters_vkb_and_names_known_pids():
    raw = [
        {"vendor_id": 0x231D, "product_id": 0x0200, "path": b"p1", "product_string": "VKBsim Gladiator EVO R",
         "serial_number": "", "usage_page": 1, "usage": 4, "interface_number": 0, "release_number": 0x0208},
        {"vendor_id": 0x046D, "product_id": 0xC52B, "path": b"p2", "product_string": "Mouse",
         "serial_number": "", "usage_page": 1, "usage": 2, "interface_number": 0, "release_number": 1},
    ]
    [d] = enumerate_vkb(raw)
    assert (d.path, d.pid, d.known_as, d.release) == (b"p1", 0x0200, "Gladiator EVO R", 0x0208)


# ---- HID report descriptor: which feature report IDs does an interface have ----

def test_feature_report_ids_found_in_a_descriptor():
    desc = bytes([
        0x05, 0x01, 0x09, 0x04, 0xA1, 0x01,   # usage page desktop, usage joystick, collection
        0x85, 0x01, 0x09, 0x30, 0x81, 0x02,   # report id 1, input
        0x85, 0x59, 0x09, 0x01, 0xB1, 0x02,   # report id 0x59, FEATURE  <- the LED report
        0x85, 0x5A, 0x09, 0x01, 0x91, 0x02,   # report id 0x5A, output (not a feature)
        0xC0,
    ])
    assert feature_report_ids(desc) == {0x59}


def test_multibyte_items_are_skipped_correctly():
    # a 2-byte logical max (0x26 ff 00) must not be read as a report-id item
    desc = bytes([0x26, 0xFF, 0x00, 0x85, 0x59, 0xB1, 0x02])
    assert feature_report_ids(desc) == {0x59}


@pytest.mark.parametrize("module", ["scfm.vkb.device", "scfm.display.xeneon"])
def test_hid_is_imported_with_the_module_not_later_in_a_worker(module):
    """hid binds itself to the thread that imports it; when that thread ends, macOS crashes."""
    code = f"import sys, {module}; sys.exit('hid' not in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0
