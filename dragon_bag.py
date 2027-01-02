"""Conservative LDPlayer bag reader for the 1280x720 seven-page layout."""
from dataclasses import dataclass
from time import sleep

import numpy as np


RESERVE = 2
TITLE = [15, 88, 80, 53, 43, 80, 57, 86, 84, 15, 50, 85, 73, 92, 4]
SUFFIX = [3, 6, 7, 8, 8, 8, 6, 5, 0, 4, 6, 6, 8, 12, 15, 13, 11, 11, 7, 1, 0, 0]
# Column projections of the white page numeral, independent of dragon artwork.
DIGITS = np.array([
    [0, 0, 2, 4, 5, 8, 14, 15, 13, 0, 0, 0],
    [0, 9, 11, 11, 11, 10, 10, 10, 10, 9, 3, 0],
    [0, 6, 9, 8, 8, 8, 10, 12, 11, 11, 6, 0],
    [2, 6, 7, 9, 8, 5, 13, 15, 15, 12, 4, 3],
    [1, 6, 8, 7, 8, 10, 13, 13, 12, 10, 4, 0],
    [0, 7, 10, 12, 14, 10, 9, 7, 9, 9, 7, 2],
    [0, 5, 6, 7, 8, 13, 14, 12, 11, 9, 4, 0],
])


@dataclass(frozen=True)
class Bag:
    used: int
    capacity: int

    @property
    def free(self):
        return self.capacity - self.used

    @property
    def budget(self):
        return max(0, self.free - RESERVE)

    def summary(self):
        return f"Túi {self.used}/{self.capacity} · Trống {self.free} · Chừa {RESERVE} · Tối đa {self.budget} lượt"


def read_page(im):
    if im is None or im.shape != (720, 1280, 3):
        return None
    title = (im[130:160, 836:986].min(2) > 170).reshape(30, 15, 10).sum((0, 2))
    numbers = (im[608:627, 891:925].min(2) > 170).sum(0)
    if abs(title - TITLE).sum() > 40 or abs(numbers[12:] - SUFFIX).sum() > 6:
        return None
    distances = abs(DIGITS - numbers[:12]).sum(1)
    if distances.min() > 4:
        return None
    page = int(distances.argmin()) + 1
    for x, expected in ((739, page > 1), (1025, page < 7)):
        b, g, r = im[609:621, x-6:x+6].mean((0, 1))
        if bool(b > 170 and g > 160 and r < 145) != expected:
            return None
    slots = []
    for y in (224, 331, 439, 547):
        for x in (719, 906, 1093):
            tile = im[y-40:y+40, x-82:x+82]
            info = (im[y+12:y+44, x-84:x-55].min(2) > 175).sum()
            green = tile[:, :, 1].mean()
            if info >= 135 and (tile.min(2) > 180).sum() > 240:
                slots.append("used")
            elif tile[:, :, 2].max() < 35 and 99 <= green <= 110:
                slots.append("free")
            elif page == 7 and green < 53 and tile[:, :, 2].max() < 25:
                slots.append("locked")
            elif page == 7 and len(slots) == 11 and (im[541:553, 1088:1100].min(2) > 210).sum() > 90:
                slots.append("locked")
            else:
                return None
    return page, tuple(slots)


def scan_bag(adb, serial, cancelled=lambda: False, *, close=False):
    """Read each page twice. Never tap a slot, upgrade, or sale control."""
    def check():
        if cancelled():
            raise ValueError("Đã hủy quét túi.")

    def stable(expected=None):
        previous = None
        for _ in range(5):
            check()
            result = read_page(adb.capture_screen(serial))
            if result and result == previous and (expected is None or result[0] == expected):
                return result
            previous = result
            sleep(0.12)
        raise ValueError("Mở Túi chứa rồng 1280×720, 7 trang và quét lại.")

    def tap(x, y=615):
        check()
        adb.tap(serial, x, y, jitter_px=0)
        sleep(0.25)

    page, slots = stable()
    if page != 1:
        tap(739)
        page, slots = stable(1)
    all_slots = list(slots)
    for page in range(2, 8):
        tap(1025)
        _, slots = stable(page)
        all_slots.extend(slots)
    used, free = all_slots.count("used"), all_slots.count("free")
    if all_slots != ["used"] * used + ["free"] * free + ["locked"] * (84-used-free):
        raise ValueError("Thứ tự ô túi bất thường. Hãy kiểm tra lại.")
    bag = Bag(used, used + free)
    if close and bag.budget:
        tap(1175, 144)
    else:
        tap(739)
        stable(1)
    return bag
