"""
boss_engine.py - Module Auto Đánh Boss Hàng Ngày cho DaoRong_tool v18.0
- Hỗ trợ khung giờ Boss hàng ngày: 5h, 8h, 11h, 13h, 17h, 19h, 21h.
- Tự động ngắt nhịp an toàn giữa các lượt lai (không cắt ngang lúc ấp trứng/hóa bụi).
- Vào sảnh Boss -> Tham Chiến -> bấm Rồng Bái Sư (1 lần) -> nhấn giữ Triệu Hồi Rồng
  cho đến khi thả xong -> tự tung Skill toàn đội khi năng lượng >= 100/150 -> Quay về
  -> lặp lại cho tới khi Boss chết ("Tiêu diệt bởi ...") -> bấm quay về đảo -> tiếp tục lai!
- Không tự ý mua buff (chỉ bấm nếu người dùng chủ động tick trong Cài đặt).
"""

from __future__ import annotations

import datetime as dt
import time
from typing import Any, Dict, List, Optional, Set, Tuple

import cv2
import numpy as np

from ocr_engine import normalize_vn
from vision import WindowRect

DAILY_BOSS_HOURS: Tuple[int, ...] = (5, 8, 11, 13, 17, 19, 21)

# Tọa độ chuẩn hóa (rx, ry) đo trực tiếp từ ảnh chụp game LDPlayer 16:9
REL_BOSS_ICON = (0.950, 0.349)
REL_DAILY_CARD = (0.258, 0.560)
REL_POPUP_CLOSE_X = (0.793, 0.295)
REL_THAM_CHIEN = (0.405, 0.388)
REL_BACK_ISLAND = (0.875, 0.915)
REL_BUFF_ATK = (0.236, 0.910)
REL_BUFF_HP = (0.318, 0.910)
REL_SUMMON_HOLD = (0.483, 0.935)
REL_APPRENTICE = (0.558, 0.935)
REL_QUAY_VE = (0.438, 0.658)
REL_SKILL_BUTTONS: Tuple[Tuple[float, float], ...] = (
    (0.118, 0.478),
    (0.151, 0.592),
    (0.130, 0.720),
    (0.105, 0.880),
)

# ROI chuẩn hóa [rx1, ry1, rx2, ry2]
ROI_LOBBY_HP_BAR = (0.580, 0.350, 0.900, 0.430)
ROI_ENERGY_BAR = (0.055, 0.946, 0.345, 0.972)


def default_boss_config() -> Dict[str, Any]:
    return {
        "enabled": False,
        "hours": list(DAILY_BOSS_HOURS),
        "max_duration_minutes": 20,
        "buy_atk_buff": False,
        "buy_hp_buff": False,
        "use_skills": True,
        "summon_apprentice": True,
    }


def _crop_rel(screen: np.ndarray, roi: Tuple[float, float, float, float]) -> np.ndarray:
    h, w = screen.shape[:2]
    x1 = max(0, min(w - 1, int(w * roi[0])))
    y1 = max(0, min(h - 1, int(h * roi[1])))
    x2 = max(x1 + 1, min(w, int(w * roi[2])))
    y2 = max(y1 + 1, min(h, int(h * roi[3])))
    return screen[y1:y2, x1:x2]


