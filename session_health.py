"""Session limits and read-only diagnostics. Never send game input."""
from dataclasses import dataclass
from pathlib import Path
from statistics import median
from time import monotonic

from vision import VisionEngine


def limit_reason(config, started, requests, completed, now):
    stop = config.get("auto_stop", {})
    if not stop.get("enabled"):
        return ""
    minutes = int(stop.get("max_minutes", 0) or 0)
    limit = int(stop.get("max_breeds", 0) or 0)
    if limit and max(requests, completed) >= limit:
        return f"Đã dùng hết {limit} lượt lai. Dừng và tạo phiên mới nếu muốn chạy tiếp."
    if minutes and started and now - started >= minutes * 60:
        return f"Đã đạt giới hạn {minutes} phút."
    return ""


@dataclass(frozen=True)
class Probe:
    width: int
    height: int
    latency_ms: int
    screen: str
    buttons: tuple[str, ...]


class _Reader:
    def __init__(self, capture):
        self.capture_screen = capture


def inspect_display(adb, serial, templates: Path):
    """Take three frames, keeping only non-identifying measurements."""
    vision = VisionEngine(reference_size=(1330, 761), adb=_Reader(adb.capture_screen), adb_serial=serial)
    vision.economy_mode = True
    costs = []
    for _ in range(3):
        t = monotonic()
        frame, rect = vision.capture_window()
        costs.append((monotonic() - t) * 1000)
    found = []
    for key in ("dust_confirm", "dust", "keep", "sell", "bless", "start_breed"):
        result = vision.find_template(templates / f"btn_{key}.png", threshold=.72,
                                      screen_bgr=frame, rect=rect)
        if result.found:
            found.append(key)
    if "dust_confirm" in found:
        screen = "Đang xác nhận hóa bụi"
    elif "dust" in found:
        screen = "Kho hóa bụi"
    elif "keep" in found and ("sell" in found or "bless" in found):
        screen = "Kết quả lai"
    elif "start_breed" in found:
        screen = "Bảng lai"
    else:
        screen = "Chưa nhận diện được bảng lai hoặc kho"
    return Probe(rect.width, rect.height, round(median(costs)), screen, tuple(found))
