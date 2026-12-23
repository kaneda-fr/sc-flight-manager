"""VKB devices over HID: enumeration, the LED interface, a diffing LED writer."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

# At the top on purpose: importing hid ties it to the importing thread's run loop (macOS). Imported later, in a
# worker thread, it crashes the process once that thread has ended.
import hid

from scfm.vkb.inventory import VID, identify
from scfm.vkb.protocol import MAX_CONFIGS, REPORT_ID, LedConfig, build_report


@dataclass(frozen=True)
class HidInfo:
    path: bytes
    pid: int
    product: str
    serial: str
    usage_page: int
    usage: int
    interface: int
    release: int            # bcdDevice; may carry the firmware version
    known_as: str | None    # name from the MobiFlight-derived PID table


def enumerate_vkb(raw: Iterable[dict] | None = None) -> list[HidInfo]:
    """Every VKB HID interface. ``raw`` is for tests (hid.enumerate() dicts)."""
    if raw is None:
        raw = hid.enumerate(VID)
    out = []
    for d in raw:
        if d.get("vendor_id") != VID:
            continue
        out.append(HidInfo(
            path=d["path"], pid=d["product_id"], product=d.get("product_string") or "",
            serial=d.get("serial_number") or "", usage_page=d.get("usage_page", 0),
            usage=d.get("usage", 0), interface=d.get("interface_number", -1),
            release=d.get("release_number", 0), known_as=identify(VID, d["product_id"]),
        ))
    return out


def feature_report_ids(descriptor: bytes) -> set[int]:
    """Report IDs used by Feature items in a HID report descriptor.

    The LED interface is the one whose descriptor declares feature report 0x59
    (§2.7). Short items only; long items (0xFE) are skipped.
    """
    ids: set[int] = set()
    current = 0
    i = 0
    while i < len(descriptor):
        prefix = descriptor[i]
        if prefix == 0xFE:                      # long item: FE, size, tag, data
            i += 3 + (descriptor[i + 1] if i + 1 < len(descriptor) else 0)
            continue
        size = (0, 1, 2, 4)[prefix & 0x03]
        data = int.from_bytes(descriptor[i + 1:i + 1 + size], "little")
        kind, tag = (prefix >> 2) & 0x03, prefix >> 4
        if kind == 1 and tag == 0x8:            # global: Report ID
            current = data
        elif kind == 0 and tag == 0xB:          # main: Feature
            ids.add(current)
        i += 1 + size
    return ids


def has_led_report(descriptor: bytes) -> bool:
    return REPORT_ID in feature_report_ids(descriptor)


class LedWriter:
    """Sends only LEDs whose config changed since the last successful send.

    ``sink`` is anything with send_feature_report(bytes) -> int (a hid.device).
    Blink is firmware-driven, so nothing here runs on a timer (§4).
    """

    def __init__(self, sink) -> None:
        self._sink = sink
        self._sent: dict[int, LedConfig] = {}

    def apply(self, configs: Iterable[LedConfig]) -> bool:
        changed = [c for c in configs if self._sent.get(c.led_id) != c]
        for start in range(0, len(changed), MAX_CONFIGS):
            batch = changed[start:start + MAX_CONFIGS]
            if self._sink.send_feature_report(build_report(batch)) < 0:
                return False                    # not recorded: retried next apply
            self._sent.update((c.led_id, c) for c in batch)
        return True

    def reset(self) -> None:
        """Forget what was sent, e.g. after a reconnect or a device power cycle."""
        self._sent.clear()


def open_device(path: bytes):
    dev = hid.device()
    dev.open_path(path)
    return dev


@dataclass(frozen=True)
class ScannedDevice:
    info: HidInfo
    feature_reports: list[int] | str   # report IDs, or why the descriptor was unreadable

    @property
    def led_interface(self) -> bool:
        return isinstance(self.feature_reports, list) and REPORT_ID in self.feature_reports


def scan_devices() -> list[ScannedDevice]:
    """Every VKB interface, with the feature reports its descriptor declares."""
    out = []
    for d in enumerate_vkb():
        try:
            dev = open_device(d.path)
            try:
                features: list[int] | str = sorted(feature_report_ids(bytes(dev.get_report_descriptor())))
            finally:
                dev.close()
        except Exception as e:  # noqa: BLE001 - surfaced to the user, not fatal
            features = f"could not read descriptor: {e}"
        out.append(ScannedDevice(d, features))
    return out