def is_boss_dead_in_lobby(screen: np.ndarray, text_matcher: Optional[Any] = None) -> Tuple[bool, str]:
    """
    Phân biệt Boss còn sống (thanh máu vàng sáng) vs đã chết (thanh tối "Tiêu diệt bởi ...").
    Trả về (is_dead, debug_info).
    """
    if screen is None or screen.size == 0:
        return False, "empty"
    roi = _crop_rel(screen, ROI_LOBBY_HP_BAR)
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    yellow_ratio = float(
        ((hsv[:, :, 0] >= 15) & (hsv[:, :, 0] <= 38) & (hsv[:, :, 1] > 140) & (hsv[:, :, 2] > 150)).mean()
    )
    dark_ratio = float((hsv[:, :, 2] < 85).mean())
    info = f"yellow={yellow_ratio:.3f},dark={dark_ratio:.3f}"

    # Thanh máu vàng rõ ràng -> Boss vẫn còn sống
    if yellow_ratio >= 0.12:
        return False, info

    # Thanh máu vàng biến mất + nền thanh chuyển tối ("Tiêu diệt bởi ...")
    if yellow_ratio < 0.05 and dark_ratio >= 0.22:
        return True, info

    # Dự phòng OCR nếu ánh sáng lạ
    if yellow_ratio < 0.08 and text_matcher is not None:
        try:
            raw = text_matcher.read_name_crop(roi)
            norm = normalize_vn(raw)
            if any(kw in norm for kw in ("tieu diet", "dung si", "diet boss")):
                return True, f"{info},ocr={raw!r}"
        except Exception:
            pass
    return False, info


def estimate_energy_ratio(screen: np.ndarray) -> float:
    """
    Đo tỉ lệ đầy của thanh năng lượng góc dưới trái (0.0 -> 1.0 tương ứng 0 -> 150).
    Năng lượng đạt 100/150 tương ứng ratio >= ~0.64.
    """
    if screen is None or screen.size == 0:
        return 0.0
    bar = _crop_rel(screen, ROI_ENERGY_BAR)
    hsv = cv2.cvtColor(bar, cv2.COLOR_BGR2HSV)
    cyan_cols = (
        (hsv[:, :, 0] >= 60)
        & (hsv[:, :, 0] <= 115)
        & (hsv[:, :, 1] > 70)
        & (hsv[:, :, 2] > 80)
    ).mean(axis=0)
    return float((cyan_cols > 0.30).mean())


def inspect_top_dragon_slots(screen: np.ndarray) -> Tuple[bool, bool, float]:
    """
    Kiểm tra 9 ô rồng trên cùng (cửa sổ trượt của toàn bộ đội hình 60–100+ con):
    - Thẻ sáng màu = chưa triệu hồi; thẻ tối/xám = đã triệu hồi.
    - Trả về (last_card_dark, near_end, last_slot_bs):
      * last_card_dark=True: con rồng cuối cùng (ô 9 bên phải) đã tối thẻ -> NHẢ NÚT NGAY LẬP TỨC (tránh bấm nhầm hồi sinh tốn tài nguyên!).
      * near_end=True: các ô giữa/cuối bắt đầu tối (sắp tới con cuối) -> thu ngắn nhịp giữ để dừng chính xác.
    """
    if screen is None or screen.size == 0:
        return False, False, 1.0
    h, w = screen.shape[:2]
    bs_vals: List[float] = []
    for i in range(9):
        sx1 = int(w * (0.172 + i * 0.068))
        sx2 = int(w * (0.172 + (i + 0.85) * 0.068))
        sy1, sy2 = int(h * 0.045), int(h * 0.175)
        slot = screen[sy1:sy2, sx1:sx2]
        if slot.size == 0:
            continue
        hsv = cv2.cvtColor(slot, cv2.COLOR_BGR2HSV)
        bs = float(((hsv[:, :, 1] > 100) & (hsv[:, :, 2] > 110)).mean())
        bs_vals.append(bs)
    if len(bs_vals) < 9:
        return False, False, 1.0
    last_bs = bs_vals[-1]
    tail2_bs = (bs_vals[-2] + bs_vals[-1]) / 2.0
    head_dark_cnt = sum(1 for v in bs_vals[:6] if v < 0.26)
    # Ảnh thật: ô 9 sáng bs=0.39 / avgV=152; ô 9 tối bs=0.14 / avgV=138;
    # Chỉ báo tối khi CẢ ô 9 lẫn các ô trước đều đã chuyển tối (tránh dừng sớm khi mới thả vài con!)
    last_card_dark = (last_bs < 0.19 and tail2_bs < 0.21 and head_dark_cnt >= 5)
    near_end = (head_dark_cnt >= 4) or (bs_vals[-3] < 0.24)
    return last_card_dark, near_end, last_bs


