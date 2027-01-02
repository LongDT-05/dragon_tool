"""
vision.py - Engine thị giác OpenCV v3.0 (Đa màn hình + Tự động Co Giãn Ảnh Mẫu)
Nâng cấp v3.0:
- Hỗ trợ mọi kích thước cửa sổ LDPlayer (nhỏ, lớn, fullscreen) nhờ tự động co giãn
  (auto-scale) ảnh mẫu theo tỷ lệ so với kích thước lúc chụp mẫu (reference_window_size).
- Hỗ trợ đa màn hình (2–3 màn hình, kể cả tọa độ âm) thông qua virtual screen mss.monitors[0].
- Xếp hạng Top-N ảnh mẫu và tính frame_diff phát hiện chạm đáy danh sách.
"""

from __future__ import annotations
from typing import Iterator
from collections import OrderedDict

import ctypes
import sys
import time
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

try:
    import mss
except ImportError:
    mss = None

try:
    import pygetwindow as gw
except ImportError:
    gw = None


def enable_windows_dpi_awareness() -> None:
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def imread_unicode(path: str | Path) -> Optional[np.ndarray]:
    p = Path(path)
    if not p.is_file():
        return None
    try:
        data = np.fromfile(str(p), dtype=np.uint8)
        return cv2.imdecode(data, cv2.IMREAD_COLOR)
    except Exception:
        return None


def imwrite_unicode(path: str | Path, img: np.ndarray) -> bool:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    ext = p.suffix or ".png"
    try:
        ok, buf = cv2.imencode(ext, img)
        if not ok:
            return False
        buf.tofile(str(p))
        return True
    except Exception:
        return False


def compute_frame_similarity(img_a: np.ndarray, img_b: np.ndarray) -> float:
    """Độ tương đồng cấu trúc (0.0 -> 1.0) sau khi làm mờ nhẹ để bỏ qua hiệu ứng rồng thở/nhấp nháy."""
    if img_a is None or img_b is None or img_a.shape != img_b.shape:
        return 0.0
    ga = cv2.GaussianBlur(cv2.cvtColor(img_a, cv2.COLOR_BGR2GRAY), (5, 5), 0)
    gb = cv2.GaussianBlur(cv2.cvtColor(img_b, cv2.COLOR_BGR2GRAY), (5, 5), 0)
    res = cv2.matchTemplate(ga, gb, cv2.TM_CCOEFF_NORMED)
    return float(res[0, 0])


def compute_frame_diff(img_a: np.ndarray, img_b: np.ndarray) -> float:
    if img_a is None or img_b is None or img_a.shape != img_b.shape:
        return 999.0
    diff = cv2.absdiff(img_a, img_b)
    return float(np.mean(diff))


@dataclass
class WindowRect:
    left: int
    top: int
    width: int
    height: int
    found_window: bool = False
    title: str = ""

    def rel_to_abs(self, rx: float, ry: float) -> Tuple[int, int]:
        return (
            int(self.left + self.width * rx),
            int(self.top + self.height * ry),
        )

    def abs_to_rel(self, x: int, y: int) -> Tuple[float, float]:
        rx = (x - self.left) / max(1, self.width)
        ry = (y - self.top) / max(1, self.height)
        return (
            round(max(0.0, min(1.0, rx)), 4),
            round(max(0.0, min(1.0, ry)), 4),
        )

    def roi_rel_to_local_px(self, roi_rel: List[float]) -> Tuple[int, int, int, int]:
        x1 = max(0, int(self.width * roi_rel[0]))
        y1 = max(0, int(self.height * roi_rel[1]))
        x2 = min(self.width, int(self.width * roi_rel[2]))
        y2 = min(self.height, int(self.height * roi_rel[3]))
        return x1, y1, x2, y2


@dataclass
class MatchResult:
    found: bool
    name: str = ""
    score: float = 0.0
    x: int = 0
    y: int = 0
    w: int = 0
    h: int = 0
    category: str = ""


class AdbFrameUnavailable(RuntimeError):
    """The current display cannot be verified. Old frames must not be reused."""


# ADB landscape coordinates, not LDPlayer window coordinates.
_ADB_BUTTON_BOUNDS = {
    "btn_keep.png": (.35, .43, .59, .61),
    "btn_sell.png": (.16, .43, .40, .61),
    "btn_bless.png": (.36, .48, .64, .69),
    "btn_start_breed.png": (.34, .41, .62, .66),
    "btn_dust.png": (.23, .38, .52, .64),
    "btn_dust_confirm.png": (.44, .47, .76, .73),
    "btn_dust_bottle.png": (.17, .02, .39, .24),
}