def are_all_top_dragons_summoned(screen: np.ndarray) -> Tuple[bool, float]:
    last_dark, _, last_bs = inspect_top_dragon_slots(screen)
    return last_dark, last_bs


class AutoBossRunner:
    """Điều phối lịch & vòng đánh Boss hàng ngày, gắn trực tiếp vào DaoRongBot."""

    def __init__(self, bot: Any):
        self.bot = bot
        self._completed_slots: Set[str] = set()
        self._force_trigger_once: bool = False
        self._last_check_ts: float = 0.0

    def _cfg(self) -> Dict[str, Any]:
        base = default_boss_config()
        raw = self.bot.config.get("auto_boss", {})
        if isinstance(raw, dict):
            base.update(raw)
        return base

    def request_immediate_run(self) -> None:
        self._force_trigger_once = True

    def get_active_slot_key(self, now: Optional[dt.datetime] = None) -> Optional[Tuple[str, int]]:
        """Trả về (slot_key, hour) nếu đang trong khung giờ Boss hàng ngày chưa đánh."""
        cfg = self._cfg()
        if not cfg.get("enabled", False) and not self._force_trigger_once:
            return None
        now = now or dt.datetime.now()
        if self._force_trigger_once:
            return (f"manual-{now.strftime('%Y-%m-%d-%H-%M')}", now.hour)

        hours_raw = cfg.get("hours", list(DAILY_BOSS_HOURS))
        try:
            hours = {int(h) for h in hours_raw}
        except Exception:
            hours = set(DAILY_BOSS_HOURS)

        # Kích hoạt trong cửa sổ 0..12 phút đầu của khung giờ Boss (tránh lỡ nếu đang dở lượt lai/bụi)
        if now.hour in hours and 0 <= now.minute <= 12:
            slot_key = f"{now.strftime('%Y-%m-%d')}-{now.hour:02d}"
            if slot_key not in self._completed_slots:
                return (slot_key, now.hour)
        return None

    def should_trigger_now(self) -> bool:
        now_m = time.monotonic()
        if not self._force_trigger_once and (now_m - self._last_check_ts) < 2.0:
            return False
        self._last_check_ts = now_m
        return self.get_active_slot_key() is not None

    def _rel_to_abs(self, rect: WindowRect, rel: Tuple[float, float]) -> Tuple[int, int]:
        return (
            rect.left + int(round(rect.width * rel[0])),
            rect.top + int(round(rect.height * rel[1])),
        )

    def _find_ui(self, name: str, screen: np.ndarray, rect: WindowRect, threshold: float = 0.70):
        tpl = self.bot.ui_dir / name
        if not tpl.is_file():
            return None
        m = self.bot.vision.find_template(tpl, threshold=threshold, screen_bgr=screen, rect=rect)
        return m if m.found else None

    def _click_ui_or_rel(
        self,
        tpl_name: str,
        rel: Tuple[float, float],
        screen: np.ndarray,
        rect: WindowRect,
        threshold: float = 0.70,
        post_delay: float = 0.45,
    ) -> bool:
        m = self._find_ui(tpl_name, screen, rect, threshold=threshold)
        if m is not None:
            self.bot.input.click(m.x, m.y, post_delay=post_delay, stop_check=self.bot.should_stop)
            return True
        tx, ty = self._rel_to_abs(rect, rel)
        self.bot.input.click(tx, ty, post_delay=post_delay, stop_check=self.bot.should_stop)
        return False

    def _clear_open_popups(self) -> None:
        """Đóng bảng Lai / Hóa bụi nếu đang mở để trở về màn hình Đảo chính."""
        for _ in range(4):
            if self.bot.should_stop():
                return
            screen, rect = self.bot.vision.capture_window()
            if self._find_ui("btn_boss_icon.png", screen, rect, threshold=0.72) is not None:
                # Nếu bảng Lai không che, vẫn kiểm tra có nút X nào không
                xm = self.bot._find_any_close_x(screen=screen, rect=rect)
                if not xm.found:
                    return
                self.bot.input.click(xm.x, xm.y, post_delay=0.55, stop_check=self.bot.should_stop)
            else:
                xm = self.bot._find_any_close_x(screen=screen, rect=rect)
                if xm.found:
                    self.bot.input.click(xm.x, xm.y, post_delay=0.55, stop_check=self.bot.should_stop)
                else:
                    return

    def _enter_boss_lobby(self) -> bool:
        """Từ màn hình đảo -> bấm icon Boss -> chọn Boss Hàng Ngày -> xác nhận vào Sảnh Boss."""
        self._clear_open_popups()
        for attempt in range(1, 4):
            if self.bot.should_stop():
                return False
            screen, rect = self.bot.vision.capture_window()

            # Đã ở sẵn trong Sảnh Boss hoặc trong trận?
            if (
                self._find_ui("btn_boss_tham_chien.png", screen, rect, threshold=0.70) is not None
                or self._find_ui("btn_boss_back_island.png", screen, rect, threshold=0.70) is not None
                or self._find_ui("btn_boss_summon.png", screen, rect, threshold=0.72) is not None
            ):
                return True

            self.bot.log(f"[BOSS] Mở bảng Boss (lần {attempt}/3)...")
            self._click_ui_or_rel("btn_boss_icon.png", REL_BOSS_ICON, screen, rect, threshold=0.68, post_delay=0.95)

            # Click thẻ Boss Hàng Ngày (thẻ đầu tiên bên trái)
            screen2, rect2 = self.bot.vision.capture_window()
            cx, cy = self._rel_to_abs(rect2, REL_DAILY_CARD)
            self.bot.input.click(cx, cy, post_delay=1.2, stop_check=self.bot.should_stop)

            # Đợi xác nhận đã vào Sảnh Boss
            wait_end = time.monotonic() + 4.5
            while time.monotonic() < wait_end and not self.bot.should_stop():
                scr3, r3 = self.bot.vision.capture_window()
                if (
                    self._find_ui("btn_boss_tham_chien.png", scr3, r3, threshold=0.68) is not None
                    or self._find_ui("btn_boss_back_island.png", scr3, r3, threshold=0.68) is not None
                ):
                    return True
                self.bot.input.sleep_interruptible(0.45, self.bot.should_stop)

            # Nếu thẻ Boss chưa mở hoặc đã kết thúc -> đóng popup Boss
            scr_c, rc = self.bot.vision.capture_window()
            px, py = self._rel_to_abs(rc, REL_POPUP_CLOSE_X)
            self.bot.input.click(px, py, post_delay=0.5, stop_check=self.bot.should_stop)
        return False

    def _maybe_buy_buffs(self, cfg: Dict[str, Any]) -> None:
        """Chỉ mua buff khi người dùng chủ động tick trong Cài đặt (mặc định TẮT 100%)."""
        buy_atk = bool(cfg.get("buy_atk_buff", False))
        buy_hp = bool(cfg.get("buy_hp_buff", False))
        if not buy_atk and not buy_hp:
            return
        _, rect = self.bot.vision.capture_window()
        if buy_atk:
            self.bot.log("[BOSS] Người dùng bật mua Buff Công -> bấm 1 lần.")
            ax, ay = self._rel_to_abs(rect, REL_BUFF_ATK)
            self.bot.input.click(ax, ay, post_delay=0.6, stop_check=self.bot.should_stop)
        if buy_hp:
            self.bot.log("[BOSS] Người dùng bật mua Buff Máu -> bấm 1 lần.")
            hx, hy = self._rel_to_abs(rect, REL_BUFF_HP)
            self.bot.input.click(hx, hy, post_delay=0.6, stop_check=self.bot.should_stop)

    def _try_cast_team_skill(self, screen: np.ndarray, rect: WindowRect) -> bool:
        """
        Khi năng lượng đạt >= 100/150 (fill >= 0.64), bấm các nút skill bên trái.
        Nút đang hồi chiêu sẽ bỏ qua, nút sáng sẽ kích hoạt skill toàn đội hình!
        """
        ratio = estimate_energy_ratio(screen)
        if ratio < 0.64:
            return False
        est_e = int(round(ratio * 150))
        self.bot.log(f"[BOSS] Năng lượng ~{est_e}/150 -> kích hoạt Skill toàn đội!")
        for rel_pt in REL_SKILL_BUTTONS:
            if self.bot.should_stop():
                return True
            sx, sy = self._rel_to_abs(rect, rel_pt)
            self.bot.input.click(sx, sy, post_delay=0.14, stop_check=self.bot.should_stop)
        return True

    def _fight_one_round(self, cfg: Dict[str, Any], round_idx: int, test_mode: bool = False) -> bool:
        """
        Điều khiển 1 lượt đánh Boss tối đa 1 phút:
        1) Click Rồng Bái Sư 1 lần duy nhất (nút phải).
        2) Nhấn giữ nút Triệu Hồi Rồng (nút trái) theo nhịp 2.2s đến khi 9 ô rồng trên cùng tối hết.
        3) Theo dõi năng lượng >= 100/150 để bấm Skill toàn đội.
        4) Thấy nút Quay về -> bấm Quay về sảnh Boss.
        """
        self.bot.log(f"[BOSS] Vào trận đánh lượt #{round_idx}...")
        self.bot.input.sleep_interruptible(0.85, self.bot.should_stop)

        screen, rect = self.bot.vision.capture_window()
        # 1. Click Rồng Bái Sư (1 lần duy nhất)
        if cfg.get("summon_apprentice", True):
            apx, apy = self._rel_to_abs(rect, REL_APPRENTICE)
            self.bot.input.click(apx, apy, post_delay=0.35, stop_check=self.bot.should_stop)

        # 2. Nhấn giữ nút Triệu Hồi Rồng đến khi triệu hồi hết rồng
        hold_start = time.monotonic()
        round_start = hold_start
        last_skill_ts = 0.0
        use_skills = bool(cfg.get("use_skills", True))
        sx, sy = self._rel_to_abs(rect, REL_SUMMON_HOLD)

        # 2. Nhấn giữ nút Triệu Hồi Rồng tốc độ cao & NHẢ NGAY khi thẻ rồng cuối tối
        #    (KHÔNG giữ thêm sau khi tối để tuyệt đối không bấm nhầm Hồi Sinh rồng tốn tài nguyên!)
        if not self.bot.input.is_adb_mode:
            # Chế độ Chuột Windows: giữ mouseDown LIÊN TỤC 1 mạch, quét màn hình mỗi 0.12s -> nhả tức thì!
            self.bot.input._require_pyautogui()
            import pyautogui as _pg
            self.bot.input._move_bezier(sx, sy, duration=0.03)
            _pg.mouseDown(sx, sy, button="left")
            try:
                while (time.monotonic() - hold_start) < 55.0 and not self.bot.should_stop():
                    self.bot.input.sleep_interruptible(0.12, self.bot.should_stop)
                    scr, r = self.bot.vision.capture_window()
                    if self._find_ui("btn_boss_quay_ve.png", scr, r, threshold=0.68) is not None:
                        break
                    if self._find_ui("btn_boss_tham_chien.png", scr, r, threshold=0.72) is not None:
                        break
                    if (time.monotonic() - hold_start) < 1.4:
                        continue
                    last_dark, _, last_bs = inspect_top_dragon_slots(scr)
                    if last_dark:
                        self.bot.log("[BOSS] Thẻ rồng cuối vừa tối -> nhả nút Triệu Hồi ngay (tránh hồi sinh)!")
                        break
            finally:
                _pg.mouseUp(sx, sy, button="left")
        else:
            # Chế độ ADB ngầm: ưu tiên GIỮ LIÊN TỤC 100% KHÔNG NHẢ (motionevent / sendevent),
            # vừa giữ vừa quét màn hình mỗi 0.16s -> nhả NGAY LẬP TỨC khi thẻ rồng cuối tối!
            hold_mode = ""
            if hasattr(self.bot.input.adb, "touch_down"):
                hold_mode = self.bot.input.adb.touch_down(
                    self.bot.input.adb_serial, sx, sy, screen_w=rect.width, screen_h=rect.height
                )
            if hold_mode:
                self.bot.log(f"[BOSS] Đang nhấn giữ liên tục nút Triệu Hồi ({hold_mode}, không nhả cho đến khi thẻ cuối tối)...")
                try:
                    while (time.monotonic() - hold_start) < 55.0 and not self.bot.should_stop():
                        self.bot.input.sleep_interruptible(0.16, self.bot.should_stop)
                        scr, r = self.bot.vision.capture_window()
                        if self._find_ui("btn_boss_quay_ve.png", scr, r, threshold=0.68) is not None:
                            break
                        if self._find_ui("btn_boss_tham_chien.png", scr, r, threshold=0.72) is not None:
                            break
                        # Bỏ qua 1.4s đầu (lúc chữ BẮT ĐẦU đang mờ dần) để không dừng nhầm sớm
                        if (time.monotonic() - hold_start) < 1.4:
                            continue
                        last_dark, _, last_bs = inspect_top_dragon_slots(scr)
                        if last_dark:
                            self.bot.log(f"[BOSS] Thẻ rồng cuối vừa tối (bs={last_bs:.2f}) -> nhả nút Triệu Hồi ngay!")
                            break
                finally:
                    self.bot.input.adb.touch_up(self.bot.input.adb_serial, hold_mode, sx, sy)
            else:
                # Dự phòng nếu giả lập chặn cả motionevent lẫn sendevent: giữ từng nhịp dài 3.2s
                while (time.monotonic() - hold_start) < 55.0 and not self.bot.should_stop():
                    scr_pre, r_pre = self.bot.vision.capture_window()
                    if self._find_ui("btn_boss_quay_ve.png", scr_pre, r_pre, threshold=0.68) is not None:
                        if not test_mode:
                            self._click_ui_or_rel("btn_boss_quay_ve.png", REL_QUAY_VE, scr_pre, r_pre, threshold=0.68, post_delay=1.3)
                        return True
                    if self._find_ui("btn_boss_tham_chien.png", scr_pre, r_pre, threshold=0.72) is not None:
                        return True
                    last_dark, near_end, _ = inspect_top_dragon_slots(scr_pre)
                    if last_dark and (time.monotonic() - hold_start) >= 1.4:
                        self.bot.log("[BOSS] Thẻ rồng cuối đã tối -> dừng Triệu Hồi ngay (không bấm hồi sinh)!")
                        break
                    burst_sec = 0.45 if near_end else 3.2
                    self.bot.input.hold_press(sx, sy, duration=burst_sec, stop_check=self.bot.should_stop)

        # 3. Đợi hết trận (Boss tối đa ~78s; Test Viễn Chinh tối đa 120s), tự tung skill khi năng lượng >= 100
        max_battle_sec = 120.0 if test_mode else 78.0
        no_summon_streak = 0
        while (time.monotonic() - round_start) < max_battle_sec and not self.bot.should_stop():
            scr, r = self.bot.vision.capture_window()
            if self._find_ui("btn_boss_quay_ve.png", scr, r, threshold=0.68) is not None:
                if test_mode:
                    self.bot.log("[TEST TRẬN] Đã thấy bảng kết thúc trận -> dừng test an toàn!")
                    return True
                self.bot.log(f"[BOSS] Kết thúc lượt #{round_idx} -> bấm Quay về sảnh.")
                self._click_ui_or_rel("btn_boss_quay_ve.png", REL_QUAY_VE, scr, r, threshold=0.68, post_delay=1.4)
                return True

            if self._find_ui("btn_boss_tham_chien.png", scr, r, threshold=0.72) is not None:
                return True

            if test_mode:
                if self._find_ui("btn_boss_summon.png", scr, r, threshold=0.68) is None:
                    no_summon_streak += 1
                    if no_summon_streak >= 3:
                        self.bot.log("[TEST TRẬN] Không còn màn hình trận đánh -> kết thúc test!")
                        return True
                else:
                    no_summon_streak = 0

            if use_skills and (time.monotonic() - last_skill_ts) >= 2.5:
                if self._try_cast_team_skill(scr, r):
                    last_skill_ts = time.monotonic()

            self.bot.input.sleep_interruptible(0.65, self.bot.should_stop)

        if not test_mode:
            scr_f, rf = self.bot.vision.capture_window()
            if self._find_ui("btn_boss_quay_ve.png", scr_f, rf, threshold=0.65) is not None:
                self._click_ui_or_rel("btn_boss_quay_ve.png", REL_QUAY_VE, scr_f, rf, threshold=0.65, post_delay=1.3)
        return True

    def run_battle_test_only(self) -> None:
        """
        Chế độ Test Đánh Trận độc lập (dùng trực tiếp trong Viễn Chinh hoặc bất kỳ trận nào đang mở):
        Chỉ chạy thao tác trong trận (Bái sư -> Giữ Triệu Hồi đến thẻ cuối tối -> Tung Skill >=100 NL),
        KHÔNG thoát đảo, KHÔNG bấm nút Sảnh Boss.
        """
        cfg = self._cfg()
        self.bot.log("=== 🧪 BẮT ĐẦU TEST ĐÁNH TRẬN (VIỄN CHINH / BOSS) — Bấm ESC hoặc Dừng để hủy ===")
        t0 = time.monotonic()
        try:
            self._fight_one_round(cfg, round_idx=1, test_mode=True)
        finally:
            self.bot.log(f"=== 🧪 KẾT THÚC TEST ĐÁNH TRẬN ({time.monotonic() - t0:.1f}s) ===")

    def _exit_boss_to_island(self) -> None:
        """Bấm nút quay về (↩ góc dưới phải sảnh Boss) để trở lại đảo chính."""
        for _ in range(4):
            if self.bot.should_stop():
                return
            scr, rect = self.bot.vision.capture_window()
            # Nếu đang kẹt popup kết quả thì bấm Quay về trước
            if self._find_ui("btn_boss_quay_ve.png", scr, rect, threshold=0.68) is not None:
                self._click_ui_or_rel("btn_boss_quay_ve.png", REL_QUAY_VE, scr, rect, threshold=0.68, post_delay=1.1)
                continue
            m_back = self._find_ui("btn_boss_back_island.png", scr, rect, threshold=0.68)
            if m_back is not None:
                self.bot.input.click(m_back.x, m_back.y, post_delay=1.2, stop_check=self.bot.should_stop)
                continue
            if self._find_ui("btn_boss_icon.png", scr, rect, threshold=0.68) is not None:
                return
            # Thử click fallback tọa độ nút ↩ nếu vẫn thấy nút Tham Chiến
            if self._find_ui("btn_boss_tham_chien.png", scr, rect, threshold=0.68) is not None:
                bx, by = self._rel_to_abs(rect, REL_BACK_ISLAND)
                self.bot.input.click(bx, by, post_delay=1.2, stop_check=self.bot.should_stop)
            else:
                return

    def run_boss_session(self) -> None:
        """Chạy trọn vẹn 1 phiên Auto Boss rồi quay về đảo tiếp tục lai."""
        slot_info = self.get_active_slot_key()
        if slot_info is None:
            return
        slot_key, boss_hour = slot_info
        was_manual = self._force_trigger_once
        self._force_trigger_once = False
        cfg = self._cfg()
        max_sec = max(120, int(cfg.get("max_duration_minutes", 20)) * 60)

        self.bot.stats.current_state = f"⚔ Đánh Boss {boss_hour}h"
        self.bot.on_stats(self.bot.stats)
        self.bot.log(f"=== ⚔ ĐẾN GIỜ BOSS {boss_hour}H — TẠM DỪNG LAI ĐỂ VÀO ĐÁNH BOSS ===")

        session_start = time.monotonic()
        rounds_fought = 0
        boss_killed = False

        try:
            if not self._enter_boss_lobby():
                self.bot.log("[BOSS] Không thấy Boss đang mở (có thể đã kết thúc sớm). Quay lại lai rồng!")
                if not was_manual:
                    self._completed_slots.add(slot_key)
                return

            self._maybe_buy_buffs(cfg)

            dead_confirm_streak = 0
            while not self.bot.should_stop() and (time.monotonic() - session_start) < max_sec:
                if not self.bot.wait_if_paused():
                    break
                # Giữ Watchdog không báo nhầm trong lúc chờ cooldown Boss
                self.bot._wd_last_change_ts = time.monotonic()

                scr, rect = self.bot.vision.capture_window()

                # 1. Nếu đang có popup Quay về -> bấm luôn
                if self._find_ui("btn_boss_quay_ve.png", scr, rect, threshold=0.68) is not None:
                    self._click_ui_or_rel("btn_boss_quay_ve.png", REL_QUAY_VE, scr, rect, threshold=0.68, post_delay=1.2)
                    continue

                # 2. Nếu đã ở trong trận đánh -> chiến đấu ngay
                if (
                    self._find_ui("btn_boss_summon.png", scr, rect, threshold=0.76) is not None
                    and self._find_ui("btn_boss_tham_chien.png", scr, rect, threshold=0.68) is None
                ):
                    rounds_fought += 1
                    self._fight_one_round(cfg, rounds_fought)
                    continue

                # 3. Kiểm tra Boss đã bị tiêu diệt chưa (xác nhận 2 khung liên tiếp cho chắc 100%)
                is_dead, dead_info = is_boss_dead_in_lobby(scr, text_matcher=self.bot.text_matcher)
                if is_dead:
                    dead_confirm_streak += 1
                    if dead_confirm_streak >= 2:
                        boss_killed = True
                        self.bot.log(f"[BOSS] 🏆 Boss đã bị tiêu diệt ({dead_info})! Chuẩn bị quay về đảo.")
                        break
                    self.bot.input.sleep_interruptible(0.8, self.bot.should_stop)
                    continue
                dead_confirm_streak = 0

                # 4. Bấm Tham Chiến (nếu đang đếm ngược thì game tự bỏ qua an toàn, về 0 sẽ vào trận ngay)
                self._click_ui_or_rel(
                    "btn_boss_tham_chien.png", REL_THAM_CHIEN, scr, rect, threshold=0.68, post_delay=1.2
                )

                # Kiểm tra nhanh xem đã vào trận chưa
                scr_after, rect_after = self.bot.vision.capture_window()
                if (
                    self._find_ui("btn_boss_tham_chien.png", scr_after, rect_after, threshold=0.68) is None
                    and self._find_ui("btn_boss_back_island.png", scr_after, rect_after, threshold=0.68) is None
                ):
                    rounds_fought += 1
                    self._fight_one_round(cfg, rounds_fought)
                else:
                    # Đang đếm ngược chờ hồi sinh -> ngủ nhẹ 1.4s rồi kiểm tra tiếp
                    self.bot.input.sleep_interruptible(1.4, self.bot.should_stop)

            if not was_manual:
                self._completed_slots.add(slot_key)

            self._exit_boss_to_island()
            elapsed_min = (time.monotonic() - session_start) / 60.0
            status_txt = "Boss đã bị tiêu diệt" if boss_killed else "Hết thời gian tối đa"
            summary = f"⚔ Xong Boss {boss_hour}h ({status_txt}) | Đánh {rounds_fought} lượt | {elapsed_min:.1f} phút -> Quay lại lai!"
            self.bot.log(summary)
            try:
                if self.bot.config.get("enable_remote_notify", False):
                    self.bot.notifier.send_async(f"[{self.bot.account_label}] {summary}")
            except Exception:
                pass
        finally:
            self.bot._wd_last_change_ts = time.monotonic()
            self.bot._wd_last_frame = None