class VisionEngine:
    def __init__(
        self,
        window_title_keyword: str = "AUTO",
        use_color_check: bool = True,
        reference_size: Optional[Tuple[int, int]] = None,
        dragon_reference_size: Optional[Tuple[int, int]] = None,
        auto_scale: bool = True,
        adb: Optional[object] = None,
        adb_serial: str = "",
        dragon_capture_source: str = "windows",
        parent_template_meta: Optional[Dict[str, Dict[str, int | str]]] = None,
    ):
        enable_windows_dpi_awareness()
        self.window_title_keyword = window_title_keyword
        self.use_color_check = use_color_check
        self.reference_size = reference_size or (0, 0)
        self.dragon_reference_size = dragon_reference_size or (0, 0)
        self.auto_scale = auto_scale
        self.adb = adb
        self.adb_serial = adb_serial
        self.dragon_capture_source = dragon_capture_source
        self.parent_template_meta = dict(parent_template_meta or {})
        self._template_cache = OrderedDict()
        self._scaled_cache = OrderedDict()
        self._watch_sample = None
        self._confirmed_scales: Dict[Tuple[str, int, int], float] = {}
        self._capture_local = threading.local()
        self.economy_mode = False

    @property
    def _sct(self):
        """Keep Windows capture handles on their owning thread, never on ADB."""
        if mss is None or self.is_adb_mode:
            return None
        if not hasattr(self._capture_local, "session"):
            factory = getattr(mss, "MSS", None) or mss.mss
            self._capture_local.session = factory()
        return self._capture_local.session

    @property
    def is_adb_mode(self) -> bool:
        return self.adb is not None and bool(self.adb_serial)

    def adjust_rel_point(self, rx: float, ry: float) -> Tuple[float, float]:
        """Tự động bù trừ thanh tiêu đề & thanh bên LDPlayer (~36px) khi chuyển sang chạy ngầm ADB."""
        if not self.is_adb_mode:
            return rx, ry
        ref_w, ref_h = self.reference_size
        if ref_w < 600 or ref_h < 400:
            return rx, ry
        inner_w = max(200.0, float(ref_w) - 36.0)
        inner_h = max(200.0, float(ref_h) - 36.0)
        adj_x = max(0.01, min(0.99, (rx * ref_w) / inner_w))
        adj_y = max(0.01, min(0.99, (ry * ref_h - 36.0) / inner_h))
        return round(adj_x, 4), round(adj_y, 4)

    def adjust_roi(self, roi_rel: Optional[List[float]]) -> Optional[List[float]]:
        if roi_rel is None or not self.is_adb_mode or len(roi_rel) != 4:
            return roi_rel
        x1, y1 = self.adjust_rel_point(float(roi_rel[0]), float(roi_rel[1]))
        x2, y2 = self.adjust_rel_point(float(roi_rel[2]), float(roi_rel[3]))
        return [x1, y1, max(x1 + 0.02, x2), max(y1 + 0.02, y2)]

    def clear_cache(self) -> None:
        self._template_cache.clear()
        self._scaled_cache.clear()
        self._confirmed_scales.clear()
        self._watch_sample = None

    def get_virtual_screen(self) -> WindowRect:
        """Lấy khung toàn bộ các màn hình đang kết nối (hỗ trợ 2–3 màn hình & tọa độ âm)."""
        if self._sct is not None:
            mon = self._sct.monitors[0]
            return WindowRect(
                left=int(mon["left"]),
                top=int(mon["top"]),
                width=int(mon["width"]),
                height=int(mon["height"]),
                found_window=False,
                title="All Monitors",
            )
        return WindowRect(0, 0, 1920, 1080)

    KNOWN_EMULATORS = ("LDPlayer", "BlueStacks", "MuMu", "Nox", "MEmu", "MSI App Player")

    def get_target_window(self) -> WindowRect:
        """Tự động nhận diện giả lập (AUTO) hoặc tìm theo từ khóa cửa sổ trên bất kỳ màn hình nào."""
        if gw is not None:
            kw = (self.window_title_keyword or "AUTO").strip()
            keywords = self.KNOWN_EMULATORS if kw.upper() in ("", "AUTO") else (kw,)
            try:
                for k in keywords:
                    wins = gw.getWindowsWithTitle(k)
                    for w in wins:
                        title_low = (w.title or "").lower()
                        if any(skip in title_low for skip in ("đảo rồng auto", "dao rong auto", "daorong_tool")):
                            continue
                        if w.width > 120 and w.height > 120 and not w.isMinimized:
                            return WindowRect(
                                left=int(w.left),
                                top=int(w.top),
                                width=int(w.width),
                                height=int(w.height),
                                found_window=True,
                                title=str(w.title),
                            )
            except Exception:
                pass

        if self._sct is not None:
            mon = self._sct.monitors[1]
            return WindowRect(
                left=int(mon["left"]),
                top=int(mon["top"]),
                width=int(mon["width"]),
                height=int(mon["height"]),
                found_window=False,
                title="Primary Monitor",
            )
        return WindowRect(0, 0, 1920, 1080)

    def capture_window(self, rect: Optional[WindowRect] = None) -> Tuple[np.ndarray, WindowRect]:
        if self.adb is not None and self.adb_serial:
            bgr = self.adb.capture_screen(self.adb_serial)
            if bgr is None:
                time.sleep(0.15)
                bgr = self.adb.capture_screen(self.adb_serial)
            if bgr is None:
                raise AdbFrameUnavailable(f"Không chụp được màn hình từ ADB ({self.adb_serial}). Kiểm tra giả lập đã bật Gỡ lỗi ADB chưa.")
            h, w = bgr.shape[:2]
            if self.economy_mode:
                now = time.monotonic()
                if self._watch_sample is None or now - self._watch_sample[0] >= 2:
                    self._watch_sample = (now, cv2.resize(bgr, (160, 90)))
            return bgr, WindowRect(
                left=0,
                top=0,
                width=w,
                height=h,
                found_window=True,
                title=f"ADB:{self.adb_serial}",
            )
        if rect is None:
            rect = self.get_target_window()
        if self._sct is None:
            raise RuntimeError("Thư viện 'mss' chưa được cài đặt.")
        monitor = {
            "left": rect.left,
            "top": rect.top,
            "width": rect.width,
            "height": rect.height,
        }
        raw = self._sct.grab(monitor)
        img = np.array(raw, dtype=np.uint8)
        bgr = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
        return bgr, rect

    def crop_roi(
        self,
        screen_bgr: np.ndarray,
        rect: WindowRect,
        roi_rel: Optional[List[float]],
    ) -> Tuple[np.ndarray, int, int]:
        ox, oy = rect.left, rect.top
        if roi_rel is None:
            return screen_bgr, ox, oy
        x1, y1, x2, y2 = rect.roi_rel_to_local_px(roi_rel)
        if x2 > x1 and y2 > y1:
            return screen_bgr[y1:y2, x1:x2], ox + x1, oy + y1
        return screen_bgr, ox, oy

    def watchdog_thumbnail(self):
        # Only for liveness checks. Never use a sampled frame for input.
        sample = self._watch_sample
        if self.economy_mode and self.is_adb_mode and sample is not None and time.monotonic() - sample[0] < 2:
            return sample[1]
        return cv2.resize(self.capture_window()[0], (160, 90))

    def _cache_image(self, cache, key, value):
        # Each cache has its own pixel budget. Only count on insertion.
        limit = (8 if self.economy_mode else 24) * 1024**2
        def size(entry):
            return (entry[1] if isinstance(entry, tuple) else entry).nbytes
        cache.pop(key, None)
        if size(value) > limit:
            return
        total = sum(map(size, cache.values())) + size(value)
        while cache and (len(cache) >= 256 or total > limit):
            total -= size(cache.popitem(last=False)[1])
        cache[key] = value

    def _cache_scaled(self, key, image):
        self._cache_image(self._scaled_cache, key, image)

    def _resolve_template_ref(self, p: Path) -> Tuple[int, int, str]:
        """Trả về (ref_w, ref_h, source) cho từng mẫu (ưu tiên metadata riêng của từng ảnh bố mẹ)."""
        if p.parent.name.lower() == "ui":
            return int(self.reference_size[0]), int(self.reference_size[1]), "windows"
        meta = self.parent_template_meta.get(p.name)
        if isinstance(meta, dict) and int(meta.get("w", 0) or 0) > 200 and int(meta.get("h", 0) or 0) > 200:
            return int(meta["w"]), int(meta["h"]), str(meta.get("source", self.dragon_capture_source))
        return int(self.dragon_reference_size[0]), int(self.dragon_reference_size[1]), str(self.dragon_capture_source)

    def _load_template(
        self, path: str | Path, target_rect: Optional[WindowRect] = None
    ) -> Optional[np.ndarray]:
        p = Path(path)
        if not p.is_file():
            return None
        key = str(p.resolve())
        mtime = p.stat().st_mtime
        cached = self._template_cache.get(key)
        if cached is not None and cached[0] == mtime:
            base_img = cached[1]
            self._template_cache.move_to_end(key)
        else:
            base_img = imread_unicode(p)
            if base_img is None:
                return None
            self._cache_image(self._template_cache, key, (mtime, base_img))
            # Xóa cache scaled cũ của file này
            for sk in [k for k in self._scaled_cache if k[0] == key]:
                del self._scaled_cache[sk]

        # Dùng kích thước chuẩn & nguồn chụp riêng cho từng mẫu (mẫu chụp trực tiếp ADB KHÔNG trừ 36px!)
        ref_w, ref_h, src_mode = self._resolve_template_ref(p)
        if self.is_adb_mode and src_mode != "adb" and ref_w > 600 and ref_h > 400:
            ref_w = ref_w - 36
            ref_h = ref_h - 36
        if (
            self.auto_scale
            and target_rect is not None
            and ref_w > 200
            and ref_h > 200
            and target_rect.width > 200
            and target_rect.height > 200
        ):
            sx = target_rect.width / float(ref_w)
            sy = target_rect.height / float(ref_h)
            if abs(sx - 1.0) > 0.025 or abs(sy - 1.0) > 0.025:
                bh, bw = base_img.shape[:2]
                nw = max(6, int(round(bw * sx)))
                nh = max(6, int(round(bh * sy)))
                skey = (key, nw, nh)
                scaled = self._scaled_cache.get(skey)
                if scaled is not None:
                    self._scaled_cache.move_to_end(skey)
                if scaled is None:
                    interp = cv2.INTER_AREA if (sx < 1.0 or sy < 1.0) else cv2.INTER_CUBIC
                    scaled = cv2.resize(base_img, (nw, nh), interpolation=interp)
                    self._cache_scaled(skey, scaled)
                return scaled

        return base_img

    def match_image(
        self,
        haystack_bgr: np.ndarray,
        template_bgr: np.ndarray,
        threshold: float = 0.78,
        offset_x: int = 0,
        offset_y: int = 0,
        name: str = "",
        category: str = "",
    ) -> MatchResult:
        th, tw = template_bgr.shape[:2]
        hh, hw = haystack_bgr.shape[:2]
        if th > hh or tw > hw:
            return MatchResult(found=False, name=name, score=0.0, category=category)

        if self.use_color_check:
            res = cv2.matchTemplate(haystack_bgr, template_bgr, cv2.TM_CCOEFF_NORMED)
        else:
            h_gray = cv2.cvtColor(haystack_bgr, cv2.COLOR_BGR2GRAY)
            t_gray = cv2.cvtColor(template_bgr, cv2.COLOR_BGR2GRAY)
            res = cv2.matchTemplate(h_gray, t_gray, cv2.TM_CCOEFF_NORMED)

        _, max_val, _, max_loc = cv2.minMaxLoc(res)
        score = float(max_val)
        if score >= threshold:
            return MatchResult(
                found=True,
                name=name,
                score=score,
                x=offset_x + max_loc[0] + tw // 2,
                y=offset_y + max_loc[1] + th // 2,
                w=tw,
                h=th,
                category=category,
            )
        return MatchResult(found=False, name=name, score=score, category=category)

    def iter_template_variants(
        self,
        template_path: str | Path,
        rect: WindowRect,
        *,
        compare_scales: bool = False,
    ) -> Iterator[Tuple[Optional[float], np.ndarray]]:
        """Trả ảnh cỡ tham chiếu trước, rồi thử các cỡ khác nếu cần."""
        path = Path(template_path)
        tmpl = self._load_template(path, target_rect=rect)
        if tmpl is None:
            return
        yield None, tmpl
        if not self.auto_scale:
            return

        eff_ref = self.reference_size if path.parent.name.lower() == "ui" else self.dragon_reference_size
        if eff_ref[0] > 200 and eff_ref[1] > 200:
            rw, rh = float(eff_ref[0]), float(eff_ref[1])
            if self.is_adb_mode and rw > 600 and rh > 400:
                rw -= 36.0
                rh -= 36.0
            sx = rect.width / max(200.0, rw)
            sy = rect.height / max(200.0, rh)
            scale = (sx + sy) / 2.0
            mults = (0.97, 1.03, 0.94, 1.06, 0.85, 1.15, 0.80, 1.25)
        else:
            # Chưa có cỡ gốc: thử các tỷ lệ thường gặp.
            scale = 1.0
            mults = (0.80, 1.25, 0.90, 1.10, 0.75, 1.30)

        base_img = self._load_template(path)
        if base_img is None:
            return
        bh, bw = base_img.shape[:2]
        file_key = str(path.resolve())
        scale_list = [scale * mult for mult in mults]
        if compare_scales:
            # Cỡ tham chiếu có thể khác với cỡ lúc chụp mẫu.
            scale_list = [1.0, scale] + scale_list
        elif all(abs(sc - 1.0) > 0.02 for sc in scale_list):
            scale_list.append(1.0)
        cached_scale = self._confirmed_scales.get((file_key, rect.width, rect.height))
        if cached_scale is not None:
            scale_list.insert(0, cached_scale)

        tried_sizes = {(tmpl.shape[1], tmpl.shape[0])}
        for candidate_scale in scale_list:
            if candidate_scale == 1.0:
                nw, nh = bw, bh
            else:
                nw = max(6, int(round(bw * candidate_scale)))
                nh = max(6, int(round(bh * candidate_scale)))
            size = (nw, nh)
            if size in tried_sizes:
                continue
            tried_sizes.add(size)
            if size == (bw, bh):
                yield candidate_scale, base_img
                continue
            scaled_key = (file_key, nw, nh)
            candidate = self._scaled_cache.get(scaled_key)
            if candidate is not None:
                self._scaled_cache.move_to_end(scaled_key)
            if candidate is None:
                interp = cv2.INTER_AREA if candidate_scale < 1.0 else cv2.INTER_CUBIC
                candidate = cv2.resize(base_img, size, interpolation=interp)
                self._cache_scaled(scaled_key, candidate)
            yield candidate_scale, candidate

    def find_template(
        self,
        template_path: str | Path,
        threshold: float = 0.78,
        roi_rel: Optional[List[float]] = None,
        screen_bgr: Optional[np.ndarray] = None,
        rect: Optional[WindowRect] = None,
        *,
        compare_scales: bool = False,
    ) -> MatchResult:
        """So thêm các tỷ lệ hợp lý khi tìm thẻ cần xác minh trước khi bấm."""
        if screen_bgr is None or rect is None:
            screen_bgr, rect = self.capture_window(rect)
        path = Path(template_path)
        if (self.economy_mode and self.is_adb_mode and path.parent.name == "ui"
                and roi_rel is None and 1.73 <= rect.width / max(rect.height, 1) <= 1.82):
            roi_rel = _ADB_BUTTON_BOUNDS.get(path.name)
        variants = self.iter_template_variants(path, rect, compare_scales=compare_scales)
        primary = next(variants, None)
        if primary is None:
            return MatchResult(found=False, name=path.stem, score=0.0)
        _, tmpl = primary
        search_img, ox, oy = self.crop_roi(screen_bgr, rect, roi_rel)
        best = self.match_image(
            search_img, tmpl, threshold=threshold, offset_x=ox, offset_y=oy, name=path.stem
        )
        scale_check_score = 1.0 if compare_scales else 0.96
        if best.found and best.score >= scale_check_score:
            return best

        best_scale = None
        for candidate_scale, candidate in variants:
            result = self.match_image(
                search_img, candidate, threshold=threshold, offset_x=ox, offset_y=oy, name=path.stem
            )
            if result.score > best.score:
                best = result
                best_scale = candidate_scale
            if compare_scales and best.found and best.score >= 1.0:
                break
        if best.found and best_scale is not None:
            if len(self._confirmed_scales) >= 512:
                self._confirmed_scales.pop(next(iter(self._confirmed_scales)))
            self._confirmed_scales[(str(path.resolve()), rect.width, rect.height)] = best_scale
        return best

    def rank_across_folders(
        self,
        category_folders: Dict[str, Path],
        roi_rel: Optional[List[float]] = None,
        screen_bgr: Optional[np.ndarray] = None,
        rect: Optional[WindowRect] = None,
    ) -> List[MatchResult]:
        if screen_bgr is None or rect is None:
            screen_bgr, rect = self.capture_window(rect)
        search_img, ox, oy = self.crop_roi(screen_bgr, rect, roi_rel)

        results: List[MatchResult] = []
        for category, folder in category_folders.items():
            if not folder.is_dir():
                continue
            for img_file in sorted(folder.iterdir()):
                if img_file.suffix.lower() not in {".png", ".jpg", ".jpeg", ".bmp"}:
                    continue
                tmpl = self._load_template(img_file, target_rect=rect)
                if tmpl is None:
                    continue
                m = self.match_image(
                    search_img,
                    tmpl,
                    threshold=0.0,
                    offset_x=ox,
                    offset_y=oy,
                    name=img_file.stem,
                    category=category,
                )
                results.append(m)

        results.sort(key=lambda r: r.score, reverse=True)
        return results

    def find_best_across_folders(
        self,
        category_folders: Dict[str, Path],
        threshold: float = 0.76,
        roi_rel: Optional[List[float]] = None,
        screen_bgr: Optional[np.ndarray] = None,
        rect: Optional[WindowRect] = None,
    ) -> MatchResult:
        ranked = self.rank_across_folders(
            category_folders, roi_rel=roi_rel, screen_bgr=screen_bgr, rect=rect
        )
        if not ranked:
            return MatchResult(found=False, score=0.0)
        best = ranked[0]
        best.found = best.score >= threshold
        return best

    def wait_for_template(
        self,
        template_path: str | Path,
        timeout: float = 8.0,
        threshold: float = 0.78,
        poll_interval: float = 0.12,
        roi_rel: Optional[List[float]] = None,
        stop_check=None,
        *,
        compare_scales: bool = False,
    ) -> MatchResult:
        deadline = time.monotonic() + timeout
        last = MatchResult(found=False, name=Path(template_path).stem)
        scale_options = {"compare_scales": True} if compare_scales else {}
        while time.monotonic() < deadline:
            if stop_check and stop_check():
                return MatchResult(found=False, name=last.name)
            res = self.find_template(template_path, threshold=threshold, roi_rel=roi_rel, **scale_options)
            if res.found:
                return res
            last = res
            time.sleep(poll_interval)
        return last

    def find_template_smart(
        self,
        template_path: str | Path,
        calibrator: Optional[object] = None,
        mode_key: str = "win",
        threshold: float = 0.78,
        roi_rel: Optional[List[float]] = None,
        screen_bgr: Optional[np.ndarray] = None,
        rect: Optional[WindowRect] = None,
    ) -> MatchResult:
        """
        Quét mốc tọa độ đã học trước (±9% ROI -> giảm ~70% CPU & nhanh gấp 5x).
        Nếu không thấy ở vùng hẹp sẽ tự động quét toàn màn hình và cập nhật lại mốc mới.
        """
        p = Path(template_path)
        if screen_bgr is None or rect is None:
            screen_bgr, rect = self.capture_window()

        if calibrator is not None and roi_rel is None:
            fast_roi = calibrator.get_roi(mode_key, p.name)
            if fast_roi is not None:
                res_fast = self.find_template(
                    p, threshold=threshold, roi_rel=fast_roi, screen_bgr=screen_bgr, rect=rect
                )
                if res_fast.found:
                    return res_fast

        res_full = self.find_template(
            p, threshold=threshold, roi_rel=roi_rel, screen_bgr=screen_bgr, rect=rect
        )
        if res_full.found and calibrator is not None:
            rx, ry = rect.abs_to_rel(res_full.x, res_full.y)
            calibrator.record(mode_key, p.name, rx, ry)
        return res_full

    def test_template_quality(self, template_path: str | Path) -> Tuple[float, str]:
        """Kiểm tra ngay độ khớp của ảnh rồng vừa chụp trên màn hình giả lập để người mới yên tâm."""
        try:
            screen, rect = self.capture_window()
            res = self.find_template(template_path, threshold=0.40, screen_bgr=screen, rect=rect)
            sc = res.score
            pct = int(round(sc * 100))
            if sc >= 0.88:
                return sc, f"✅ Chuẩn lắm! (khớp {pct}% — tool nhận diện mượt 100%)"
            if sc >= 0.72:
                return sc, f"🟡 Tạm ổn (khớp {pct}%) — vẫn dùng được, nhưng chụp gọn hơn sẽ nhanh hơn"
            return sc, f"⚠ Độ khớp thấp ({pct}%) — hãy mở đúng màn hình có rồng đó và chụp gọn phần hình rồng"
        except Exception as exc:
            return 0.0, f"⚠ Không kiểm tra được ngay: {exc}"
