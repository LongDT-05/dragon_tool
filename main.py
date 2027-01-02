"""
main.py - DaoRong_tool v10.3 (Giao diện Studio 2026 — Gọn, Không Bóp Chữ, Dễ Dùng Tuyệt Đối)
- Thiết kế Top Navigation Bar hiện đại (loại bỏ sidebar trái cồng kềnh -> thêm +185px không gian ngang!).
- Khung gọn 920x620 (thu nhỏ tới 840x560 vẫn thoáng đẹp, không cắt bất kỳ nút hay chữ nào).
- Trang Luật Rồng dùng 5-tab chuyển đổi mượt mà + thanh AI Spotlight gõ tiếng Việt tự nhiên.
- Nút '?' hướng dẫn tại chỗ cho từng tính năng + Bảng Điều Khiển vừa khít 1 màn hình không cần cuộn.
"""

from __future__ import annotations

from collections import deque
import json
import math
import time
from session_health import inspect_display
from dragon_bag import scan_bag
import tempfile
import os
import re
import sys
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog
from typing import Tuple, Any, Dict, List, Optional

import customtkinter as ctk
import cv2
import numpy as np
from PIL import Image

try:
    import keyboard
except ImportError:
    keyboard = None

try:
    import winsound
except ImportError:
    winsound = None

from adb_controller import AdbController
from notifier import AlertNotifier
from yolo_vision import YoloLevel2Vision
from bot_engine import BotStats, DaoRongBot
from capture_tool import capture_region_from_bgr, capture_region_overlay, pick_point_overlay, select_box_overlay
from ocr_engine import DragonTextMatcher, format_rule_string, load_dragon_catalog, normalize_vn
from smart_ai import AnchorAutoCalibrator, NaturalRuleParser, PairStatsTracker, PersistentNameCache
from updater import (
    CURRENT_VERSION,
    DEFAULT_MANIFEST_URL,
    check_for_update,
    download_and_prepare_update,
    launch_updater_and_exit,
)
from vision import VisionEngine, enable_windows_dpi_awareness

BASE_DIR = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent
)
CONFIG_PATH = BASE_DIR / "config.json"
TEMPLATES_DIR = BASE_DIR / "templates"

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

# Bảng màu Studio 2026 (Obsidian Dark — tương phản cao, tiết chế màu sắc, chuyên nghiệp)
C = {
    "bg": "#080E18",
    "topbar": "#0E121B",
    "card": "#101C2D",
    "card2": "#1A2233",
    "console": "#0A0D14",
    "border": "#232D42",
    "text": "#F1F5F9",
    "sub": "#94A3B8",
    "muted": "#8CA0B9",
    "accent": "#52E2CF",
    "primary": "#1465C8",
    "primary_hv": "#1D4ED8",
    "green": "#10B981",
    "green_hv": "#059669",
    "amber": "#F59E0B",
    "red": "#F43F5E",
    "red_hv": "#E11D48",
    "purple": "#8B5CF6",
}

ACCURACY_PRESETS = {
    "Thoáng": {"button": 0.70, "nav_button": 0.68, "dragon": 0.70, "dragon_name": 0.80, "bag_full": 0.72, "nguyen_lieu": 0.66},
    "Chuẩn": {"button": 0.76, "nav_button": 0.72, "dragon": 0.75, "dragon_name": 0.85, "bag_full": 0.78, "nguyen_lieu": 0.70},
    "Chặt": {"button": 0.82, "nav_button": 0.78, "dragon": 0.82, "dragon_name": 0.90, "bag_full": 0.84, "nguyen_lieu": 0.76},
}

REQUIRED_UI_TEMPLATES = [
    ("btn_egg.png", "Quả trứng ở đảo lai", True),
    ("btn_start_breed.png", "Nút 'Lai Rồng'", True),
    ("btn_keep.png", "Nút 'Cất rồng'", True),
    ("btn_bless.png", "Nút 'Chúc phúc' (màu xanh lá)", True),
    ("btn_sell.png", "Nút 'Bán rồng'", True),
    ("btn_sell_confirm.png", "Nút xác nhận bán", True),
    ("msg_bag_full.png", "Thông báo 'Túi rồng đã đầy'", True),
    ("btn_close_x.png", "Dấu X đóng bảng Lai", True),
    ("btn_arrow_right.png", "Mũi tên chuyển đảo >", True),
    ("btn_arrow_left.png", "Mũi tên quay lại đảo <", True),
    ("btn_altar_center.png", "Tháp giữa đảo Tẩy Tủy", False),
    ("btn_dust_bottle.png", "Cái bình Hóa Bụi", True),
    ("dragon_nguyen_lieu.png", "Chữ 'Nguyên liệu' góc thẻ", True),
    ("btn_dust.png", "Nút 'Hóa Bụi'", True),
    ("btn_dust_confirm.png", "Nút 'Xác nhận' Hóa Bụi", True),
    ("btn_close_dust_x.png", "Dấu X đóng bảng Hóa Bụi", False),
    ("btn_keep_after_bless.png", "Nút 'Cất rồng' sau chúc phúc", False),
    ("icon_dragon_locked.png", "Ổ khóa trắng (né rồng khóa khi Hóa Bụi)", False),
    ("btn_home_island.png", "Nút Về Đảo màn phụ", False),
    ("btn_home_worldmap.png", "Nút Về Đảo World Map (nhà vàng)", False),
    ("slot_parent_empty.png", "Ô bố mẹ trống (kiểm chứng chống chọn nhầm)", False),
]


def ensure_directories() -> None:
    for sub in ["ui", "parents", "keep", "sell", "bless", "dust_targets", "protect_dust"]:
        (TEMPLATES_DIR / sub).mkdir(parents=True, exist_ok=True)


DUST_RARITIES = ("Phổ biến", "Nguyên Liệu", "Hiếm", "Cực hiếm", "Event")
PARENT_STAR_KEYS = ("selected_parent_1_stars", "selected_parent_2_stars")
PROFILES_DIR = BASE_DIR / "profiles"

def available_ram_gib() -> Optional[float]:
    """Read physical RAM available to Windows without polling WMI."""
    if sys.platform != "win32":
        return None
    import ctypes

    class MemoryStatus(ctypes.Structure):
        _fields_ = [
            ("length", ctypes.c_uint32), ("load", ctypes.c_uint32),
            ("total", ctypes.c_uint64), ("available", ctypes.c_uint64),
            ("remaining", ctypes.c_uint64 * 5),
        ]

    status = MemoryStatus()
    status.length = ctypes.sizeof(status)
    if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return status.available / (1024 ** 3)
    return None


def _nonnegative_int(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise ValueError("Cần số nguyên không âm")
    number = int(value)
    if number < 0:
        raise ValueError("Cần số nguyên không âm")
    return number


def _optional_parent_stars(value: Any) -> Optional[int]:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    stars = _nonnegative_int(value)
    if not 1 <= stars <= 99:
        raise ValueError("Số sao phải trong khoảng 1–99.")
    return stars


def _config_object(path: Path) -> Dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("Tệp cấu hình phải chứa một đối tượng JSON.")
    return data


def _finite_config_number(value: Any) -> bool:
    return (type(value) is int and abs(value) <= 2**53) or (type(value) is float and math.isfinite(value))


def _normalize_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    cfg = dict(cfg)
    for dict_k in ("drag", "drag_settings", "timing", "timings", "auto_stop", "confidence", "pins", "dragon_text_rules"):
        if dict_k in cfg and not isinstance(cfg.get(dict_k), dict):
            cfg[dict_k] = {}
    rules = cfg.get("dragon_text_rules", {})
    cfg["dragon_text_rules"] = {
        key: [rule for rule in rules[key] if isinstance(rule, str) and rule.strip()]
        if isinstance(rules.get(key), list) else []
        for key in ("bless", "keep", "sell")
    }
    for key, options in (
        ("accuracy_mode", ("Chuẩn", "Thoáng", "Chặt")),
        ("bot_mode", ("breed_and_dust", "breed_only")),
        ("control_mode", ("windows", "adb")),
        ("speed_preset", ("fast", "balanced", "safe")),
        ("unknown_dragon_action", ("keep", "pause", "sell")),
    ):
        if cfg.get(key) not in options:
            cfg[key] = options[0]
    rarities = cfg.get("dust_rarities", ["Nguyên Liệu"])
    cfg["dust_rarities"] = [rarity for rarity in DUST_RARITIES if rarity in rarities] if isinstance(rarities, list) else []
    for key, default in (
        ("window_title_keyword", "AUTO"), ("selected_parent_1", ""), ("selected_parent_2", ""),
        ("adb_path", ""), ("update_manifest_url", ""), ("active_profile", "Mặc định"),
        ("telegram_token", ""), ("telegram_chat_id", ""), ("discord_webhook", ""),
    ):
        value = cfg.get(key, default)
        cfg[key] = value if isinstance(value, str) else default
    for key, default in (("island_hops", 2), ("dust_max_star", 0), ("watchdog_seconds", 180), ("max_log_lines", 500)):
        try:
            cfg[key] = _nonnegative_int(cfg.get(key, default))
        except ValueError:
            cfg[key] = default
            if key == "dust_max_star":
                cfg["dust_rarities"] = []
    for key in PARENT_STAR_KEYS:
        try:
            cfg[key] = _optional_parent_stars(cfg.get(key))
        except ValueError:
            # Giữ lại giá trị sai để báo lỗi khi bắt đầu, tránh âm thầm bỏ điều kiện sao.
            pass
    auto_stop = dict(cfg.get("auto_stop", {}))
    for key in ("max_minutes", "max_breeds", "stop_on_rare_count"):
        try:
            auto_stop[key] = _nonnegative_int(auto_stop.get(key, 0))
        except ValueError:
            auto_stop[key] = 0
    for key in ("enabled", "stop_on_epic_or_event"):
        if not isinstance(auto_stop.get(key), bool):
            auto_stop[key] = False
    cfg["auto_stop"] = auto_stop
    if "ui_reference_window_size" not in cfg and "reference_window_size" in cfg:
        cfg["ui_reference_window_size"] = cfg["reference_window_size"]
    for key, default in (("ui_reference_window_size", [1330, 761]), ("dragon_reference_window_size", [0, 0])):
        try:
            size = cfg.get(key, default)
            if not isinstance(size, (list, tuple)):
                raise ValueError("Kích thước phải có chiều rộng và chiều cao")
            width, height = size
            cfg[key] = [_nonnegative_int(width), _nonnegative_int(height)]
        except (ValueError, TypeError):
            cfg[key] = default

    for key, default in (
        ("dust_only_session_bred", True), ("human_like_input", True), ("human_break_enabled", True),
        ("save_rare_snapshots", True), ("sound_alert", True), ("auto_check_update", True),
        ("watchdog_relaunch", True), ("use_color_check", True), ("auto_scale_templates", True),
        ("enable_text_ocr", True), ("verbose_log", False), ("collect_ai_dataset", False),
        ("enable_remote_notify", False),
    ):
        if not isinstance(cfg.get(key), bool):
            cfg[key] = default

    for key in ("timings", "timing", "confidence"):
        if key in cfg:
            cfg[key] = {
                name: value for name, value in cfg[key].items()
                if _finite_config_number(value) and value >= 0 and (key != "confidence" or 0 < value <= 1)
            }
    for key in ("drag_settings", "drag", "pins"):
        if key not in cfg:
            continue
        settings = {}
        for name, value in cfg[key].items():
            if name.endswith(("_roi", "_drag_start", "_drag_end", "_rel")):
                length = 4 if name.endswith("_roi") else 2
                if not isinstance(value, list) or len(value) != length or not all(_finite_config_number(v) for v in value):
                    continue
                if length == 4 and not (0 <= value[0] < value[2] <= 1 and 0 <= value[1] < value[3] <= 1):
                    continue
            elif not _finite_config_number(value) or value < 0:
                continue
            settings[name] = value
        cfg[key] = settings
    return cfg


def load_config() -> Dict[str, Any]:
    cfg: Dict[str, Any] = {}
    if CONFIG_PATH.is_file():
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                loaded = json.load(f)
                if isinstance(loaded, dict):
                    cfg = loaded
        except Exception:
            if "--smoke-test" in sys.argv:
                raise
            try:
                CONFIG_PATH.replace(CONFIG_PATH.with_suffix(".json.corrupt.bak"))
            except Exception:
                pass
            cfg = {}
    if not isinstance(cfg.get("dragon_text_rules"), dict):
        cfg["dragon_text_rules"] = {"bless": [], "keep": [], "sell": []}
    for k in ("bless", "keep", "sell"):
        if not isinstance(cfg["dragon_text_rules"].get(k), list):
            cfg["dragon_text_rules"][k] = []
    for dict_k in ("drag", "timing", "timings", "auto_stop", "confidence"):
        if dict_k in cfg and not isinstance(cfg.get(dict_k), dict):
            cfg[dict_k] = {}
    cfg.setdefault("accuracy_mode", "Chuẩn")
    cfg.setdefault("bot_mode", "breed_and_dust")
    cfg.setdefault("control_mode", "windows")
    cfg.setdefault("dust_rarities", ["Nguyên Liệu"])
    cfg.setdefault("dust_only_session_bred", True)
    cfg.setdefault("human_like_input", True)
    cfg.setdefault("human_break_enabled", True)
    cfg.setdefault("save_rare_snapshots", True)
    cfg.setdefault("sound_alert", True)
    cfg.setdefault("verbose_log", False)
    # Tự động nâng cấp thông số vuốt thanh rồng & khung quét cho người dùng nâng từ bản cũ (< v11.0)
    # mà vẫn giữ nguyên 100% luật rồng, cặp bố mẹ, ghim tọa độ và hồ sơ!
    try:
        _schema_v = int(cfg.get("config_schema_version", 0) or 0)
    except (TypeError, ValueError):
        _schema_v = 0
    if _schema_v < 12:
        drag = cfg.setdefault("drag", {})
        drag["bottom_bar_roi"] = [0.15, 0.62, 0.61, 0.89]
        drag["bottom_drag_start"] = [0.44, 0.75]
        drag["bottom_drag_end"] = [0.30, 0.75]
        drag["drag_duration"] = 0.62
        drag["drag_hold_end"] = 0.14
        drag["result_name_roi"] = [0.57, 0.285, 0.78, 0.348]
        timing = cfg.setdefault("timing", {})
        timing["scroll_settle_delay"] = 0.38
        cfg["config_schema_version"] = 12
    # v12.1: Khôi phục ui_reference_window_size về chuẩn [1330, 761] của bộ nút UI tích hợp sẵn
    # (tránh lỗi bấm 'Lưu cỡ giả lập' khi cửa sổ nhỏ làm phóng đại sai toàn bộ 22 nút UI!)
    if _schema_v < 13:
        cfg["ui_reference_window_size"] = [1330, 761]
        cfg["config_schema_version"] = 13
        try:
            save_config(cfg)
        except Exception:
            pass
    return cfg


def save_config(cfg: Dict[str, Any], path: Optional[Path] = None) -> None:
    if "--smoke-test" in sys.argv:
        return
    path = CONFIG_PATH if path is None else path
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.",
            suffix=".tmp", delete=False,
        ) as f:
            temp_path = Path(f.name)
            json.dump(cfg, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        temp_path.replace(path)
    finally:
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass


class DaoRongStudioV10(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        enable_windows_dpi_awareness()
        ensure_directories()

        self.title(f"DaoRong_tool v{CURRENT_VERSION}")
        self.geometry("1080x740")
        self.minsize(880, 580)
        self.configure(fg_color=C["bg"])

        ico_file = BASE_DIR / "app_icon.ico"
        if ico_file.is_file():
            try:
                self.iconbitmap(str(ico_file))
            except Exception:
                pass

        self.config_data = load_config()
        if self.config_data.get("economy_mode"):
            # Set once before launching workers, never during a parallel OpenCV call.
            cv2.setNumThreads(1)
        self.catalog = load_dragon_catalog(BASE_DIR)
        self.bot: Optional[DaoRongBot] = None
        self.multi_bots: Dict[str, DaoRongBot] = {}
        self.adb_ctrl = AdbController(BASE_DIR, self.config_data.get("adb_path", ""))
        self.adb_device_vars: Dict[str, tk.BooleanVar] = {}
        self.adb_device_status_lbls: Dict[str, ctk.CTkLabel] = {}
        self.adb_device_btns: Dict[str, ctk.CTkButton] = {}

        self.shared_text_matcher = DragonTextMatcher(catalog=self.catalog)
        self.shared_name_cache = PersistentNameCache(TEMPLATES_DIR / "auto_learned")
        self.shared_calibrator = AnchorAutoCalibrator()
        self.shared_pair_stats = PairStatsTracker(BASE_DIR / "pair_stats.json")
        self.rule_parser = NaturalRuleParser(self.catalog)
        self.shared_yolo = YoloLevel2Vision(BASE_DIR / "models")

        self._mini_hud: Optional[ctk.CTkToplevel] = None
        self._hud_lbl_status: Optional[ctk.CTkLabel] = None
        self._hud_lbl_kpi: Optional[ctk.CTkLabel] = None
        self._pending_update_info = None
        self._update_in_progress = False
        self._last_notified_update_ver = ""
        self._log_line_count = 0
        self._log_pending = deque(maxlen=1000)

        self._pages: Dict[str, ctk.CTkFrame] = {}
        self._nav_btns: Dict[str, ctk.CTkButton] = {}
        self._ui_status_lbls: Dict[str, ctk.CTkLabel] = {}
        self._stat_lbls: Dict[str, ctk.CTkLabel] = {}
        self._active_rule_tab = "bless"

        self._probe_busy = False
        self._build_layout()
        self._refresh_session_panel()
        self.after(150, self._flush_log)
        self._refresh_all_lists()
        self._show_page("dashboard")
        if "--smoke-test" not in sys.argv:
            error_log = BASE_DIR / "update-error.log"
            if error_log.is_file():
                self.append_log("[CẢNH BÁO] Lần cập nhật trước gặp lỗi. Xem update-error.log trong thư mục ứng dụng.")
            self._register_hotkeys()
            self._poll_emulator_status()
        if self.config_data.get("auto_check_update", True):
            self.after(3000, self._periodic_update_check)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ------------------------------------------------------------------
    # Helper UI: Nút '?' hướng dẫn tại chỗ
    # ------------------------------------------------------------------
    def _help_btn(self, parent, title: str, guide_text: str):
        return ctk.CTkButton(
            parent, text="?", width=20, height=20, corner_radius=10,
            fg_color=C["card2"], hover_color=C["primary"], text_color=C["accent"],
            font=ctk.CTkFont("Segoe UI", 10, "bold"),
            command=lambda t=title, g=guide_text: messagebox.showinfo(f"Hướng dẫn: {t}", g, parent=self),
        )

    # ------------------------------------------------------------------
    # KHUNG GIAO DIỆN STUDIO 2026: Top Navigation Bar + Full-Width Content
    # ------------------------------------------------------------------
    def _build_layout(self) -> None:
        # 1. TOP NAVIGATION BAR (54px — không chiếm chiều ngang như sidebar!)
        topbar = ctk.CTkFrame(self, height=54, corner_radius=0, fg_color=C["topbar"])
        topbar.pack(side="top", fill="x")
        topbar.pack_propagate(False)
        ctk.CTkFrame(self, height=1, fg_color=C["border"]).pack(side="top", fill="x")

        # Brand trái
        brand_box = ctk.CTkFrame(topbar, fg_color="transparent")
        brand_box.pack(side="left", padx=(16, 12))
        ctk.CTkLabel(
            brand_box, text="DaoRong_tool", font=ctk.CTkFont("Segoe UI", 16, "bold"), text_color=C["accent"]
        ).pack(side="left")
        ctk.CTkLabel(
            brand_box, text=f"v{CURRENT_VERSION}", font=ctk.CTkFont("Consolas", 11, "bold"),
            fg_color=C["card2"], text_color=C["sub"], corner_radius=6, padx=6, pady=1
        ).pack(side="left", padx=(7, 0))

        # 3 Pill Navigation ở giữa-trái
        nav_pill = ctk.CTkFrame(topbar, corner_radius=10, fg_color=C["bg"], border_width=1, border_color=C["border"])
        nav_pill.pack(side="left", padx=8, pady=9)
        for key, label in [
            ("dashboard", "Điều khiển"),
            ("dragons", "Luật rồng"),
            ("settings", "Cài đặt"),
        ]:
            b = ctk.CTkButton(
                nav_pill, text=label, width=88, height=30, corner_radius=8,
                fg_color="transparent", hover_color=C["card2"], text_color=C["sub"],
                font=ctk.CTkFont("Segoe UI", 12, "bold"),
                command=lambda k=key: self._show_page(k),
            )
            b.pack(side="left", padx=2, pady=2)
            self._nav_btns[key] = b

        # Cụm tiện ích bên phải Topbar: Trạng thái giả lập + Kiểm tra + Mini-HUD + Cập nhật
        right_tools = ctk.CTkFrame(topbar, fg_color="transparent")
        right_tools.pack(side="right", padx=14)

        self.btn_check_update = ctk.CTkButton(
            right_tools, text="⬇ Cập nhật", width=82, height=30, corner_radius=8,
            fg_color=C["card2"], hover_color=C["primary"], text_color=C["text"],
            font=ctk.CTkFont("Segoe UI", 11, "bold"),
            command=lambda: self._check_update_async(silent=False),
        )
        self.btn_check_update.pack(side="right", padx=(6, 0))

        ctk.CTkButton(
            right_tools, text="📌 HUD", width=66, height=30, corner_radius=8,
            fg_color=C["card2"], hover_color=C["border"], text_color=C["accent"],
            font=ctk.CTkFont("Segoe UI", 11, "bold"), command=self._toggle_mini_hud,
        ).pack(side="right", padx=(6, 0))

        ctk.CTkButton(
            right_tools, text="🩺 Kiểm tra", width=78, height=30, corner_radius=8,
            fg_color=C["card2"], hover_color=C["border"], text_color=C["green"],
            font=ctk.CTkFont("Segoe UI", 11, "bold"), command=self._run_preflight_ui,
        ).pack(side="right", padx=(6, 0))




        # 2. THANH THÔNG BÁO CẬP NHẬT (ẨN MẶC ĐỊNH)
        self.update_banner = ctk.CTkFrame(self, corner_radius=0, fg_color="#451A03")
        self.lbl_update_banner = ctk.CTkLabel(
            self.update_banner, text="", font=ctk.CTkFont("Segoe UI", 12, "bold"), text_color="#FDE68A"
        )
        self.lbl_update_banner.pack(side="left", padx=16, pady=6)
        ctk.CTkButton(
            self.update_banner, text="✕", width=26, height=24, corner_radius=6,
            fg_color="transparent", hover_color="#78350F", text_color="#FDE68A",
            command=lambda: self.update_banner.pack_forget(),
        ).pack(side="right", padx=(4, 12), pady=5)
        ctk.CTkButton(
            self.update_banner, text="Cập nhật ngay", width=110, height=26, corner_radius=6,
            fg_color=C["amber"], hover_color="#D97706", text_color="#451A03",
            font=ctk.CTkFont("Segoe UI", 11, "bold"), command=self._apply_pending_update,
        ).pack(side="right", pady=5)

        # 3. KHU NỘI DUNG CHÍNH (TOÀN BỘ CHIỀU NGANG!)
        self.content = ctk.CTkFrame(self, fg_color="transparent")
        self.content.pack(fill="both", expand=True, padx=16, pady=12)

        self._build_page_dashboard()
        self._build_page_dragons()
        self._build_page_settings()

    def _show_page(self, key: str) -> None:
        for k, page in self._pages.items():
            if k == key:
                page.pack(fill="both", expand=True)
            else:
                page.pack_forget()
        for k, btn in self._nav_btns.items():
            if k == key:
                btn.configure(fg_color=C["primary"], text_color="#FFFFFF")
            else:
                btn.configure(fg_color="transparent", text_color=C["sub"])
        if key == "settings":
            self._refresh_pair_stats_ui()

    # ------------------------------------------------------------------
    # TRANG 1: BẢNG ĐIỀU KHIỂN (VỪA KHÍT 1 MÀN HÌNH, KHÔNG BÓP CHỮ)
    # ------------------------------------------------------------------
    def _build_page_dashboard(self) -> None:
        page = ctk.CTkScrollableFrame(self.content, fg_color="transparent", scrollbar_button_color=C["border"])
        self._pages["dashboard"] = page

        # --- HÀNG 1: HERO ACTION BAR + KPI STRIP ---
        hero = ctk.CTkFrame(page, corner_radius=12, fg_color=C["card"], border_width=1, border_color=C["border"])
        hero.pack(fill="x", pady=(0, 10))

        hero_top = ctk.CTkFrame(hero, fg_color="transparent")
        hero_top.pack(fill="x", padx=14, pady=10)

        self.btn_play_pause = ctk.CTkButton(
            hero_top, text="▶  BẮT ĐẦU (Ctrl+Enter)", width=185, height=38, corner_radius=9,
            fg_color=C["green"], hover_color=C["green_hv"], text_color="#052E16",
            font=ctk.CTkFont("Segoe UI", 12, "bold"), command=self.on_toggle_start_stop,
        )
        self.btn_play_pause.pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            hero_top, text="↻ Chạy lại", width=95, height=38, corner_radius=9,
            fg_color=C["card2"], hover_color=C["primary"], text_color=C["text"],
            font=ctk.CTkFont("Segoe UI", 12, "bold"), command=self.on_restart_from_egg,
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            hero_top, text="■ Dừng (ESC)", width=102, height=38, corner_radius=9,
            fg_color="#3B0D16", hover_color=C["red"], text_color="#FDA4AF",
            font=ctk.CTkFont("Segoe UI", 12, "bold"), command=self.on_stop_all,
        ).pack(side="left", padx=(0, 12))

        self.lbl_badge = ctk.CTkLabel(
            hero_top, text=" ● Sẵn sàng ", corner_radius=12, fg_color="#064E3B", text_color="#6EE7B7",
            font=ctk.CTkFont("Segoe UI", 11, "bold"), height=28, padx=8,
        )
        self.lbl_badge.pack(side="right")

        self.lbl_state = ctk.CTkLabel(
            hero_top, text="Sẵn sàng", font=ctk.CTkFont("Segoe UI", 12, "bold"), text_color=C["accent"]
        )
        self.lbl_state.pack(side="right", padx=(0, 10))

        # KPI Strip gọn nằm ngay đáy Hero Card (không chiếm thêm hàng card riêng)
        ctk.CTkFrame(hero, height=1, fg_color=C["border"]).pack(fill="x", padx=14)
        kpi_bar = ctk.CTkFrame(hero, fg_color="transparent")
        kpi_bar.pack(fill="x", padx=14, pady=7)
        for idx, (k, title, col) in enumerate([
            ("breeds", "ĐÃ LAI", C["accent"]),
            ("kept", "ĐÃ CẤT", C["green"]),
            ("blessed", "CHÚC PHÚC", C["amber"]),
            ("sold", "ĐÃ BÁN", C["red"]),
            ("dusted", "HÓA BỤI", C["purple"]),
            ("rare_total", "RỒNG QUÝ ★", "#FACC15"),
        ]):
            cell = ctk.CTkFrame(kpi_bar, fg_color="transparent")
            cell.grid(row=0, column=idx, sticky="ew")
            kpi_bar.columnconfigure(idx, weight=1)
            ctk.CTkLabel(cell, text=title, font=ctk.CTkFont("Segoe UI", 10, "bold"), text_color=C["muted"]).pack(side="left", padx=(0, 6))
            lbl = ctk.CTkLabel(cell, text="0", font=ctk.CTkFont("Segoe UI", 15, "bold"), text_color=col)
            lbl.pack(side="left")
            self._stat_lbls[k] = lbl

        health = ctk.CTkFrame(page, corner_radius=12, fg_color=C["card"], border_width=1, border_color=C["border"])
        health.pack(fill="x", pady=(0, 10))
        self.lbl_ld_status = ctk.CTkLabel(health, text="● Chờ thiết bị", text_color=C["accent"],
                                         font=ctk.CTkFont("Segoe UI", 12, "bold"))
        self.lbl_ld_status.grid(row=0, column=0, sticky="w", padx=14, pady=(6, 0))
        health.columnconfigure(1, weight=1)
        self.session_readout = ctk.CTkLabel(health, text="", text_color=C["text"],
                                            font=ctk.CTkFont("Consolas", 12))
        self.session_readout.grid(row=0, column=1, sticky="w", padx=8, pady=(6, 0))
        self.probe_readout = ctk.CTkLabel(health, text="Chừa 2 ô · Mở Túi chứa rồng trên đảo trứng trước khi bắt đầu",
                                         text_color=C["sub"], font=ctk.CTkFont("Segoe UI", 12))
        self.probe_readout.grid(row=1, column=0, columnspan=2, sticky="w", padx=14, pady=(0, 6))
        self.probe_button = ctk.CTkButton(health, text="Đọc màn hình ADB", width=144, height=34,
                                          fg_color=C["card2"], text_color=C["accent"], hover_color=C["border"],
                                          command=self._probe_adb)
        self.probe_button.grid(row=0, column=2, rowspan=2, padx=12)
        self.bag_button = ctk.CTkButton(health, text="Quét túi rồng", width=116, height=34,
                                         command=lambda: self._probe_adb(bag=True))
        self.bag_button.grid(row=0, column=3, rowspan=2, padx=(0, 12))
        # --- HÀNG 2: CHIA 2 CỘT CÂN ĐỐI (TRÁI 62% CẤU HÌNH CHẠY | PHẢI 38% RỒNG QUÝ) ---
        mid = ctk.CTkFrame(page, fg_color="transparent")
        mid.pack(fill="x", pady=(0, 10))
        mid.columnconfigure(0, weight=62)
        mid.columnconfigure(1, weight=38)

        # Cột trái: Thẻ Cấu hình chạy nhanh
        cfg_card = ctk.CTkFrame(mid, corner_radius=12, fg_color=C["card"], border_width=1, border_color=C["border"])
        cfg_card.grid(row=0, column=0, sticky="nsew", padx=(0, 10))

        # Dòng 1: Chế độ chạy + Điều khiển
        r1 = ctk.CTkFrame(cfg_card, fg_color="transparent")
        r1.pack(fill="x", padx=12, pady=(10, 6))
        self._mode_to_vn = {"breed_and_dust": "Lai + Hóa Bụi", "breed_only": "Chỉ Auto Lai"}
        self._mode_from_vn = {v: k for k, v in self._mode_to_vn.items()}
        self.var_bot_mode_vn = tk.StringVar(value=self._mode_to_vn.get(self.config_data.get("bot_mode", "breed_and_dust"), "Lai + Hóa Bụi"))
        ctk.CTkLabel(r1, text="Chế độ:", font=ctk.CTkFont("Segoe UI", 11, "bold"), text_color=C["sub"]).pack(side="left", padx=(0, 6))
        ctk.CTkSegmentedButton(
            r1, values=["Lai + Hóa Bụi", "Chỉ Auto Lai"], variable=self.var_bot_mode_vn,
            height=28, corner_radius=7, font=ctk.CTkFont("Segoe UI", 11, "bold"),
            command=lambda _v: self._on_mode_changed(),
        ).pack(side="left", padx=(0, 12))

        self._ctrl_to_vn = {"windows": "Chuột Thường", "adb": "Chạy Ngầm ADB"}
        self._ctrl_from_vn = {v: k for k, v in self._ctrl_to_vn.items()}
        self.var_ctrl_mode_vn = tk.StringVar(value=self._ctrl_to_vn.get(self.config_data.get("control_mode", "windows"), "Chuột Thường"))
        ctk.CTkSegmentedButton(
            r1, values=["Chuột Thường", "Chạy Ngầm ADB"], variable=self.var_ctrl_mode_vn,
            height=28, corner_radius=7, font=ctk.CTkFont("Segoe UI", 11, "bold"),
            command=lambda _v: self._on_ctrl_mode_changed(),
        ).pack(side="left")
        self._help_btn(
            r1, "Chế độ chạy & Chạy Ngầm ADB",
            "• Lai + Hóa Bụi: đầy túi tự sang đảo Tẩy Tủy hóa bụi (né rồng khóa 🔒).\n"
            "• Chỉ Auto Lai: săn rồng hiếm / làm nhiệm vụ, đầy túi tự dừng & báo chuông.\n"
            "• Chạy Ngầm ADB: bật Gỡ lỗi ADB 1 lần trong LDPlayer để treo ngầm không chiếm chuột và chạy nhiều acc cùng lúc!"
        ).pack(side="right")

        # Khung chọn nhiều thiết bị ADB (chỉ hiện khi chọn Chạy Ngầm ADB)
        self.adb_panel = ctk.CTkFrame(cfg_card, corner_radius=8, fg_color=C["console"], border_width=1, border_color=C["border"])
        adb_hdr = ctk.CTkFrame(self.adb_panel, fg_color="transparent")
        adb_hdr.pack(fill="x", padx=10, pady=(6, 3))
        ctk.CTkLabel(adb_hdr, text="Thiết bị ADB", font=ctk.CTkFont("Segoe UI", 11, "bold"), text_color=C["green"]).pack(side="left")
        self.lbl_memory = ctk.CTkLabel(adb_hdr, text="", font=ctk.CTkFont("Segoe UI", 11))
        self.lbl_memory.pack(side="left", padx=12)
        ctk.CTkButton(adb_hdr, text="Quét ADB", width=76, height=24, corner_radius=6, fg_color=C["primary"], font=ctk.CTkFont("Segoe UI", 10, "bold"), command=self._scan_adb_devices).pack(side="right")
        self.adb_list_frame = ctk.CTkFrame(self.adb_panel, fg_color="transparent")
        self.adb_list_frame.pack(fill="x", padx=10, pady=(0, 6))

        # Dòng 2: Chọn 2 rồng bố mẹ
        r2 = ctk.CTkFrame(cfg_card, fg_color="transparent")
        r2.pack(fill="x", padx=12, pady=4)
        ctk.CTkLabel(r2, text="Bố/Mẹ:", font=ctk.CTkFont("Segoe UI", 11, "bold"), text_color=C["sub"]).pack(side="left", padx=(0, 6))
        self._thumb_refs: Dict[str, Any] = {}
        self.lbl_thumb_p1 = ctk.CTkLabel(r2, text="", width=28, height=28, corner_radius=6, fg_color=C["console"])
        self.lbl_thumb_p1.pack(side="left", padx=(0, 4))
        self.var_p1 = tk.StringVar(value=self.config_data.get("selected_parent_1", "") or "(Chưa có mẫu)")
        self.combo_p1 = ctk.CTkOptionMenu(
            r2, variable=self.var_p1, values=["(Chưa có mẫu)"], width=136, height=28, corner_radius=7, dynamic_resizing=False,
            fg_color=C["console"], button_color=C["card2"], font=ctk.CTkFont("Segoe UI", 11),
            command=lambda _v: self._refresh_parent_thumbs(),
        )
        self.combo_p1.pack(side="left", padx=(0, 6))

        self.lbl_thumb_p2 = ctk.CTkLabel(r2, text="", width=28, height=28, corner_radius=6, fg_color=C["console"])
        self.lbl_thumb_p2.pack(side="left", padx=(0, 4))
        self.var_p2 = tk.StringVar(value=self.config_data.get("selected_parent_2", "") or "(Chưa có mẫu)")
        self.combo_p2 = ctk.CTkOptionMenu(
            r2, variable=self.var_p2, values=["(Chưa có mẫu)"], width=136, height=28, corner_radius=7, dynamic_resizing=False,
            fg_color=C["console"], button_color=C["card2"], font=ctk.CTkFont("Segoe UI", 11),
            command=lambda _v: self._refresh_parent_thumbs(),
        )
        self.combo_p2.pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            r2, text="+ Chụp", width=64, height=28, corner_radius=7, fg_color=C["primary"], hover_color=C["primary_hv"],
            font=ctk.CTkFont("Segoe UI", 11, "bold"),
            command=lambda: self._capture_dragon_template("parents", "Rồng Bố/Mẹ", ""),
        ).pack(side="left", padx=(0, 4))
        ctk.CTkButton(
            r2, text="↻", width=28, height=28, corner_radius=7, fg_color=C["card2"], text_color=C["amber"],
            command=self._reset_parent_selection,
        ).pack(side="left")

        guard = ctk.CTkFrame(cfg_card, corner_radius=9, fg_color=C["console"])
        guard.pack(fill="x", padx=12, pady=4)
        self.parent_stars = []
        for i, key in enumerate(PARENT_STAR_KEYS):
            var = tk.StringVar(value=str(self.config_data.get(key) or ""))
            self.parent_stars.append(var)
            parent = (self.var_p1, self.var_p2)[i]
            parent.trace_add("write", lambda *_, v=var: v.set(""))
            ctk.CTkLabel(guard, text=("Bố ★", "Mẹ ★")[i], text_color=C["accent"]).pack(side="left", padx=8)
            ctk.CTkEntry(guard, textvariable=var, width=46, height=26, border_width=1).pack(side="left", pady=6)
        self.scope_label = ctk.CTkLabel(guard, text="", font=ctk.CTkFont("Segoe UI", 12, "bold"))
        self.scope_label.pack(side="right", padx=12)
        self._refresh_scope()

        # Dòng 3: Tốc độ + Rồng chưa có luật
        r3 = ctk.CTkFrame(cfg_card, fg_color="transparent")
        r3.pack(fill="x", padx=12, pady=(4, 10))
        self._spd_to_vn = {"fast": "Nhanh", "balanced": "Vừa", "safe": "Chậm"}
        self._spd_from_vn = {v: k for k, v in self._spd_to_vn.items()}
        self.var_speed_vn = tk.StringVar(value=self._spd_to_vn.get(self.config_data.get("speed_preset", "fast"), "Nhanh"))
        ctk.CTkLabel(r3, text="Tốc độ:", font=ctk.CTkFont("Segoe UI", 11, "bold"), text_color=C["sub"]).pack(side="left", padx=(0, 6))
        ctk.CTkSegmentedButton(r3, values=["Nhanh", "Vừa", "Chậm"], variable=self.var_speed_vn, height=26, corner_radius=7, font=ctk.CTkFont("Segoe UI", 11)).pack(side="left", padx=(0, 14))

        self._unk_map_to_vn = {"keep": "Cất", "pause": "Dừng", "sell": "Bán"}
        self._unk_map_from_vn = {v: k for k, v in self._unk_map_to_vn.items()}
        self.var_unknown_vn = tk.StringVar(value=self._unk_map_to_vn.get(self.config_data.get("unknown_dragon_action", "keep"), "Cất"))
        ctk.CTkLabel(r3, text="Rồng lạ:", font=ctk.CTkFont("Segoe UI", 11, "bold"), text_color=C["sub"]).pack(side="left", padx=(0, 6))
        self.unknown_buttons = ctk.CTkSegmentedButton(r3, values=["Cất", "Dừng", "Bán"], variable=self.var_unknown_vn, height=26, corner_radius=7, font=ctk.CTkFont("Segoe UI", 11))
        self.unknown_buttons.pack(side="left")
        self.keep_all = tk.BooleanVar(value=bool(self.config_data.get("keep_all_results", False)))
        ctk.CTkSwitch(r3, text="Cất tất cả", variable=self.keep_all, command=self._on_keep_all,
                      font=ctk.CTkFont("Segoe UI", 12, "bold")).pack(side="left", padx=16)
        if self.keep_all.get():
            self.unknown_buttons.configure(state="disabled")
        self.guard_bag = tk.BooleanVar(value=self.config_data.get("guard_bag", True))
        self.guard_switch = ctk.CTkCheckBox(r3, text="Chừa 2 ô (ADB)", variable=self.guard_bag,
                                            checkbox_width=18, checkbox_height=18,
                                            state="normal" if self.keep_all.get() else "disabled")
        self.guard_switch.pack(side="left")

        # Cột phải: Rồng Quý Vừa Nổ (+ 2 nút cài mục tiêu nhanh cho người mới)
        rare_card = ctk.CTkFrame(mid, corner_radius=12, fg_color=C["card"], border_width=1, border_color=C["border"])
        rare_card.grid(row=0, column=1, sticky="nsew")
        rhdr = ctk.CTkFrame(rare_card, fg_color="transparent")
        rhdr.pack(fill="x", padx=12, pady=(8, 4))
        ctk.CTkLabel(rhdr, text="★ RỒNG QUÝ", font=ctk.CTkFont("Segoe UI", 11, "bold"), text_color="#FACC15").pack(side="left")
        ctk.CTkButton(rhdr, text="Cày Bụi", width=62, height=22, corner_radius=6, fg_color="#064E3B", hover_color="#047857", font=ctk.CTkFont("Segoe UI", 10, "bold"), command=lambda: self._quick_goal_setup("dust")).pack(side="right", padx=(4, 0))
        ctk.CTkButton(rhdr, text="Săn Hiếm", width=66, height=22, corner_radius=6, fg_color="#78350F", hover_color="#92400E", font=ctk.CTkFont("Segoe UI", 10, "bold"), command=lambda: self._quick_goal_setup("hunt")).pack(side="right")

        self.lb_rare_drops = tk.Listbox(
            rare_card, bg=C["console"], fg="#FDE047", font=("Segoe UI", 9),
            relief=tk.FLAT, highlightthickness=0, height=5,
        )
        self.lb_rare_drops.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        self._on_mode_changed()
        self._on_ctrl_mode_changed()

        # --- HÀNG 3: NHẬT KÝ HOẠT ĐỘNG (FULL WIDTH, SẠCH ĐẸP) ---
        log_card = ctk.CTkFrame(page, corner_radius=12, fg_color=C["card"], border_width=1, border_color=C["border"])
        log_card.pack(fill="both", expand=True)

        lhdr = ctk.CTkFrame(log_card, fg_color="transparent")
        lhdr.pack(fill="x", padx=12, pady=(8, 4))
        self.lbl_speed_rate = ctk.CTkLabel(
            lhdr, text="NHẬT KÝ HOẠT ĐỘNG  •  0.0 lượt/phút",
            font=ctk.CTkFont("Segoe UI", 11, "bold"), text_color=C["sub"],
        )
        self.lbl_speed_rate.pack(side="left")
        ctk.CTkButton(lhdr, text="Xóa", width=52, height=24, corner_radius=6, fg_color=C["card2"], command=self._clear_log).pack(side="right")
        ctk.CTkButton(lhdr, text="Sao chép", width=70, height=24, corner_radius=6, fg_color=C["card2"], command=self._copy_log).pack(side="right", padx=(0, 6))

        log_wrap = ctk.CTkFrame(log_card, corner_radius=8, fg_color=C["console"])
        log_wrap.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.txt_log = tk.Text(
            log_wrap, state=tk.DISABLED, bg=C["console"], fg=C["text"],
            font=("Consolas", 9), relief=tk.FLAT, wrap=tk.WORD, padx=10, pady=8, highlightthickness=0,
        )
        self.txt_log.tag_config("ok", foreground="#34D399")
        self.txt_log.tag_config("warn", foreground="#FBBF24")
        self.txt_log.tag_config("err", foreground="#FB7185")
        self.txt_log.tag_config("info", foreground="#52E2CF")
        sb = ctk.CTkScrollbar(log_wrap, command=self.txt_log.yview)
        self.txt_log.configure(yscrollcommand=sb.set)
        self.txt_log.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y", padx=2, pady=2)

    # ------------------------------------------------------------------
    # TRANG 2: LUẬT RỒNG (AI SPOTLIGHT + 5-TAB KHÔNG BAO GIỜ CẮT CHỮ)
    # ------------------------------------------------------------------
    def _build_page_dragons(self) -> None:
        page = ctk.CTkFrame(self.content, fg_color="transparent")
        self._pages["dragons"] = page

        # Thanh AI Spotlight ở trên cùng
        ai_card = ctk.CTkFrame(page, corner_radius=12, fg_color="#0F1B33", border_width=1, border_color=C["primary"])
        ai_card.pack(fill="x", pady=(0, 10))

        ai_top = ctk.CTkFrame(ai_card, fg_color="transparent")
        ai_top.pack(fill="x", padx=12, pady=(8, 4))
        ctk.CTkLabel(ai_top, text="AI CÀI LUẬT BẰNG TIẾNG VIỆT (100% offline)", font=ctk.CTkFont("Segoe UI", 12, "bold"), text_color=C["accent"]).pack(side="left")
        self._help_btn(
            ai_top, "AI Cài Luật Tiếng Việt",
            "Gõ 1 câu tiếng Việt tự nhiên về hành động (Bán / Cất / Chúc phúc / Hóa bụi toàn bộ) + tên rồng hoặc độ hiếm + số sao.\n\n"
            "Ví dụ:\n• Bán hết phổ biến, cất nguyên liệu, giữ hiếm và cực hiếm\n• Cất và hóa bụi toàn bộ rồng lai ra, chỉ chúc phúc Rồng Lửa Xanh Biển (24 sao)"
        ).pack(side="left", padx=(6, 0))

        ctk.CTkButton(ai_top, text="Thử đọc rồng", width=95, height=24, corner_radius=6, fg_color=C["card2"], hover_color=C["primary"], font=ctk.CTkFont("Segoe UI", 10, "bold"), command=self._test_read_live_dragon).pack(side="right", padx=(6, 0))

        ai_in = ctk.CTkFrame(ai_card, fg_color="transparent")
        ai_in.pack(fill="x", padx=12, pady=(2, 10))
        self.var_ai_rule = tk.StringVar(value="")
        ctk.CTkEntry(
            ai_in, textvariable=self.var_ai_rule, height=34, corner_radius=8, fg_color=C["console"],
            placeholder_text="Vd: 'Cất và hóa bụi toàn bộ rồng lai ra, chỉ chúc phúc Rồng Lửa Xanh Biển (24 sao)'...",
        ).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(
            ai_in, text="Phân tích & Áp dụng", width=145, height=34, corner_radius=8,
            fg_color=C["primary"], hover_color=C["primary_hv"], font=ctk.CTkFont("Segoe UI", 12, "bold"),
            command=self._apply_ai_natural_rule,
        ).pack(side="right")

        preset_bar = ctk.CTkFrame(ai_card, fg_color="transparent")
        preset_bar.pack(fill="x", padx=12, pady=(0, 8))
        ctk.CTkLabel(preset_bar, text="Mẫu nhanh:", font=ctk.CTkFont("Segoe UI", 11, "bold"), text_color=C["sub"]).pack(side="left", padx=(0, 6))
        for p_lbl, p_txt in [
            ("✨ Săn Cực hiếm ≥23★", "chúc phúc cực hiếm >= 23 sao, cất hiếm, cất cực hiếm, bán phổ biến, bán nguyên liệu"),
            ("🛡️ Giữ Hiếm & Cực hiếm", "cất hiếm, cất cực hiếm, bán phổ biến, bán nguyên liệu"),
            ("💰 Bán hết (Cày lượt)", "bán toàn bộ rồng"),
            ("🧪 Cày Bụi (Cất hết)", "cất toàn bộ rồng"),
        ]:
            ctk.CTkButton(
                preset_bar, text=p_lbl, height=24, corner_radius=6,
                fg_color=C["card2"], hover_color=C["primary"], text_color=C["text"],
                font=ctk.CTkFont("Segoe UI", 10, "bold"),
                command=lambda t=p_txt: self._apply_preset_rule(t),
            ).pack(side="left", padx=(0, 6))

        # Chia 2 cột đều 50/50
        split = ctk.CTkFrame(page, fg_color="transparent")
        split.pack(fill="both", expand=True)
        split.columnconfigure(0, weight=1)
        split.columnconfigure(1, weight=1)
        split.rowconfigure(0, weight=1)

        # ---- CỘT TRÁI: THƯ VIỆN 63 LOÀI RỒNG ----
        left_card = ctk.CTkFrame(split, corner_radius=12, fg_color=C["card"], border_width=1, border_color=C["border"])
        left_card.grid(row=0, column=0, sticky="nsew", padx=(0, 10))

        self.var_search_dragon = tk.StringVar(value="")
        self.var_search_dragon.trace_add("write", lambda *_a: self._filter_catalog_list())
        ctk.CTkEntry(
            left_card, textvariable=self.var_search_dragon, height=30, corner_radius=8,
            fg_color=C["console"], placeholder_text="Tìm trong 63 loài rồng (vd: lua xanh bien, ky lan)...",
        ).pack(fill="x", padx=10, pady=(10, 6))

        self.var_filter_rarity = tk.StringVar(value="Tất cả")
        ctk.CTkSegmentedButton(
            left_card, values=["Tất cả", "Phổ biến", "Nguyên Liệu", "Hiếm", "Cực hiếm", "Event"],
            variable=self.var_filter_rarity, command=lambda _v: self._filter_catalog_list(),
            font=ctk.CTkFont("Segoe UI", 10, "bold"), height=26, corner_radius=7,
        ).pack(fill="x", padx=10, pady=(0, 6))

        self.lb_catalog = tk.Listbox(
            left_card, bg=C["console"], fg=C["text"], selectbackground=C["primary"],
            selectmode=tk.EXTENDED, borderwidth=0, highlightthickness=1, highlightbackground=C["border"],
            font=("Segoe UI", 10),
        )
        self.lb_catalog.pack(fill="both", expand=True, padx=10, pady=(0, 8))

        add_bar = ctk.CTkFrame(left_card, corner_radius=8, fg_color=C["card2"])
        add_bar.pack(fill="x", padx=10, pady=(0, 10))

        ra = ctk.CTkFrame(add_bar, fg_color="transparent")
        ra.pack(fill="x", padx=8, pady=(6, 4))
        self.var_add_target = tk.StringVar(value="Chúc phúc")
        ctk.CTkSegmentedButton(ra, values=["Chúc phúc", "Cất", "Bán"], variable=self.var_add_target, height=26, corner_radius=6).pack(side="left", fill="x", expand=True)

        rs = ctk.CTkFrame(add_bar, fg_color="transparent")
        rs.pack(fill="x", padx=8, pady=(0, 6))
        self.var_star_op = tk.StringVar(value="Mọi sao")
        ctk.CTkSegmentedButton(rs, values=["Mọi sao", ">= sao", "<= sao", "= sao"], variable=self.var_star_op, width=210, height=26, corner_radius=6).pack(side="left", padx=(0, 6))
        self.var_star_num = tk.StringVar(value="23")
        ctk.CTkEntry(rs, textvariable=self.var_star_num, width=44, height=26, corner_radius=6, fg_color=C["console"]).pack(side="left", padx=(0, 6))
        ctk.CTkButton(rs, text="+ Thêm luật", height=26, corner_radius=6, fg_color=C["green"], hover_color=C["green_hv"], text_color="#052E16", font=ctk.CTkFont("Segoe UI", 11, "bold"), command=self._add_selected_catalog_dragons).pack(side="left", fill="x", expand=True)

        # ---- CỘT PHẢI: 5-TAB LUẬT ĐANG ÁP DỤNG (RỘNG RÃI, KHÔNG CẮT CHỮ) ----
        right_card = ctk.CTkFrame(split, corner_radius=12, fg_color=C["card"], border_width=1, border_color=C["border"])
        right_card.grid(row=0, column=1, sticky="nsew")

        ctk.CTkLabel(right_card, text="DANH SÁCH LUẬT ĐANG ÁP DỤNG", font=ctk.CTkFont("Segoe UI", 11, "bold"), text_color=C["sub"]).pack(anchor="w", padx=12, pady=(10, 6))

        self.var_rule_tab = tk.StringVar(value="Chúc phúc")
        self.seg_rule_tabs = ctk.CTkSegmentedButton(
            right_card, values=["Bố/Mẹ", "Chúc phúc", "Cất", "Bán", "Cấm Bụi"],
            variable=self.var_rule_tab, command=lambda _v: self._refresh_active_rule_view(),
            height=28, corner_radius=7, font=ctk.CTkFont("Segoe UI", 11, "bold"),
        )
        self.seg_rule_tabs.pack(fill="x", padx=10, pady=(0, 6))

        self.lbl_rule_summary = ctk.CTkLabel(right_card, text="", font=ctk.CTkFont("Segoe UI", 11), text_color=C["accent"], anchor="w")
        self.lbl_rule_summary.pack(fill="x", padx=12, pady=(0, 4))

        self.lb_active_rules = tk.Listbox(
            right_card, bg=C["console"], fg=C["text"], selectbackground=C["primary"],
            borderwidth=0, highlightthickness=1, highlightbackground=C["border"], font=("Segoe UI", 10),
        )
        self.lb_active_rules.pack(fill="both", expand=True, padx=10, pady=(0, 8))

        r_actions = ctk.CTkFrame(right_card, fg_color="transparent")
        r_actions.pack(fill="x", padx=10, pady=(0, 10))
        ctk.CTkButton(r_actions, text="+ Chụp mẫu", width=105, height=30, corner_radius=7, fg_color=C["primary"], hover_color=C["primary_hv"], font=ctk.CTkFont("Segoe UI", 11, "bold"), command=self._capture_for_active_rule_tab).pack(side="left", padx=(0, 6))
        ctk.CTkButton(r_actions, text="+ Tên mới", width=85, height=30, corner_radius=7, fg_color=C["card2"], hover_color=C["border"], font=ctk.CTkFont("Segoe UI", 11), command=self._add_custom_name_from_picker).pack(side="left", padx=(0, 6))
        ctk.CTkButton(r_actions, text="Xóa chọn", width=80, height=30, corner_radius=7, fg_color="#3B0D16", hover_color=C["red"], text_color="#FDA4AF", font=ctk.CTkFont("Segoe UI", 11, "bold"), command=self._delete_active_rule_item).pack(side="right")
        ctk.CTkButton(r_actions, text="Dọn nhóm", width=80, height=30, corner_radius=7, fg_color=C["card2"], hover_color="#7F1D1D", text_color=C["sub"], font=ctk.CTkFont("Segoe UI", 11), command=self._clear_active_rule_group).pack(side="right", padx=(0, 6))

        self._filter_catalog_list()

    def _rule_tab_to_key(self) -> str:
        return {"Bố/Mẹ": "parents", "Chúc phúc": "bless", "Cất": "keep", "Bán": "sell", "Cấm Bụi": "protect_dust"}.get(self.var_rule_tab.get(), "bless")

    def _refresh_active_rule_view(self) -> None:
        if not hasattr(self, "lb_active_rules"):
            return
        key = self._rule_tab_to_key()
        self.lb_active_rules.delete(0, tk.END)
        cnt = 0
        if key in ("bless", "keep", "sell"):
            for rule in self.config_data.get("dragon_text_rules", {}).get(key, []):
                self.lb_active_rules.insert(tk.END, f"[TÊN] {rule}")
                cnt += 1
        if key == "protect_dust":
            self.lb_active_rules.insert(tk.END, "[BẢO VỆ] Chụp ảnh thẻ rồng cũ quý vào đây -> Tool CẤM hóa bụi 100%!")
        for p in sorted((TEMPLATES_DIR / key).iterdir()):
            if p.suffix.lower() in {".png", ".jpg", ".jpeg"}:
                self.lb_active_rules.insert(tk.END, f"[ẢNH] {p.name}" if key != "parents" else p.name)
                cnt += 1
        rules_all = self.config_data.get("dragon_text_rules", {})
        self.lbl_rule_summary.configure(
            text=f"Tổng: Chúc phúc ({len(rules_all.get('bless', []))})  •  Cất ({len(rules_all.get('keep', []))})  •  Bán ({len(rules_all.get('sell', []))})"
        )

    def _capture_for_active_rule_tab(self) -> None:
        key = self._rule_tab_to_key()
        prefix = "ten_" if key in ("bless", "keep", "sell") else ""
        self._capture_dragon_template(key, self.var_rule_tab.get(), prefix)

    def _delete_active_rule_item(self) -> None:
        sel = self.lb_active_rules.curselection()
        if not sel:
            return
        item = self.lb_active_rules.get(sel[0])
        if item.startswith("[MẶC ĐỊNH]"):
            return
        key = self._rule_tab_to_key()
        if item.startswith("[TÊN] "):
            rule_txt = item[6:]
            rules = self.config_data.get("dragon_text_rules", {}).get(key, [])
            if rule_txt in rules:
                rules.remove(rule_txt)
                save_config(self.config_data)
        else:
            fname = item[6:] if item.startswith("[ẢNH] ") else item
            (TEMPLATES_DIR / key / fname).unlink(missing_ok=True)
        self._refresh_all_lists()

    def _clear_active_rule_group(self) -> None:
        key = self._rule_tab_to_key()
        if key not in ("bless", "keep", "sell"):
            return
        if not messagebox.askyesno("Dọn nhóm luật", f"Xóa toàn bộ quy tắc tên trong nhóm '{self.var_rule_tab.get()}'?"):
            return
        self.config_data.setdefault("dragon_text_rules", {}).setdefault(key, []).clear()
        save_config(self.config_data)
        self._refresh_all_lists()
        self.append_log(f"🧹 Đã dọn sạch nhóm '{self.var_rule_tab.get()}'.")

    # ------------------------------------------------------------------
    # TRANG 3: CÀI ĐẶT & TIỆN ÍCH (4 TAB + THANH LƯU CỐ ĐỊNH)
    # ------------------------------------------------------------------
    def _build_page_settings(self) -> None:
        page = ctk.CTkFrame(self.content, fg_color="transparent")
        self._pages["settings"] = page

        save_footer = ctk.CTkFrame(page, fg_color="transparent")
        save_footer.pack(side="bottom", fill="x", pady=(8, 0))
        ctk.CTkButton(
            save_footer, text="Lưu toàn bộ cài đặt", width=180, height=36, corner_radius=8,
            fg_color=C["green"], hover_color=C["green_hv"], text_color="#052E16",
            font=ctk.CTkFont("Segoe UI", 12, "bold"), command=self._save_all_settings,
        ).pack(side="left")
        ctk.CTkLabel(
            save_footer, text="Chế độ chạy ở trang Điều Khiển được tự động lưu ngầm.",
            font=ctk.CTkFont("Segoe UI", 11), text_color=C["muted"],
        ).pack(side="right")

        tabs = ctk.CTkTabview(page, corner_radius=12, fg_color=C["card"], segmented_button_fg_color=C["console"])
        tabs.pack(fill="both", expand=True)
        tab_basic = tabs.add("Cơ Bản")
        tab_adv = tabs.add("Treo 24/7 & Thông Báo")
        tab_stats = tabs.add("Thống Kê Cặp Lai")
        tab_guide = tabs.add("Hướng Dẫn")

        # --- TAB 1: CƠ BẢN ---
        sc_b = ctk.CTkScrollableFrame(tab_basic, fg_color="transparent")
        sc_b.pack(fill="both", expand=True)

        self.var_win_title = tk.StringVar(value=self.config_data.get("window_title_keyword", "AUTO"))
        self.var_hops = tk.StringVar(value=str(self.config_data.get("island_hops", 2)))
        self.var_accuracy = tk.StringVar(value=self.config_data.get("accuracy_mode", "Chuẩn"))
        self.var_dust_max_star = tk.StringVar(value=str(self.config_data.get("dust_max_star", 0)))
        self.var_economy = tk.BooleanVar(value=bool(self.config_data.get("economy_mode", False)))
        self.var_watchdog_sec = tk.StringVar(value=str(self.config_data.get("watchdog_seconds", 180)))
        self.var_adb_path = tk.StringVar(value=self.config_data.get("adb_path", ""))

        self.var_color_check = tk.BooleanVar(value=bool(self.config_data.get("use_color_check", True)))
        self.var_auto_scale = tk.BooleanVar(value=bool(self.config_data.get("auto_scale_templates", True)))
        self.var_enable_ocr = tk.BooleanVar(value=bool(self.config_data.get("enable_text_ocr", True)))
        self.var_auto_update = tk.BooleanVar(value=bool(self.config_data.get("auto_check_update", True)))
        self.var_dust_only_session = tk.BooleanVar(value=bool(self.config_data.get("dust_only_session_bred", True)))
        self.var_human_like = tk.BooleanVar(value=bool(self.config_data.get("human_like_input", True)))
        self.var_human_break = tk.BooleanVar(value=bool(self.config_data.get("human_break_enabled", True)))
        self.var_save_rare = tk.BooleanVar(value=bool(self.config_data.get("save_rare_snapshots", True)))
        self.var_sound_alert = tk.BooleanVar(value=bool(self.config_data.get("sound_alert", True)))
        self.var_verbose_log = tk.BooleanVar(value=bool(self.config_data.get("verbose_log", False)))
        self.var_watchdog_relaunch = tk.BooleanVar(value=bool(self.config_data.get("watchdog_relaunch", True)))
        self.var_remote_notify = tk.BooleanVar(value=bool(self.config_data.get("enable_remote_notify", False)))
        self.var_dc_webhook = tk.StringVar(value=str(self.config_data.get("discord_webhook", "")))

        # Nhóm Hóa Bụi An Toàn
        c1 = ctk.CTkFrame(sc_b, corner_radius=10, fg_color=C["console"], border_width=1, border_color=C["border"])
        c1.pack(fill="x", pady=(0, 8))

        r_st = ctk.CTkFrame(c1, fg_color="transparent")
        r_st.pack(fill="x", padx=12, pady=(10, 6))
        ctk.CTkLabel(r_st, text="Lọc sao Hóa Bụi tối đa:", font=ctk.CTkFont("Segoe UI", 12, "bold"), text_color=C["text"]).pack(side="left", padx=(0, 8))
        ctk.CTkEntry(r_st, textvariable=self.var_dust_max_star, width=70, fg_color=C["card"]).pack(side="left", padx=(0, 8))
        ctk.CTkLabel(r_st, text="0 = tất cả (trừ khóa 🔒) | Vd: 23 = chỉ hóa bụi <= 23★", text_color=C["sub"], font=ctk.CTkFont("Segoe UI", 11)).pack(side="left")
        self._help_btn(r_st, "Khiên Bảo Vệ Rồng Sao Cao", "Khi đặt số > 0 (vd 23), tool chỉ hóa bụi thẻ <= 23 sao. Nếu game mờ không đọc chắc số sao, tool tự BỎ QUA để bảo vệ rồng 24–25 sao an toàn 100%!").pack(side="right")

        r_dr = ctk.CTkFrame(c1, fg_color="transparent")
        r_dr.pack(fill="x", padx=12, pady=(0, 10))
        ctk.CTkLabel(r_dr, text="Độ hiếm Hóa Bụi:", font=ctk.CTkFont("Segoe UI", 12, "bold"), text_color=C["text"]).pack(side="left", padx=(0, 10))
        saved_dr = set(self.config_data.get("dust_rarities", ["Nguyên Liệu"]))
        self.var_dust_rars: Dict[str, tk.BooleanVar] = {}
        for r_lbl in ("Phổ biến", "Nguyên Liệu", "Hiếm", "Cực hiếm", "Event"):
            v = tk.BooleanVar(value=(r_lbl in saved_dr))
            self.var_dust_rars[r_lbl] = v
            ctk.CTkCheckBox(r_dr, text=r_lbl, variable=v, width=90, font=ctk.CTkFont("Segoe UI", 11)).pack(side="left", padx=(0, 6))

        r_by = ctk.CTkFrame(c1, fg_color="transparent")
        r_by.pack(fill="x", padx=12, pady=(0, 8))
        ctk.CTkLabel(r_by, text="Sao riêng từng loại:", font=ctk.CTkFont("Segoe UI", 11, "bold"), text_color=C["sub"]).pack(side="left", padx=(0, 8))
        saved_by_r = self.config_data.get("dust_max_star_by_rarity", {})
        if not isinstance(saved_by_r, dict):
            saved_by_r = {}
        self.var_dust_star_by_rar: Dict[str, tk.StringVar] = {}
        for r_lbl in ("Phổ biến", "Nguyên Liệu", "Hiếm", "Cực hiếm"):
            val_r = saved_by_r.get(r_lbl, "")
            sv_r = tk.StringVar(value=str(val_r) if val_r else "")
            self.var_dust_star_by_rar[r_lbl] = sv_r
            ctk.CTkLabel(r_by, text=f"{r_lbl}:", font=ctk.CTkFont("Segoe UI", 11), text_color=C["text"]).pack(side="left", padx=(0, 3))
            ctk.CTkEntry(r_by, textvariable=sv_r, width=42, height=24, fg_color=C["card"], placeholder_text="-").pack(side="left", padx=(0, 8))
        r_led = ctk.CTkFrame(c1, fg_color="transparent")
        r_led.pack(fill="x", padx=12, pady=(0, 10))
        ctk.CTkSwitch(r_led, text="Sổ Tay Rồng Vừa Lai: CHỈ hóa bụi đúng những con vừa lai ra trong phiên (né 100% rồng cũ có sẵn!)", variable=self.var_dust_only_session, font=ctk.CTkFont("Segoe UI", 11, "bold")).pack(side="left")

        # Nhóm Công tắc An Toàn & Tiện Ích
        c2 = ctk.CTkFrame(sc_b, corner_radius=10, fg_color=C["console"], border_width=1, border_color=C["border"])
        c2.pack(fill="x", pady=(0, 8))
        sw_wrap = ctk.CTkFrame(c2, fg_color="transparent")
        sw_wrap.pack(fill="x", padx=12, pady=8)
        for text_sw, var_sw in [
            ("Thao tác chuột tự nhiên như người thật (đường cong + lệch điểm ngẫu nhiên)", self.var_human_like),
            ("Nghỉ giải lao tự nhiên (tự nghỉ 1–2 phút sau mỗi 45 phút treo máy)", self.var_human_break),
            ("Tự chụp lưu ảnh khi nổ Cực hiếm / Event / Chúc phúc (giới hạn 30 ảnh)", self.var_save_rare),
            ("Phát tiếng chuông & hiện thông báo nổi khi đầy túi / nổ rồng mục tiêu", self.var_sound_alert),
            ("Tự động kiểm tra bản cập nhật mới", self.var_auto_update),
        ]:
            ctk.CTkSwitch(sw_wrap, text=text_sw, variable=var_sw, font=ctk.CTkFont("Segoe UI", 11)).pack(anchor="w", pady=3)

        # Hẹn giờ & Tự dừng
        c3 = ctk.CTkFrame(sc_b, corner_radius=10, fg_color=C["console"], border_width=1, border_color=C["border"])
        c3.pack(fill="x", pady=(0, 8))
        as_cfg = self.config_data.get("auto_stop", {})
        self.var_as_enabled = tk.BooleanVar(value=bool(as_cfg.get("enabled", False)))
        self.var_as_mins = tk.StringVar(value=str(as_cfg.get("max_minutes", 0)))
        self.var_as_breeds = tk.StringVar(value=str(as_cfg.get("max_breeds", 0)))
        self.var_as_rare = tk.StringVar(value=str(as_cfg.get("stop_on_rare_count", 0)))
        self.var_as_epic = tk.BooleanVar(value=bool(as_cfg.get("stop_on_epic_or_event", False)))

        as_h = ctk.CTkFrame(c3, fg_color="transparent")
        as_h.pack(fill="x", padx=12, pady=(8, 4))
        ctk.CTkLabel(as_h, text="HẸN GIỜ & TỰ DỪNG MỤC TIÊU", font=ctk.CTkFont("Segoe UI", 11, "bold"), text_color=C["amber"]).pack(side="left")
        ctk.CTkSwitch(as_h, text="Bật", variable=self.var_as_enabled).pack(side="right")

        as_r = ctk.CTkFrame(c3, fg_color="transparent")
        as_r.pack(fill="x", padx=12, pady=(2, 8))
        ctk.CTkLabel(as_r, text="Phút:", text_color=C["sub"]).pack(side="left", padx=(0, 4))
        ctk.CTkEntry(as_r, textvariable=self.var_as_mins, width=60, fg_color=C["card"]).pack(side="left", padx=(0, 12))
        ctk.CTkLabel(as_r, text="Lượt lai:", text_color=C["sub"]).pack(side="left", padx=(0, 4))
        ctk.CTkEntry(as_r, textvariable=self.var_as_breeds, width=60, fg_color=C["card"]).pack(side="left", padx=(0, 12))
        ctk.CTkLabel(as_r, text="Rồng Hiếm+:", text_color=C["sub"]).pack(side="left", padx=(0, 4))
        ctk.CTkEntry(as_r, textvariable=self.var_as_rare, width=60, fg_color=C["card"]).pack(side="left", padx=(0, 12))
        ctk.CTkCheckBox(as_r, text="Dừng ngay khi nổ Cực hiếm / Event", variable=self.var_as_epic, font=ctk.CTkFont("Segoe UI", 11)).pack(side="left")


        # --- TAB 2: TREO 24/7 & THÔNG BÁO (Gọn sạch, chỉ giữ tính năng cho người dùng) ---
        sc_a = ctk.CTkScrollableFrame(tab_adv, fg_color="transparent")
        sc_a.pack(fill="both", expand=True)

        adv = ctk.CTkFrame(sc_a, corner_radius=10, fg_color=C["console"], border_width=1, border_color=C["border"])
        adv.pack(fill="x", pady=(0, 8))
        ctk.CTkLabel(adv, text="GIẢ LẬP & TREO MÁY 24/7", font=ctk.CTkFont("Segoe UI", 11, "bold"), text_color=C["accent"]).pack(anchor="w", padx=12, pady=(8, 2))
        ag = ctk.CTkFrame(adv, fg_color="transparent")
        ag.pack(fill="x", padx=12, pady=6)
        ctk.CTkLabel(ag, text="Giả lập:", font=ctk.CTkFont("Segoe UI", 11, "bold")).grid(row=0, column=0, sticky="w", pady=4, padx=(0, 8))
        ctk.CTkComboBox(ag, variable=self.var_win_title, values=["AUTO", "LDPlayer", "BlueStacks", "MuMu", "Nox", "MEmu"], width=140, fg_color=C["card"]).grid(row=0, column=1, sticky="w", pady=4, padx=(0, 14))
        ctk.CTkLabel(ag, text="Số đảo Hóa Bụi:", font=ctk.CTkFont("Segoe UI", 11, "bold")).grid(row=0, column=2, sticky="w", pady=4, padx=(0, 8))
        ctk.CTkEntry(ag, textvariable=self.var_hops, width=65, fg_color=C["card"]).grid(row=0, column=3, sticky="w", pady=4)

        ctk.CTkLabel(ag, text="File adb.exe:", font=ctk.CTkFont("Segoe UI", 11, "bold")).grid(row=1, column=0, sticky="w", pady=4, padx=(0, 8))
        ar = ctk.CTkFrame(ag, fg_color="transparent")
        ar.grid(row=1, column=1, columnspan=3, sticky="w", pady=4)
        ctk.CTkEntry(ar, textvariable=self.var_adb_path, width=250, fg_color=C["card"], placeholder_text="Để trống = tự tìm").pack(side="left", padx=(0, 6))
        ctk.CTkButton(ar, text="Chọn file", width=78, height=28, fg_color=C["card2"], command=self._browse_adb_exe).pack(side="left")

        asw = ctk.CTkFrame(adv, fg_color="transparent")
        asw.pack(fill="x", padx=12, pady=(2, 6))
        ctk.CTkSwitch(asw, text="Watchdog 24/7: Tự mở lại game qua ADB nếu bị văng ra màn hình chính", variable=self.var_watchdog_relaunch, font=ctk.CTkFont("Segoe UI", 11)).pack(anchor="w", pady=2)

        ctk.CTkSwitch(asw, text="Tiết kiệm CPU • Giới hạn vùng tìm nút trên ADB 16:9 và giãn nhịp quét",
                      variable=self.var_economy, font=ctk.CTkFont("Segoe UI", 11)).pack(anchor="w", pady=2)
        watchdog_row = ctk.CTkFrame(asw, fg_color="transparent")
        watchdog_row.pack(fill="x", pady=3)
        ctk.CTkLabel(watchdog_row, text="Cảnh báo khi hình đứng yên", text_color=C["sub"]).pack(side="left")
        ctk.CTkEntry(watchdog_row, width=62, textvariable=self.var_watchdog_sec).pack(side="left", padx=8)
        ctk.CTkLabel(watchdog_row, text="giây  •  0 để tắt", text_color=C["sub"]).pack(side="left")

        amr = ctk.CTkFrame(adv, fg_color="transparent")
        amr.pack(fill="x", padx=12, pady=(4, 10))
        ai_lbl = "● AI Thị Giác Thông Minh: Đang hoạt động" if self.shared_yolo.ready else "● AI Thị Giác: Chế độ chuẩn"
        self.lbl_ai_cache_info = ctk.CTkLabel(amr, text=f"{ai_lbl}  •  Đã nhớ {self.shared_name_cache.count} rồng", font=ctk.CTkFont("Segoe UI", 11, "bold"), text_color=C["green"] if self.shared_yolo.ready else C["accent"])
        self.lbl_ai_cache_info.pack(side="left")
        ctk.CTkButton(amr, text="Dọn bộ nhớ tên", width=108, height=26, fg_color="#3B0D16", hover_color=C["red"], text_color="#FDA4AF", command=self._clear_ai_cache).pack(side="right", padx=(6, 0))
        ctk.CTkButton(amr, text="Ảnh Rồng Quý", width=104, height=26, fg_color="#064E3B", command=self._open_rare_shots_folder).pack(side="right")

        # Thẻ Thông Báo Qua Discord (tự lưu ngay khi dán link hoặc bật/tắt)
        ntf = ctk.CTkFrame(sc_a, corner_radius=10, fg_color=C["console"], border_width=1, border_color=C["border"])
        ntf.pack(fill="x", pady=(0, 8))
        nh = ctk.CTkFrame(ntf, fg_color="transparent")
        nh.pack(fill="x", padx=12, pady=(8, 4))
        ctk.CTkLabel(nh, text="THÔNG BÁO QUA DISCORD", font=ctk.CTkFont("Segoe UI", 11, "bold"), text_color=C["accent"]).pack(side="left")
        ctk.CTkButton(nh, text="Gửi thử", width=74, height=24, corner_radius=6, fg_color=C["primary"], font=ctk.CTkFont("Segoe UI", 11, "bold"), command=self._test_remote_notify).pack(side="right")
        ctk.CTkSwitch(
            ntf,
            text="Gửi ảnh chụp về Discord khi nổ rồng Chúc phúc / Cực hiếm / Event hoặc khi lỗi dừng",
            variable=self.var_remote_notify,
            command=lambda: self._save_all_settings(silent=True),
            font=ctk.CTkFont("Segoe UI", 11),
        ).pack(anchor="w", padx=12, pady=(0, 6))
        ng = ctk.CTkFrame(ntf, fg_color="transparent")
        ng.pack(fill="x", padx=12, pady=(0, 10))
        ctk.CTkLabel(ng, text="Discord Webhook:", font=ctk.CTkFont("Segoe UI", 11, "bold")).grid(row=0, column=0, sticky="w", pady=3, padx=(0, 8))
        dc_entry = ctk.CTkEntry(ng, textvariable=self.var_dc_webhook, width=460, fg_color=C["card"], placeholder_text="https://discord.com/api/webhooks/...")
        dc_entry.grid(row=0, column=1, sticky="w", pady=3)
        dc_entry.bind("<FocusOut>", lambda _e: self._save_all_settings(silent=True))

        # --- TAB 3: THỐNG KÊ CẶP LAI ---
        sh = ctk.CTkFrame(tab_stats, fg_color="transparent")
        sh.pack(fill="x", padx=6, pady=(4, 6))
        ctk.CTkLabel(sh, text="Hiệu suất nổ rồng theo từng cặp bố mẹ (file cố định ~10KB)", font=ctk.CTkFont("Segoe UI", 11, "bold"), text_color=C["accent"]).pack(side="left")
        ctk.CTkButton(sh, text="Xóa", width=65, height=26, fg_color="#3B0D16", hover_color=C["red"], text_color="#FDA4AF", command=self._clear_pair_stats).pack(side="right", padx=(6, 0))
        ctk.CTkButton(sh, text="Làm mới", width=80, height=26, fg_color=C["primary"], command=self._refresh_pair_stats_ui).pack(side="right")
        self.txt_pair_stats = tk.Text(tab_stats, state=tk.DISABLED, bg=C["console"], fg=C["text"], font=("Consolas", 10), relief=tk.FLAT, padx=12, pady=10, highlightthickness=0)
        self.txt_pair_stats.pack(fill="both", expand=True, padx=6, pady=(0, 6))
        self._refresh_pair_stats_ui()

        # --- TAB 4: HƯỚNG DẪN ---
        sc_g = ctk.CTkScrollableFrame(tab_guide, fg_color="transparent")
        sc_g.pack(fill="both", expand=True)
        for title, body in [
            ("1. Bắt đầu nhanh trong 30 giây",
             "• Mở game Đảo Rồng trên LDPlayer → vào bảng Lai Rồng.\n"
             "• Ở trang Điều Khiển, bấm '+ Chụp' để chụp gọn 2 rồng bố mẹ ở thanh dưới (tool tự chấm điểm độ khớp ngay).\n"
             "• Bấm nhanh nút 'Cày Bụi' hoặc 'Săn Hiếm' (hoặc vào Luật Rồng gõ 1 câu tiếng Việt cho AI tự cài) → nhấn CTRL + ENTER để chạy!"),
            ("2. Chạy Ngầm & Treo Nhiều Acc không chiếm chuột",
             "• Trong LDPlayer: Cài đặt → Khác → Gỡ lỗi ADB → chọn 'Mở kết nối cục bộ' (chỉ bật 1 lần).\n"
             "• Chọn 'Chạy Ngầm ADB' trên trang Điều Khiển → bấm 'Quét ADB' → tick chọn các acc cần chạy rồi bấm chạy. Bạn có thể thu nhỏ hoặc che cửa sổ game và làm việc khác bình thường."),
            ("3. Tạm dừng, Chạy lại & Bảo vệ an toàn",
             "• CTRL+ENTER: Tạm dừng tại chỗ hoặc Tiếp tục đúng bước đang dở.\n"
             "• Nút 'Chạy lại': Tự đóng bảng, thoát Map (bằng nút Về Đảo) và quay về Đảo Trứng.\n"
             "• Phím ESC: Dừng khẩn cấp toàn bộ acc ngay lập tức."),
        ]:
            box = ctk.CTkFrame(sc_g, corner_radius=10, fg_color=C["console"], border_width=1, border_color=C["border"])
            box.pack(fill="x", padx=4, pady=4)
            ctk.CTkLabel(box, text=title, font=ctk.CTkFont("Segoe UI", 12, "bold"), text_color=C["accent"]).pack(anchor="w", padx=12, pady=(8, 3))
            ctk.CTkLabel(box, text=body, font=ctk.CTkFont("Segoe UI", 11), text_color=C["text"], justify="left", wraplength=760).pack(anchor="w", padx=12, pady=(0, 8))

    # ------------------------------------------------------------------
    # LOGIC XỬ LÝ CHẾ ĐỘ, ADB ĐA TÀI KHOẢN, LUẬT RỒNG & AI
    # ------------------------------------------------------------------
    def _on_keep_all(self):
        if self._active_bots():
            self.keep_all.set(bool(self.config_data.get("keep_all_results", False)))
            self.append_log("Hãy dừng phiên trước khi đổi chế độ Cất tất cả.")
            return
        self.config_data["keep_all_results"] = self.keep_all.get()
        self.guard_switch.configure(state="normal" if self.keep_all.get() else "disabled")
        self.unknown_buttons.configure(state="disabled" if self.keep_all.get() else "normal")
        self._on_mode_changed()

    def _on_mode_changed(self) -> None:
        if self.keep_all.get():
            self.var_bot_mode_vn.set("Chỉ Auto Lai")
        m = self._mode_from_vn.get(self.var_bot_mode_vn.get(), "breed_and_dust")
        self.config_data["bot_mode"] = m
        self._refresh_scope()
        save_config(self.config_data)

    def _on_ctrl_mode_changed(self) -> None:
        c = self._ctrl_from_vn.get(self.var_ctrl_mode_vn.get(), "windows")
        self.config_data["control_mode"] = c
        save_config(self.config_data)
        if c == "adb":
            self.adb_panel.pack(fill="x", padx=12, pady=(0, 6))
            self._scan_adb_devices()
        else:
            self.adb_panel.pack_forget()

    def _scan_adb_devices(self) -> None:
        if "--smoke-test" in sys.argv:
            return
        if getattr(self, "_scanning_adb", False):
            return
        self._scanning_adb = True
        self.adb_ctrl.custom_adb_path = self.config_data.get("adb_path", "")
        self.append_log("Đang quét thiết bị ADB…")

        def scan():
            try:
                devices = self.adb_ctrl.list_devices(auto_connect_ports=True)
            except Exception as exc:
                self.after(0, self._show_adb_devices, None, str(exc))
            else:
                self.after(0, self._show_adb_devices, devices)

        threading.Thread(target=scan, daemon=True).start()

    def _show_adb_devices(self, devices, error="") -> None:
        self._scanning_adb = False
        if error:
            self.append_log(f"[LỖI] Không quét được ADB: {error}")
            return
        previous = {s: v.get() for s, v in self.adb_device_vars.items()}
        for w in self.adb_list_frame.winfo_children():
            w.destroy()
        self.adb_device_vars.clear()
        self.adb_device_status_lbls.clear()
        self.adb_device_btns.clear()
        if not devices:
            ctk.CTkLabel(
                self.adb_list_frame,
                text="Chưa thấy giả lập ADB. Bật Gỡ lỗi ADB trong LDPlayer rồi bấm 'Quét ADB'.",
                font=ctk.CTkFont("Segoe UI", 11), text_color=C["amber"],
            ).pack(anchor="w", pady=2)
            return
        for dev in devices:
            row = ctk.CTkFrame(self.adb_list_frame, fg_color=C["card"], corner_radius=6)
            row.pack(fill="x", pady=2)
            var = tk.BooleanVar(value=previous.get(dev.serial, not previous and dev == devices[0]))
            self.adb_device_vars[dev.serial] = var
            ctk.CTkCheckBox(row, text=dev.label, variable=var, font=ctk.CTkFont("Segoe UI", 11, "bold")).pack(side="left", padx=8, pady=3)
            btn_ind = ctk.CTkButton(row, text="▶", width=30, height=22, corner_radius=5, fg_color=C["green"], text_color="#052E16", font=ctk.CTkFont("Segoe UI", 10, "bold"), command=lambda s=dev.serial: self._toggle_single_adb_bot(s))
            btn_ind.pack(side="right", padx=(4, 6), pady=3)
            self.adb_device_btns[dev.serial] = btn_ind
            ov = self.config_data.get("adb_device_overrides", {}).get(dev.serial, {})
            has_ov = bool(isinstance(ov, dict) and any(ov.get(k) for k in ("selected_parent_1", "selected_parent_2", "bot_mode")))
            ctk.CTkButton(
                row, text="⚙ Riêng" if has_ov else "⚙", width=62 if has_ov else 28, height=22, corner_radius=5,
                fg_color=C["purple"] if has_ov else C["card2"], hover_color=C["primary"],
                text_color="#FFFFFF" if has_ov else C["sub"], font=ctk.CTkFont("Segoe UI", 10, "bold"),
                command=lambda s=dev.serial, lb=dev.label: self._open_adb_device_config(s, lb),
            ).pack(side="right", padx=(2, 2), pady=3)
            st = ctk.CTkLabel(row, text="Sẵn sàng", font=ctk.CTkFont("Segoe UI", 10), text_color=C["green"])
            st.pack(side="right", padx=4)
            self.adb_device_status_lbls[dev.serial] = st

    def _filter_catalog_list(self) -> None:
        if not hasattr(self, "lb_catalog"):
            return
        q = normalize_vn(self.var_search_dragon.get())
        rar = self.var_filter_rarity.get()
        self.lb_catalog.delete(0, tk.END)
        self._filtered_catalog = []
        for item in self.catalog:
            if rar != "Tất cả" and item.get("rarity") != rar:
                continue
            if q and q not in normalize_vn(item.get("name", "")) and q not in normalize_vn(item.get("rarity", "")):
                continue
            self._filtered_catalog.append(item)
            self.lb_catalog.insert(tk.END, f"[{item.get('rarity')}]  {item.get('name')}")

    def _add_selected_catalog_dragons(self) -> None:
        sels = self.lb_catalog.curselection()
        if not sels:
            messagebox.showinfo("Chưa chọn rồng", "Hãy bấm chọn ít nhất 1 con rồng trong danh sách bên trái trước nhé!")
            return
        target = {"Chúc phúc": "bless", "Cất": "keep", "Bán": "sell"}.get(self.var_add_target.get(), "keep")
        op_raw = self.var_star_op.get()
        op = ">=" if ">=" in op_raw else ("=" if "=" in op_raw else "any")
        star_val = None
        if op != "any":
            try:
                star_val = int(self.var_star_num.get().strip())
            except ValueError:
                messagebox.showerror("Sai số sao", "Số sao phải là số nguyên (ví dụ: 23).")
                return
        rules = self.config_data.setdefault("dragon_text_rules", {"bless": [], "keep": [], "sell": []}).setdefault(target, [])
        added = 0
        for i in sels:
            name = self._filtered_catalog[i]["name"]
            r_str = format_rule_string(name, op, star_val)
            if r_str not in rules:
                rules.append(r_str)
                added += 1
        save_config(self.config_data)
        self._refresh_all_lists()
        self.append_log(f"Đã thêm {added} rồng vào nhóm [{self.var_add_target.get()}].")

    def _add_custom_name_from_picker(self) -> None:
        key = self._rule_tab_to_key()
        if key not in ("bless", "keep", "sell"):
            key = "keep"
        txt = simpledialog.askstring("Thêm tên rồng mới", "Nhập tên rồng (vd: Rồng Lửa Đỏ hoặc Rồng Lửa Xanh Biển (24 sao)):", parent=self)
        if not txt or not txt.strip():
            return
        rules = self.config_data.setdefault("dragon_text_rules", {}).setdefault(key, [])
        if txt.strip() not in rules:
            rules.append(txt.strip())
            save_config(self.config_data)
            self._refresh_all_lists()

    def _bulk_add_rarity(self, rarity_name: str, target_key: str) -> None:
        rules = self.config_data.setdefault("dragon_text_rules", {}).setdefault(target_key, [])
        for item in self.catalog:
            if item.get("rarity") == rarity_name:
                nm = item["name"]
                if nm not in rules:
                    rules.append(nm)
        save_config(self.config_data)
        self._refresh_all_lists()

    def _quick_goal_setup(self, goal: str) -> None:
        if self.keep_all.get():
            self.append_log("Hãy tắt Cất tất cả trước khi đổi mục tiêu.")
            return
        if goal == "dust":
            self.var_bot_mode_vn.set("Lai + Hóa Bụi")
            self._bulk_add_rarity("Phổ biến", "sell")
            for r in ("Nguyên Liệu", "Hiếm", "Cực hiếm", "Event"):
                self._bulk_add_rarity(r, "keep")
            self._on_mode_changed()
            self.append_log("Đã cài nhanh mục tiêu 'Cày Bụi 24/7' (Bán Phổ biến, Cất Nguyên liệu & Rồng quý).")
        else:
            self.var_bot_mode_vn.set("Chỉ Auto Lai")
            self._bulk_add_rarity("Phổ biến", "sell")
            self._bulk_add_rarity("Nguyên Liệu", "sell")
            for r in ("Hiếm", "Cực hiếm", "Event"):
                self._bulk_add_rarity(r, "keep")
            self._on_mode_changed()
            self.append_log("Đã cài nhanh mục tiêu 'Săn Rồng Hiếm' (Bán PB & NL, chỉ giữ rồng quý, không hóa bụi).")

    def _apply_ai_natural_rule(self) -> None:
        prompt = self.var_ai_rule.get().strip()
        if not prompt:
            messagebox.showinfo("AI Cài Luật", "Hãy gõ 1 câu tiếng Việt (hoặc bấm nút Mẫu) trước nhé!")
            return
        parsed = self.rule_parser.parse(prompt)
        if parsed["matched_count"] == 0:
            messagebox.showwarning("Chưa hiểu câu lệnh", "Hãy ghi rõ hành động (Bán / Cất / Chúc phúc) + tên hoặc độ hiếm rồng.")
            return
        preview = "\n".join(parsed["summary"])
        if not messagebox.askyesno("Xác nhận bộ luật AI", f"AI phân tích được {parsed['matched_count']} quy tắc:\n\n{preview}\n\nÁp dụng ngay?"):
            return
        rules = self.config_data.setdefault("dragon_text_rules", {"bless": [], "keep": [], "sell": []})
        for cat in ("bless", "keep", "sell"):
            for r in parsed["rules"][cat]:
                if r not in rules[cat]:
                    rules[cat].append(r)
        if parsed.get("want_dust_all"):
            self.config_data["dust_rarities"] = ["Phổ biến", "Nguyên Liệu", "Hiếm", "Cực hiếm"]
            if hasattr(self, "var_dust_rars"):
                for rk, v in self.var_dust_rars.items():
                    v.set(rk != "Event")
            if parsed["rules"]["bless"] and int(self.config_data.get("dust_max_star", 0) or 0) == 0:
                stars_found = [int(m) for r_s in parsed["rules"]["bless"] for m in re.findall(r"(\d{1,2})\s*sao", r_s)]
                if stars_found:
                    safe_max = max(1, min(stars_found) - 1)
                    self.config_data["dust_max_star"] = safe_max
                    if hasattr(self, "var_dust_max_star"):
                        self.var_dust_max_star.set(str(safe_max))
                    self.append_log(f"🛡️ [AI An Toàn] Đã bật Hóa Bụi 4 độ hiếm (tự chừa Event) + Khiên bảo vệ chỉ hóa bụi <= {safe_max}★!")
        save_config(self.config_data)
        self._refresh_all_lists()
        self.append_log(f"✨ [AI Luật Rồng] Đã áp dụng {parsed['matched_count']} quy tắc!")

    def _test_read_live_dragon(self) -> None:
        self._save_all_settings(silent=True)
        try:
            ve = VisionEngine(
                self.config_data.get("window_title_keyword", "AUTO"),
                reference_size=tuple(self.config_data.get("ui_reference_window_size", [1330, 761])),
            )
            screen, rect = ve.capture_window()
            roi = self.config_data.get("drag_settings", {}).get("result_name_roi", [0.57, 0.292, 0.77, 0.342])
            crop, _, _ = ve.crop_roi(screen, rect, roi)
            raw = self.shared_text_matcher.read_name_crop(crop)
            if not raw:
                messagebox.showwarning("Thử đọc rồng", "Chưa thấy chữ ở vùng tên phải. Hãy mở bảng kết quả lai trên giả lập rồi thử lại!")
                return
            tm = self.shared_text_matcher.match_text_against_rules(raw, self.config_data.get("dragon_text_rules", {}))
            act_map = {"bless": "CHÚC PHÚC & CẤT", "keep": "CẤT VÀO TÚI", "sell": "BÁN NGAY"}
            act_str = act_map.get(tm.category, self.var_unknown_vn.get()) if tm.found else f"Chưa có luật -> {self.var_unknown_vn.get()}"
            st_str = f"{tm.stars} sao" if tm.stars else "Chưa rõ sao"
            messagebox.showinfo("Kết Quả Thử Đọc", f"• Đọc thô: {raw}\n• Nhận diện: {tm.identified_name or 'Chưa rõ'} [{tm.identified_rarity or '?'}] — {st_str}\n• Hành động: {act_str}")
        except Exception as exc:
            messagebox.showerror("Lỗi thử đọc", str(exc))

    # ------------------------------------------------------------------
    # CHỤP MẪU, CĂN CHỈNH VÙNG & KIỂM TRA NHANH
    # ------------------------------------------------------------------
    def _ensure_ref_size(self, is_ui: bool = False) -> None:
        key = "ui_reference_window_size" if is_ui else "dragon_reference_window_size"
        cur = self.config_data.get(key, [0, 0])
        if not cur or cur[0] < 200:
            rect = VisionEngine(self.config_data.get("window_title_keyword", "AUTO")).get_target_window()
            if rect.found_window:
                self.config_data[key] = [rect.width, rect.height]
                save_config(self.config_data)

    def _record_reference_size(self) -> None:
        rect = VisionEngine(self.config_data.get("window_title_keyword", "AUTO")).get_target_window()
        if rect.found_window:
            # Chỉ lưu cỡ chuẩn cho ảnh RỒNG người dùng tự chụp; GIỮ NGUYÊN [1330, 761] cho bộ nút UI tích hợp sẵn!
            self.config_data["dragon_reference_window_size"] = [rect.width, rect.height]
            save_config(self.config_data)
            self.append_log(f"Đã lưu kích thước giả lập chuẩn: {rect.width}×{rect.height}.")
        else:
            messagebox.showwarning("Chưa thấy giả lập", "Hãy mở cửa sổ LDPlayer/BlueStacks trước khi bấm lưu kích thước.")

    def _pick_active_adb_serial(self) -> str:
        for s, v in self.adb_device_vars.items():
            if v.get():
                return s
        devs = self.adb_ctrl.list_devices(auto_connect_ports=False)
        return devs[0].serial if devs else ""

    def _capture_dragon_template(self, folder_key: str, title: str, prefix: str = "") -> None:
        self._save_all_settings(silent=True)
        name = simpledialog.askstring("Đặt tên mẫu", f"Nhập tên cho mẫu [{title}]:", parent=self)
        if not name or not name.strip():
            return
        safe = "".join(ch for ch in name.strip() if ch.isalnum() or ch in (" ", "_", "-", "đ", "Đ")).strip()
        if not safe:
            return
        out_path = TEMPLATES_DIR / folder_key / f"{prefix}{safe}.png"

        # Nếu đang ở chế độ ADB chạy ngầm -> chụp thẳng từ khung hình ADB chuẩn 1:1 (khớp 99-100%, không lệch tỷ lệ Windows!)
        use_adb_cap = self.config_data.get("control_mode", "windows") == "adb"
        adb_serial = self._pick_active_adb_serial() if use_adb_cap else ""
        adb_bgr = self.adb_ctrl.capture_screen(adb_serial) if adb_serial else None

        if adb_bgr is not None and adb_bgr.size > 0:
            ah, aw = adb_bgr.shape[:2]

            def on_done_adb(saved_p: Path) -> None:
                if not saved_p or not Path(saved_p).is_file():
                    return
                self._warn_template_quality(Path(saved_p), safe)
                self.config_data["dragon_reference_window_size"] = [aw, ah]
                self.config_data["dragon_capture_source"] = "adb"
                self.config_data.setdefault("parent_template_meta", {})[out_path.name] = {
                    "source": "adb", "w": aw, "h": ah
                }
                save_config(self.config_data)
                self._refresh_all_lists()
                if folder_key == "parents":
                    ve = VisionEngine(
                        self.config_data.get("window_title_keyword", "AUTO"),
                        dragon_reference_size=(aw, ah),
                        adb=self.adb_ctrl,
                        adb_serial=adb_serial,
                        dragon_capture_source="adb",
                        parent_template_meta=self.config_data.get("parent_template_meta", {}),
                    )
                    _sc, verdict = ve.test_template_quality(out_path)
                    self.append_log(f"Đã lưu bố/mẹ ADB 1:1 '{safe}' ({aw}×{ah}) — {verdict}")
                else:
                    self.append_log(f"Đã lưu mẫu ADB 1:1 '{safe}' vào [{folder_key}].")

            capture_region_from_bgr(
                self, adb_bgr, out_path,
                f"Kéo khung chụp {title}: {safe}",
                on_done_adb,
            )
            return

        # Chế độ Chuột chính (Windows)
        self._ensure_ref_size(is_ui=False)

        def on_done_win(saved_p: Path) -> None:
            if not saved_p or not Path(saved_p).is_file():
                return
            rect = VisionEngine(self.config_data.get("window_title_keyword", "AUTO")).get_target_window()
            if rect.found_window:
                self.config_data["dragon_reference_window_size"] = [rect.width, rect.height]
                self.config_data["dragon_capture_source"] = "windows"
                self.config_data.setdefault("parent_template_meta", {})[out_path.name] = {
                    "source": "windows", "w": rect.width, "h": rect.height
                }
                save_config(self.config_data)
            self._refresh_all_lists()
            if folder_key == "parents":
                ve = VisionEngine(
                    self.config_data.get("window_title_keyword", "AUTO"),
                    dragon_reference_size=tuple(self.config_data.get("dragon_reference_window_size", [0, 0])),
                    dragon_capture_source="windows",
                    parent_template_meta=self.config_data.get("parent_template_meta", {}),
                )
                _sc, verdict = ve.test_template_quality(out_path)
                self.append_log(f"Đã lưu bố/mẹ '{safe}' — {verdict}")
            else:
                self.append_log(f"Đã lưu mẫu '{safe}' vào [{folder_key}].")

        capture_region_overlay(self, out_path, f"Kéo khung chụp {title}: {safe}", on_done_win)

    def _capture_ui_template(self, filename: str, desc: str) -> None:
        self._ensure_ref_size(is_ui=True)
        out_path = TEMPLATES_DIR / "ui" / filename
        capture_region_overlay(self, out_path, f"Kéo khung chụp: {desc}", lambda ok: self._refresh_all_lists() if ok else None)

    def _pin_egg_point(self) -> None:
        def on_pick(ax: int, ay: int) -> None:
            rect = VisionEngine(self.config_data.get("window_title_keyword", "AUTO")).get_target_window()
            self.config_data.setdefault("pins", {})["egg_rel"] = list(rect.abs_to_rel(ax, ay))
            save_config(self.config_data)
            self.append_log("Đã ghim tâm Quả Trứng thành công.")
        pick_point_overlay(self, "Click đúng giữa Quả Trứng trên đảo lai", on_pick)

    def _pin_altar_point(self) -> None:
        def on_pick(ax: int, ay: int) -> None:
            rect = VisionEngine(self.config_data.get("window_title_keyword", "AUTO")).get_target_window()
            self.config_data.setdefault("pins", {})["altar_rel"] = list(rect.abs_to_rel(ax, ay))
            save_config(self.config_data)
            self.append_log("Đã ghim tâm Tháp Tẩy Tủy thành công.")
        pick_point_overlay(self, "Click đúng chân/giữa Tháp Tẩy Tủy", on_pick)

    def _save_rel_box(self, key: str, x1: int, y1: int, x2: int, y2: int) -> None:
        rect = VisionEngine(self.config_data.get("window_title_keyword", "AUTO")).get_target_window()
        rx1, ry1 = rect.abs_to_rel(x1, y1)
        rx2, ry2 = rect.abs_to_rel(x2, y2)
        self.config_data.setdefault("drag_settings", {})[key] = [rx1, ry1, rx2, ry2]
        save_config(self.config_data)
        self.append_log(f"Đã lưu vùng [{key}] thành công.")

    def _calibrate_bottom_bar(self) -> None:
        select_box_overlay(self, "Khoanh vùng thanh 4 rồng phía dưới", lambda a, b, c, d: self._save_rel_box("bottom_bar_roi", a, b, c, d))

    def _calibrate_result_zone(self) -> None:
        select_box_overlay(self, "Khoanh vùng hiển thị rồng con sau khi lai", lambda a, b, c, d: self._save_rel_box("result_roi", a, b, c, d))

    def _calibrate_name_bar(self) -> None:
        select_box_overlay(self, "Khoanh gọn dòng Tên + Sao rồng ở góc phải", lambda a, b, c, d: self._save_rel_box("result_name_roi", a, b, c, d))

    def _calibrate_dust_list(self) -> None:
        select_box_overlay(self, "Khoanh vùng 2 cột Túi Chứa Rồng Hóa Bụi", lambda a, b, c, d: self._save_rel_box("dust_list_roi", a, b, c, d))

    def _refresh_scope(self):
        cfg = self.config_data
        mode = cfg.get("bot_mode", "breed_and_dust")
        stock = mode == "dust_only" or not cfg.get("dust_only_session_bred", True)
        if cfg.get("keep_all_results"):
            text, color = "●  Chỉ cất · Tắt bán, chúc phúc và hóa bụi", "green"
        elif mode == "breed_only":
            text, color = "●  Tắt hóa bụi", "green"
        elif stock:
            text, color = "●  Có thể hóa bụi rồng cũ", "amber"
        else:
            text, color = "●  Lọc theo phiên lai", "accent"
        self.scope_label.configure(text=text, text_color=C[color])

    def _reset_parent_selection(self) -> None:
        self.config_data["selected_parent_1"] = ""
        self.config_data["selected_parent_2"] = ""
        save_config(self.config_data)
        self.var_p1.set("(Chưa có mẫu)")
        self.var_p2.set("(Chưa có mẫu)")
        self.append_log("Đã đặt lại cặp rồng bố mẹ.")

    def _apply_preset_rule(self, rule_text: str) -> None:
        self.var_ai_rule.set(rule_text)
        self._apply_ai_natural_rule()

    def _refresh_parent_thumbs(self) -> None:
        """Cập nhật ảnh thu nhỏ 34x34 px cho 2 rồng bố mẹ đang chọn (< 0.1 MB RAM)."""
        if not hasattr(self, "lbl_thumb_p1") or not hasattr(self, "lbl_thumb_p2"):
            return
        for key, var, lbl in (("p1", self.var_p1, self.lbl_thumb_p1), ("p2", self.var_p2, self.lbl_thumb_p2)):
            fname = var.get().strip()
            p = TEMPLATES_DIR / "parents" / fname if fname and not fname.startswith("(") else None
            if p is not None and p.is_file():
                try:
                    with Image.open(p) as im:
                        im_rgb = im.convert("RGB")
                        im_rgb.thumbnail((26, 26))
                        cimg = ctk.CTkImage(light_image=im_rgb, dark_image=im_rgb, size=(26, 26))
                    self._thumb_refs[key] = cimg
                    lbl.configure(image=cimg, text="")
                    continue
                except Exception:
                    pass
            self._thumb_refs.pop(key, None)
            lbl.configure(image=None, text="🐉", text_color=C["sub"])

    def _warn_template_quality(self, img_path: Path, label_name: str) -> None:
        """Kiểm tra nhanh kích thước & độ tương phản của ảnh mẫu vừa chụp để nhắc người mới kịp thời."""
        try:
            data = np.fromfile(str(img_path), dtype=np.uint8)
            img = cv2.imdecode(data, cv2.IMREAD_COLOR)
            if img is None or img.size == 0:
                return
            h, w = img.shape[:2]
            std_v = float(img.std())
            warns = []
            if w < 26 or h < 26:
                warns.append(f"Khung chụp hơi nhỏ ({w}×{h} px), dễ nhận diện trượt.")
            elif w > 340 or h > 280:
                warns.append(f"Khung chụp hơi rộng ({w}×{h} px), nên khoanh gọn đúng thẻ rồng.")
            if std_v < 10.0:
                warns.append("Ảnh gần như một màu/trống — có thể đã khoanh lệch ra vùng nền.")
            if warns:
                msg = "\n".join(f"• {x}" for x in warns)
                self.append_log(f"⚠️ [KIỂM TRA ẢNH MẪU '{label_name}'] {' '.join(warns)}")
                messagebox.showwarning("Gợi ý chụp ảnh chuẩn hơn", f"Ảnh mẫu '{label_name}' có lưu ý nhỏ:\n\n{msg}\n\nBạn vẫn có thể dùng thử hoặc bấm '+ Chụp mẫu' chụp lại gọn hơn.", parent=self)
        except Exception:
            pass

    def _open_adb_device_config(self, serial: str, label: str) -> None:
        """Mở hộp thoại cấu hình cặp bố mẹ & chế độ riêng cho từng giả lập ADB."""
        self._save_all_settings(silent=True)
        win = ctk.CTkToplevel(self)
        win.title(f"Cấu hình riêng • {serial}")
        win.geometry("430x270")
        win.resizable(False, False)
        win.attributes("-topmost", True)
        win.configure(fg_color=C["bg"])

        ctk.CTkLabel(win, text=f"⚙ Cấu hình riêng cho {label}", font=ctk.CTkFont("Segoe UI", 13, "bold"), text_color=C["accent"]).pack(anchor="w", padx=16, pady=(14, 10))

        ov = dict(self.config_data.get("adb_device_overrides", {}).get(serial, {}) or {})
        p_files = sorted(p.name for p in (TEMPLATES_DIR / "parents").glob("*.png")) if (TEMPLATES_DIR / "parents").is_dir() else []
        p_choices = ["(Dùng theo mặc định)"] + p_files
        m_choices = ["(Dùng theo mặc định)", "Lai + Hóa Bụi", "Chỉ Auto Lai"]
        cur_m = self._mode_to_vn.get(ov.get("bot_mode", ""), "(Dùng theo mặc định)")

        v_mode = tk.StringVar(value=cur_m)
        v_p1 = tk.StringVar(value=ov.get("selected_parent_1") or "(Dùng theo mặc định)")
        v_p2 = tk.StringVar(value=ov.get("selected_parent_2") or "(Dùng theo mặc định)")

        frm = ctk.CTkFrame(win, corner_radius=10, fg_color=C["card"], border_width=1, border_color=C["border"])
        frm.pack(fill="x", padx=16, pady=(0, 12))
        for row_i, (txt, var, vals) in enumerate([
            ("Chế độ chạy:", v_mode, m_choices),
            ("Rồng bố 1:", v_p1, p_choices),
            ("Rồng mẹ 2:", v_p2, p_choices),
        ]):
            ctk.CTkLabel(frm, text=txt, font=ctk.CTkFont("Segoe UI", 11, "bold")).grid(row=row_i, column=0, sticky="w", padx=12, pady=7)
            ctk.CTkOptionMenu(frm, variable=var, values=vals, width=240, height=28, fg_color=C["console"], button_color=C["card2"]).grid(row=row_i, column=1, sticky="w", padx=(0, 12), pady=7)

        def _save_ov() -> None:
            new_ov: Dict[str, Any] = {}
            if v_mode.get() in self._mode_from_vn:
                new_ov["bot_mode"] = self._mode_from_vn[v_mode.get()]
            if v_p1.get() in p_files:
                new_ov["selected_parent_1"] = v_p1.get()
            if v_p2.get() in p_files:
                new_ov["selected_parent_2"] = v_p2.get()
            ov_all = self.config_data.setdefault("adb_device_overrides", {})
            if new_ov:
                ov_all[serial] = new_ov
            else:
                ov_all.pop(serial, None)
            save_config(self.config_data)
            win.destroy()
            self._scan_adb_devices()

        def _reset_ov() -> None:
            self.config_data.setdefault("adb_device_overrides", {}).pop(serial, None)
            save_config(self.config_data)
            win.destroy()
            self._scan_adb_devices()

        btns = ctk.CTkFrame(win, fg_color="transparent")
        btns.pack(fill="x", padx=16, pady=(0, 12))
        ctk.CTkButton(btns, text="Dùng mặc định", width=115, height=32, fg_color=C["card2"], command=_reset_ov).pack(side="left")
        ctk.CTkButton(btns, text="Lưu cấu hình riêng", width=155, height=32, fg_color=C["green"], text_color="#052E16", font=ctk.CTkFont("Segoe UI", 11, "bold"), command=_save_ov).pack(side="right")

    def _get_device_effective_config(self, serial: str) -> Dict[str, Any]:
        cfg = dict(self.config_data)
        ov = self.config_data.get("adb_device_overrides", {}).get(serial, {})
        if isinstance(ov, dict):
            for k in ("bot_mode", "selected_parent_1", "selected_parent_2"):
                if ov.get(k):
                    if k.startswith("selected_parent_") and cfg.get(k) != ov[k]:
                        cfg[k + "_stars"] = None
                    cfg[k] = ov[k]
        return cfg

    def _list_profiles(self) -> List[str]:
        names = ["Mặc định"]
        if PROFILES_DIR.is_dir():
            for p in sorted(PROFILES_DIR.glob("*.json")):
                if p.stem not in names:
                    names.append(p.stem)
        return names

    def _load_profile_dict(self, prof_name: str) -> Dict[str, Any]:
        cfg = dict(self.config_data)
        if prof_name and prof_name != "Mặc định":
            if "/" in prof_name or "\\" in prof_name or prof_name not in self._list_profiles():
                raise ValueError(f"Không tìm thấy profile '{prof_name}'.")
            p = PROFILES_DIR / f"{prof_name}.json"
            profile = _config_object(p)
            for old, current in (("drag", "drag_settings"), ("timing", "timings")):
                if isinstance(profile.get(old), dict) and current not in profile:
                    profile[current] = profile[old]
            for key, value in profile.items():
                if key in ("drag_settings", "timings", "confidence", "auto_stop", "pins", "dragon_text_rules") and isinstance(value, dict):
                    cfg[key] = {**cfg.get(key, {}), **value}
                else:
                    cfg[key] = value
            # Profile cũ chưa có điều kiện sao không kế thừa sao từ cặp đã chọn khác.
            for key in PARENT_STAR_KEYS:
                cfg[key] = profile.get(key)
        return _normalize_config(cfg)

    def _validate_run_config(self, cfg: Dict[str, Any], label: str) -> bool:
        for slot, key in enumerate(PARENT_STAR_KEYS, 1):
            try:
                _optional_parent_stars(cfg.get(key))
            except ValueError:
                messagebox.showwarning("Số sao bố mẹ", f"{label}: số sao rồng {slot} phải là số nguyên từ 1–99 hoặc để trống.", parent=self)
                return False
        return True

    def _check_config_conflicts_before_start(self, cfg: Dict[str, Any]) -> bool:
        if not self._validate_run_config(cfg, "Cấu hình"):
            return False
        """Cảnh báo mâu thuẫn cấu hình trước khi chạy (vd: Hóa Bụi Cực hiếm không giới hạn sao khi có luật Chúc phúc)."""
        warns: List[str] = []
        mode = cfg.get("bot_mode", "breed_and_dust")
        if mode != "breed_only" and not cfg.get("dust_rarities"):
            messagebox.showwarning("Chưa chọn nhóm hóa bụi", "Chọn nhóm rồng trong Cài đặt hoặc chuyển sang Chỉ Auto Lai.", parent=self)
            return False
        if mode == "dust_only" or (mode == "breed_and_dust" and not cfg.get("dust_only_session_bred", True)):
            warns.append("Kho cũ cũng được quét. Nhóm có thể bị hóa bụi: " + ", ".join(cfg.get("dust_rarities", [])))
        if mode == "breed_and_dust":
            d_rars = set(cfg.get("dust_rarities", ["Nguyên Liệu"]))
            only_sess = bool(cfg.get("dust_only_session_bred", True))
            by_r = cfg.get("dust_max_star_by_rarity", {}) if isinstance(cfg.get("dust_max_star_by_rarity"), dict) else {}
            g_max = int(cfg.get("dust_max_star", 0) or 0)
            bless_rules = cfg.get("dragon_text_rules", {}).get("bless", []) or []
            if "Cực hiếm" in d_rars and not only_sess:
                eff_epic_max = int(by_r.get("Cực hiếm") or g_max or 0)
                if eff_epic_max == 0 and bless_rules:
                    warns.append("• Bạn đang tick Hóa Bụi [Cực hiếm] với mức sao = 0 (tất cả) và tắt Sổ Tay, trong khi có luật Chúc phúc — có thể hóa bụi nhầm rồng vừa Chúc phúc! (Nên đặt 'Cực hiếm: 20' hoặc '23' trong Cài Đặt).")
        if not warns:
            return True
        return messagebox.askyesno(
            "Cảnh báo cấu hình an toàn",
            "Phát hiện cài đặt có thể gây hóa bụi nhầm:\n\n" + "\n".join(warns) + "\n\nBạn vẫn muốn tiếp tục chạy chứ?",
            parent=self,
        )

    def _run_preflight_ui(self) -> None:
        """Trợ lý Chẩn Đoán & Thiết Lập Nhanh 3 Bước cho người mới."""
        self._save_all_settings(silent=True)
        ctrl = self.config_data.get("control_mode", "windows")
        serial = next((s for s, v in self.adb_device_vars.items() if v.get()), "") if ctrl == "adb" else ""
        tmp = DaoRongBot(
            BASE_DIR, self.config_data, lambda _m: None, lambda _s: None,
            adb=self.adb_ctrl if ctrl == "adb" else None, adb_serial=serial,
            shared_text_matcher=self.shared_text_matcher, shared_name_cache=self.shared_name_cache,
            shared_calibrator=self.shared_calibrator, shared_pair_stats=self.shared_pair_stats,
            shared_yolo=self.shared_yolo,
        )
        checks = tmp.run_preflight_check()

        # Thêm kiểm tra an toàn Hóa Bụi
        d_rars = set(self.config_data.get("dust_rarities", ["Nguyên Liệu"]))
        by_r = self.config_data.get("dust_max_star_by_rarity", {}) if isinstance(self.config_data.get("dust_max_star_by_rarity"), dict) else {}
        g_max = int(self.config_data.get("dust_max_star", 0) or 0)
        epic_safe = ("Cực hiếm" not in d_rars) or bool(self.config_data.get("dust_only_session_bred", True)) or int(by_r.get("Cực hiếm") or g_max or 0) > 0
        checks.append((
            epic_safe,
            "Khiên bảo vệ Hóa Bụi",
            "An toàn (đã giới hạn sao / bật Sổ Tay)" if epic_safe else "Đang bật Hóa Bụi Cực hiếm = 0 sao (nên đặt giới hạn sao <= 23)",
        ))

        win = ctk.CTkToplevel(self)
        win.title("🩺 Chẩn Đoán & Thiết Lập Nhanh")
        win.geometry("540x360")
        win.resizable(False, False)
        win.attributes("-topmost", True)
        win.configure(fg_color=C["bg"])

        all_ok = all(ok for ok, _, _ in checks)
        ctk.CTkLabel(
            win,
            text="✅ Mọi thứ đã SẴN SÀNG chạy!" if all_ok else "⚠️ Cần hoàn tất các mục đánh dấu đỏ bên dưới:",
            font=ctk.CTkFont("Segoe UI", 13, "bold"),
            text_color=C["green"] if all_ok else C["amber"],
        ).pack(anchor="w", padx=16, pady=(14, 8))

        box = ctk.CTkFrame(win, corner_radius=10, fg_color=C["card"], border_width=1, border_color=C["border"])
        box.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        for ok, title, desc in checks:
            r = ctk.CTkFrame(box, fg_color="transparent")
            r.pack(fill="x", padx=12, pady=5)
            ctk.CTkLabel(r, text="✅" if ok else "❌", width=22, font=ctk.CTkFont("Segoe UI", 12)).pack(side="left")
            ctk.CTkLabel(r, text=f"{title}:", font=ctk.CTkFont("Segoe UI", 11, "bold"), text_color=C["text"]).pack(side="left", padx=(2, 6))
            ctk.CTkLabel(r, text=desc, font=ctk.CTkFont("Segoe UI", 11), text_color=C["green"] if ok else C["amber"]).pack(side="left")

        bar = ctk.CTkFrame(win, fg_color="transparent")
        bar.pack(fill="x", padx=16, pady=(0, 12))
        ctk.CTkButton(bar, text="🔍 Quét ADB", width=96, height=30, fg_color=C["primary"], command=lambda: (self._scan_adb_devices(), win.destroy())).pack(side="left", padx=(0, 6))
        ctk.CTkButton(bar, text="🧠 Mở Luật Rồng", width=118, height=30, fg_color=C["card2"], command=lambda: (self._show_page("dragons"), win.destroy())).pack(side="left", padx=(0, 6))
        ctk.CTkButton(bar, text="⚙️ Mở Cài Đặt", width=106, height=30, fg_color=C["card2"], command=lambda: (self._show_page("settings"), win.destroy())).pack(side="left")
        ctk.CTkButton(bar, text="Đóng", width=76, height=30, fg_color=C["green"], text_color="#052E16", font=ctk.CTkFont("Segoe UI", 11, "bold"), command=win.destroy).pack(side="right")

    # ------------------------------------------------------------------
    # PROFILE, MINI-HUD, THỐNG KÊ, DỌN AI & LƯU CÀI ĐẶT
    # ------------------------------------------------------------------
    def _browse_adb_exe(self) -> None:
        fp = filedialog.askopenfilename(title="Chọn file adb.exe", filetypes=[("ADB", "*.exe"), ("Tất cả", "*.*")])
        if fp:
            self.var_adb_path.set(fp)
            self._save_all_settings(silent=True)

    def _open_rare_shots_folder(self) -> None:
        d = BASE_DIR / "lich_su_rong_quy"
        d.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(str(d))

    def _clear_ai_cache(self) -> None:
        n = self.shared_name_cache.clear()
        self.shared_calibrator.clear()
        ai_lbl = "● AI Thị Giác Thông Minh: Đang hoạt động" if self.shared_yolo.ready else "● AI Thị Giác: Chế độ chuẩn"
        self.lbl_ai_cache_info.configure(text=f"{ai_lbl}  •  Đã nhớ 0 rồng")
        self.append_log(f"Đã dọn sạch {n} mẫu trong bộ nhớ AI tự học.")

    def _refresh_pair_stats_ui(self) -> None:
        if not hasattr(self, "txt_pair_stats"):
            return
        self.txt_pair_stats.configure(state=tk.NORMAL)
        self.txt_pair_stats.delete("1.0", tk.END)
        if not self.shared_pair_stats.data:
            self.txt_pair_stats.insert(tk.END, "Chưa có dữ liệu. Chạy vài lượt lai để xem tỷ lệ nổ theo từng cặp bố mẹ tại đây.")
        else:
            self.txt_pair_stats.insert(tk.END, f"{'CẶP RỒNG BỐ MẸ':<38} | {'LAI':>5} | {'NL%':>5} | {'HIẾM%':>6} | {'C.HIẾM%':>7} | {'EV%':>5}\n" + "-" * 78 + "\n")
            for pair, d in sorted(self.shared_pair_stats.data.items(), key=lambda x: x[1].get("breeds", 0), reverse=True):
                tot = max(1, d.get("breeds", 0))
                self.txt_pair_stats.insert(
                    tk.END,
                    f"{pair[:38]:<38} | {tot:>5} | {d.get('material',0)*100/tot:>4.1f}% | {d.get('rare',0)*100/tot:>5.1f}% | {d.get('epic',0)*100/tot:>6.1f}% | {d.get('event',0)*100/tot:>4.1f}%\n",
                )
        self.txt_pair_stats.configure(state=tk.DISABLED)

    def _clear_pair_stats(self) -> None:
        self.shared_pair_stats.clear()
        self._refresh_pair_stats_ui()

    def _toggle_mini_hud(self) -> None:
        if self._mini_hud is not None and self._mini_hud.winfo_exists():
            self._mini_hud.destroy()
            self._mini_hud = None
            self.deiconify()
            return
        self.withdraw()
        hud = ctk.CTkToplevel(self)
        hud.title("DaoRong HUD")
        hud.geometry("340x96+20+20")
        hud.attributes("-topmost", True)
        hud.resizable(False, False)
        hud.configure(fg_color=C["topbar"])
        hud.protocol("WM_DELETE_WINDOW", self._toggle_mini_hud)
        top = ctk.CTkFrame(hud, fg_color="transparent")
        top.pack(fill="x", padx=10, pady=(8, 4))
        self._hud_lbl_status = ctk.CTkLabel(top, text="Sẵn sàng", font=ctk.CTkFont("Segoe UI", 11, "bold"), text_color=C["accent"])
        self._hud_lbl_status.pack(side="left")
        self._hud_lbl_kpi = ctk.CTkLabel(top, text="Lai: 0 | Quý: 0", font=ctk.CTkFont("Segoe UI", 11, "bold"), text_color="#FDE047")
        self._hud_lbl_kpi.pack(side="right")
        btns = ctk.CTkFrame(hud, fg_color="transparent")
        btns.pack(fill="x", padx=10, pady=(2, 8))
        ctk.CTkButton(btns, text="▶ / ⏸", width=70, height=30, fg_color=C["green"], text_color="#052E16", font=ctk.CTkFont("Segoe UI", 11, "bold"), command=self.on_toggle_start_stop).pack(side="left", padx=(0, 6))
        ctk.CTkButton(btns, text="↻ Lại", width=64, height=30, fg_color=C["primary"], font=ctk.CTkFont("Segoe UI", 11, "bold"), command=self.on_restart_from_egg).pack(side="left", padx=(0, 6))
        ctk.CTkButton(btns, text="■ Dừng", width=66, height=30, fg_color=C["red"], font=ctk.CTkFont("Segoe UI", 11, "bold"), command=self.on_stop_all).pack(side="left", padx=(0, 6))
        ctk.CTkButton(btns, text="Mở rộng", width=82, height=30, fg_color=C["card2"], font=ctk.CTkFont("Segoe UI", 11), command=self._toggle_mini_hud).pack(side="right")
        self._mini_hud = hud

    def _refresh_all_lists(self) -> None:
        for fname, lbl in self._ui_status_lbls.items():
            lbl.configure(text="✓" if (TEMPLATES_DIR / "ui" / fname).is_file() else "✕",
                          text_color=C["green"] if (TEMPLATES_DIR / "ui" / fname).is_file() else C["red"])
        self._refresh_active_rule_view()
        parent_files = sorted(p.name for p in (TEMPLATES_DIR / "parents").iterdir() if p.suffix.lower() in {".png", ".jpg", ".jpeg"})
        opts = parent_files if parent_files else ["(Chưa có mẫu)"]
        self.combo_p1.configure(values=opts)
        self.combo_p2.configure(values=opts)
        for var in (self.var_p1, self.var_p2):
            if var.get() not in parent_files:
                var.set("(Chưa có mẫu)")
        self._refresh_parent_thumbs()

    def _save_all_settings(self, silent: bool = False) -> bool:
        try:
            hops_val = int(self.var_hops.get() or 2)
            dust_max_val = max(0, int(self.var_dust_max_star.get() or 0))
            wd_sec_val = max(0, int(self.var_watchdog_sec.get() or 0))
            as_mins_val = max(0, int(self.var_as_mins.get() or 0))
            as_breeds_val = max(0, int(self.var_as_breeds.get() or 0))
            as_rare_val = max(0, int(self.var_as_rare.get() or 0))
        except ValueError:
            if not silent:
                messagebox.showerror("Sai định dạng", "Các ô số (lọc sao, số đảo, hẹn giờ, watchdog) phải là số nguyên.")
            return False

        self.config_data["window_title_keyword"] = self.var_win_title.get().strip() or "AUTO"
        try:
            stars = [_optional_parent_stars(v.get()) for v in self.parent_stars]
        except ValueError:
            messagebox.showwarning("Số sao bố mẹ", "Nhập số nguyên 1–99 hoặc để trống.", parent=self)
            return False
        self.config_data.update(zip(PARENT_STAR_KEYS, stars))
        self.config_data["selected_parent_1"] = "" if self.var_p1.get() == "(Chưa có mẫu)" else self.var_p1.get()
        self.config_data["selected_parent_2"] = "" if self.var_p2.get() == "(Chưa có mẫu)" else self.var_p2.get()
        self.config_data["bot_mode"] = self._mode_from_vn.get(self.var_bot_mode_vn.get(), "breed_and_dust")
        self.config_data["control_mode"] = self._ctrl_from_vn.get(self.var_ctrl_mode_vn.get(), "windows")
        self.config_data["unknown_dragon_action"] = self._unk_map_from_vn.get(self.var_unknown_vn.get(), "keep")
        self.config_data["guard_bag"] = self.guard_bag.get()
        self.config_data["speed_preset"] = self._spd_from_vn.get(self.var_speed_vn.get(), "fast")
        self.config_data["island_hops"] = hops_val
        self.config_data["dust_max_star"] = dust_max_val
        by_rar_out: Dict[str, int] = {}
        for r_lbl, sv_r in getattr(self, "var_dust_star_by_rar", {}).items():
            raw_s = sv_r.get().strip()
            if raw_s.isdigit() and int(raw_s) > 0:
                by_rar_out[r_lbl] = int(raw_s)
        self.config_data["dust_max_star_by_rarity"] = by_rar_out
        self.config_data["dust_rarities"] = [k for k, v in self.var_dust_rars.items() if v.get()]
        self.config_data["dust_only_session_bred"] = bool(self.var_dust_only_session.get())
        self.config_data["watchdog_seconds"] = wd_sec_val
        self.config_data["economy_mode"] = self.var_economy.get()
        self.config_data["adb_path"] = self.var_adb_path.get().strip()
        self.adb_ctrl.custom_adb_path = self.config_data["adb_path"]
        self.config_data["use_color_check"] = True
        self.config_data["auto_scale_templates"] = True
        self.config_data["enable_text_ocr"] = True
        self.config_data["auto_check_update"] = bool(self.var_auto_update.get())
        self.config_data["human_like_input"] = bool(self.var_human_like.get())
        self.config_data["human_break_enabled"] = bool(self.var_human_break.get())
        self.config_data["save_rare_snapshots"] = bool(self.var_save_rare.get())
        self.config_data["sound_alert"] = bool(self.var_sound_alert.get())
        self.config_data["verbose_log"] = bool(self.var_verbose_log.get())
        self.config_data["watchdog_relaunch"] = bool(self.var_watchdog_relaunch.get())
        self.config_data["enable_remote_notify"] = bool(self.var_remote_notify.get())
        self.config_data["discord_webhook"] = self.var_dc_webhook.get().strip()
        self.config_data["auto_stop"] = {
            "enabled": bool(self.var_as_enabled.get()),
            "max_minutes": as_mins_val,
            "max_breeds": as_breeds_val,
            "stop_on_rare_count": as_rare_val,
            "stop_on_epic_or_event": bool(self.var_as_epic.get()),
        }
        acc = self.var_accuracy.get()
        self.config_data["accuracy_mode"] = acc
        self.config_data["confidence"] = dict(ACCURACY_PRESETS.get(acc, ACCURACY_PRESETS["Chuẩn"]))
        save_config(self.config_data)
        self._refresh_scope()
        if not silent:
            self.append_log("Đã lưu toàn bộ cài đặt.")
        return True

    # ------------------------------------------------------------------
    # ĐIỀU KHIỂN CHẠY / TẠM DỪNG / CHẠY LẠI / DỪNG KHẨN CẤP
    # ------------------------------------------------------------------
    def _active_bots(self) -> List[DaoRongBot]:
        bots: List[DaoRongBot] = []
        if self.bot is not None and self.bot.is_running:
            bots.append(self.bot)
        for b in self.multi_bots.values():
            if b.is_running:
                bots.append(b)
        return bots

    def on_toggle_start_stop(self) -> None:
        running = self._active_bots()
        if running:
            if any(not b.is_paused for b in running):
                for b in running:
                    b.pause()
                self.lbl_badge.configure(text=" ⏸ Tạm dừng ", fg_color="#78350F", text_color="#FDE68A")
                self.btn_play_pause.configure(text="▶  TIẾP TỤC (Ctrl+Enter)", fg_color=C["green"], text_color="#052E16")
            else:
                for b in running:
                    b.resume()
                self.lbl_badge.configure(text=" ● Đang chạy ", fg_color="#14532D", text_color="#4ADE80")
                self.btn_play_pause.configure(text="⏸  TẠM DỪNG (Ctrl+Enter)", fg_color=C["amber"], text_color="#451A03")
        else:
            self._start_bot(restart_from_egg=False)

    def on_restart_from_egg(self) -> None:
        running = self._active_bots()
        if running:
            for b in running:
                b.restart_from_beginning()
            self.lbl_badge.configure(text=" ● Đang chạy lại ", fg_color="#14532D", text_color="#4ADE80")
            self.btn_play_pause.configure(text="⏸  TẠM DỪNG (Ctrl+Enter)", fg_color=C["amber"], text_color="#451A03")
        else:
            self._start_bot(restart_from_egg=True)

    def _toggle_single_adb_bot(self, serial: str) -> None:
        self._save_all_settings(silent=True)
        existing = self.multi_bots.get(serial)
        btn = self.adb_device_btns.get(serial)
        if existing is not None and existing.is_running:
            if existing.is_paused:
                existing.resume()
                if btn:
                    btn.configure(text="⏸", fg_color=C["amber"], text_color="#451A03")
            else:
                existing.pause()
                if btn:
                    btn.configure(text="▶", fg_color=C["green"], text_color="#052E16")
            return
        if not self._save_all_settings(silent=False):
            return
        if self._probe_busy or not self._confirm_memory(len(self._active_bots()) + 1):
            return
        acc_cfg = self._get_device_effective_config(serial)
        if not acc_cfg.get("selected_parent_1") or not acc_cfg.get("selected_parent_2"):
            messagebox.showwarning("Thiếu rồng bố mẹ", f"Thiết bị {serial} chưa chọn đủ 2 rồng bố mẹ!")
            return
        if not self._check_config_conflicts_before_start(acc_cfg):
            return
        lbl = f"ADB {serial}"
        bot = DaoRongBot(
            BASE_DIR, acc_cfg,
            lambda m, l=lbl: self.append_log(f"[{l}] {m}"),
            lambda st, s=serial: self._update_multi_stats(s, st),
            alert_callback=self._on_bot_alert, adb=self.adb_ctrl, adb_serial=serial, account_label=lbl,
            shared_text_matcher=self.shared_text_matcher, shared_name_cache=self.shared_name_cache,
            shared_calibrator=self.shared_calibrator, shared_pair_stats=self.shared_pair_stats,
                shared_yolo=self.shared_yolo,
        )
        self.multi_bots[serial] = bot
        bot.start(restart_from_egg=False)
        if btn:
            btn.configure(text="⏸", fg_color=C["amber"], text_color="#451A03")

    def _confirm_memory(self, count: int) -> bool:
        if count < 2:
            return True
        free = available_ram_gib()
        if free is None or free >= 1.5:
            return True
        return messagebox.askyesno("RAM trống thấp",
            f"Máy còn {free:.1f} GiB RAM trống. Nên thử một giả lập trước. Vẫn chạy {count} giả lập?",
            parent=self, default="no")

    def _start_bot(self, restart_from_egg: bool = False) -> None:
        if self._probe_busy:
            self.append_log("Hãy đợi kiểm tra ADB hoàn tất.")
            return
        if not self._save_all_settings(silent=False):
            return
        if self.config_data.get("control_mode", "windows") == "adb":
            sels = [s for s, v in self.adb_device_vars.items() if v.get()]
            if not sels:
                messagebox.showwarning("Chưa chọn thiết bị ADB", "Hãy bấm 'Quét ADB' và tick ít nhất 1 giả lập!")
                return
            if not self._confirm_memory(len(sels)):
                return
            acc_configs_run: List[Tuple[str, Dict[str, Any]]] = []
            for serial in sels:
                acc_cfg = self._get_device_effective_config(serial)
                ap1 = acc_cfg.get("selected_parent_1", "")
                ap2 = acc_cfg.get("selected_parent_2", "")
                if not ap1 or not ap2:
                    messagebox.showwarning("Thiếu rồng bố mẹ", f"Thiết bị {serial} chưa chọn đủ 2 rồng bố mẹ!")
                    return
                if ap1 == ap2:
                    messagebox.showwarning("Trùng cặp rồng bố mẹ", f"Thiết bị {serial} đang chọn trùng 2 rồng bố mẹ!")
                    return
                if not self._check_config_conflicts_before_start(acc_cfg):
                    return
                acc_configs_run.append((serial, acc_cfg))
            self.multi_bots.clear()
            for idx, (serial, acc_cfg) in enumerate(acc_configs_run, 1):
                lbl = f"Acc #{idx} ({serial})"
                bot = DaoRongBot(
                    BASE_DIR, acc_cfg,
                    lambda m, l=lbl: self.append_log(f"[{l}] {m}"),
                    lambda st, s=serial: self._update_multi_stats(s, st),
                    alert_callback=self._on_bot_alert, adb=self.adb_ctrl, adb_serial=serial, account_label=lbl,
                    shared_text_matcher=self.shared_text_matcher, shared_name_cache=self.shared_name_cache,
                    shared_calibrator=self.shared_calibrator, shared_pair_stats=self.shared_pair_stats,
                shared_yolo=self.shared_yolo,
                )
                self.multi_bots[serial] = bot
                bot.start(restart_from_egg=restart_from_egg)
            self.lbl_badge.configure(text=f" ● Chạy ngầm ({len(sels)} acc) ", fg_color="#14532D", text_color="#4ADE80")
            self.btn_play_pause.configure(text="⏸  TẠM DỪNG (Ctrl+Enter)", fg_color=C["amber"], text_color="#451A03")
            return

        p1 = self.config_data.get("selected_parent_1", "")
        p2 = self.config_data.get("selected_parent_2", "")
        if not p1 or not p2:
            messagebox.showwarning("Chưa chọn cặp rồng", "Hãy chụp và chọn đủ 2 rồng bố mẹ trước khi chạy!")
            return
        if p1 == p2:
            messagebox.showwarning("Trùng cặp rồng bố mẹ", "Rồng bố/mẹ 1 và Rồng bố/mẹ 2 đang chọn giống hệt nhau!\nHãy chọn 2 con khác nhau ở 2 ô Bố/Mẹ.")
            return
        if not self._check_config_conflicts_before_start(self.config_data):
            return
        self.bot = DaoRongBot(
            BASE_DIR, self.config_data, self.append_log, self.update_stats,
            alert_callback=self._on_bot_alert, account_label="Chuột chính",
            shared_text_matcher=self.shared_text_matcher, shared_name_cache=self.shared_name_cache,
            shared_calibrator=self.shared_calibrator, shared_pair_stats=self.shared_pair_stats,
                shared_yolo=self.shared_yolo,
        )
        self.lbl_badge.configure(text=" ● Đang chạy ", fg_color="#14532D", text_color="#4ADE80")
        self.btn_play_pause.configure(text="⏸  TẠM DỪNG (Ctrl+Enter)", fg_color=C["amber"], text_color="#451A03")
        self.bot.start(restart_from_egg=restart_from_egg)

    def on_stop_all(self) -> None:
        if self.bot is not None and self.bot.is_running:
            self.bot.stop()
        for b in self.multi_bots.values():
            if b.is_running:
                b.stop()
        try:
            self.adb_ctrl.close_all_shells()
        except Exception:
            pass
        self.lbl_badge.configure(text=" ● Đã dừng ", fg_color="#450A0A", text_color="#FCA5A5")
        self.btn_play_pause.configure(text="▶  BẮT ĐẦU (Ctrl+Enter)", fg_color=C["green"], text_color="#052E16")

    def _on_bot_alert(self, title: str, message: str) -> None:
        def _show() -> None:
            if self.config_data.get("sound_alert", True) and winsound is not None:
                try:
                    winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
                except Exception:
                    pass
            messagebox.showinfo(title, message, parent=self._mini_hud if (self._mini_hud and self._mini_hud.winfo_exists()) else self)
        self.after(0, _show)

    def append_log(self, msg: str) -> None:
        line = f"[{datetime.now().strftime('%H:%M:%S')}] {msg}\n"
        tag = "info"
        if any(k in msg for k in ("[LỖI", "[DỪNG]")):
            tag = "err"
        elif any(k in msg for k in ("[CẢNH BÁO]", "[PHỤC HỒI]", "[CHẨN ĐOÁN]", "Bỏ qua", "Nghỉ")):
            tag = "warn"
        elif any(k in msg for k in ("Lai ra:", "Chúc phúc", "HOÀN THÀNH", "Xong", "✨", "⚡")):
            tag = "ok"
        self._log_pending.append((line, tag))

    def _flush_log(self) -> None:
        # One Tk redraw per batch. No Tk calls from logging workers.
        try:
            if not self._log_pending:
                return
            limit = max(1, int(self.config_data.get("max_log_lines", 250)))
            self.txt_log.configure(state=tk.NORMAL)
            for _ in range(min(120, len(self._log_pending))):
                line, tag = self._log_pending.popleft()
                self.txt_log.insert(tk.END, line, tag)
                self._log_line_count += line.count("\n")
            if self._log_line_count > limit:
                self.txt_log.delete("1.0", f"{self._log_line_count - limit + 1}.0")
                self._log_line_count = limit
            self.txt_log.see(tk.END)
            self.txt_log.configure(state=tk.DISABLED)
        finally:
            self.after(150 if self._log_pending else 400, self._flush_log)

    def _clear_log(self) -> None:
        self._log_pending.clear()
        self.txt_log.configure(state=tk.NORMAL)
        self.txt_log.delete("1.0", tk.END)
        self.txt_log.configure(state=tk.DISABLED)
        self._log_line_count = 0

    def _copy_log(self) -> None:
        c = self.txt_log.get("1.0", tk.END).strip()
        if c:
            self.clipboard_clear()
            self.clipboard_append(c)

    def _refresh_rare_drops(self, drops: List[Dict[str, Any]]) -> None:
        self.lb_rare_drops.delete(0, tk.END)
        for d in drops:
            st = f"{d['stars']}★" if d.get("stars") else ""
            self.lb_rare_drops.insert(tk.END, f"[{d['time']}] {d['name']} {st} ({d['rarity']})")

    def update_stats(self, stats: BotStats) -> None:
        def _upd() -> None:
            rare_tot = stats.rare_hits + stats.epic_hits + stats.event_hits
            self.lbl_state.configure(text=stats.current_state[:32])
            self._stat_lbls["breeds"].configure(text=str(stats.breeds))
            self._stat_lbls["kept"].configure(text=str(stats.kept))
            self._stat_lbls["blessed"].configure(text=str(stats.blessed))
            self._stat_lbls["sold"].configure(text=str(stats.sold))
            self._stat_lbls["dusted"].configure(text=str(stats.dusted))
            self._stat_lbls["rare_total"].configure(text=str(rare_tot))
            self.lbl_speed_rate.configure(text=f"NHẬT KÝ HOẠT ĐỘNG  •  {stats.breeds_per_min:.1f} lượt/phút")
            self._refresh_rare_drops(stats.recent_drops)
            if self._hud_lbl_status and self._hud_lbl_status.winfo_exists():
                self._hud_lbl_status.configure(text=stats.current_state[:22])
                self._hud_lbl_kpi.configure(text=f"Lai: {stats.breeds} | Quý: {rare_tot}")
            if stats.current_state == "Đã dừng":
                self.lbl_badge.configure(text=" ● Đã dừng ", fg_color="#450A0A", text_color="#FCA5A5")
                self.btn_play_pause.configure(text="▶  BẮT ĐẦU (Ctrl+Enter)", fg_color=C["green"], text_color="#052E16")
            elif stats.current_state.startswith("Tạm dừng"):
                self.lbl_badge.configure(text=" ⏸ Tạm dừng ", fg_color="#78350F", text_color="#FDE68A")
                self.btn_play_pause.configure(text="▶  TIẾP TỤC (Ctrl+Enter)", fg_color=C["green"], text_color="#052E16")
        self.after(0, _upd)

    def _update_multi_stats(self, serial: str, stats: BotStats) -> None:
        def _upd() -> None:
            st_lbl = self.adb_device_status_lbls.get(serial)
            if st_lbl is not None and st_lbl.winfo_exists():
                st_lbl.configure(text=f"Lai: {stats.breeds} | Bụi: {stats.dusted}")
            all_b = list(self.multi_bots.values())
            if all_b and not any(b.is_running and b.stats.current_state != "Đã dừng" for b in all_b):
                self.lbl_badge.configure(text="Đã dừng", fg_color=C["card2"], text_color=C["sub"])
                self.lbl_state.configure(text="Chờ phiên mới")
                self.btn_play_pause.configure(text="▶  BẮT ĐẦU (Ctrl+Enter)", fg_color=C["green"], text_color="#052E16")
            tot_b = sum(b.stats.breeds for b in all_b)
            tot_r = sum(b.stats.rare_hits + b.stats.epic_hits + b.stats.event_hits for b in all_b)
            self._stat_lbls["breeds"].configure(text=str(tot_b))
            self._stat_lbls["kept"].configure(text=str(sum(b.stats.kept for b in all_b)))
            self._stat_lbls["blessed"].configure(text=str(sum(b.stats.blessed for b in all_b)))
            self._stat_lbls["sold"].configure(text=str(sum(b.stats.sold for b in all_b)))
            self._stat_lbls["dusted"].configure(text=str(sum(b.stats.dusted for b in all_b)))
            self._stat_lbls["rare_total"].configure(text=str(tot_r))
            self.lbl_speed_rate.configure(text=f"NHẬT KÝ HOẠT ĐỘNG  •  {sum(b.stats.breeds_per_min for b in all_b):.1f} lượt/phút ({len(all_b)} acc)")
            self._refresh_rare_drops([d for b in all_b for d in b.stats.recent_drops][:30])
        self.after(0, _upd)

    def _refresh_session_panel(self):
        active = self._active_bots()
        running = [b for b in active if not b.is_paused]
        uptime = max((int(time.monotonic() - b.stats.started_at) for b in active if b.stats.started_at), default=0)
        retries = sum(b.stats.recoveries for b in active)
        requests = sum(b.stats.requests for b in active)
        limit = self.var_as_breeds.get() if self.var_as_enabled.get() else "0"
        if active:
            caps = [b.config.get("auto_stop", {}) for b in active]
            limit = str(sum(int(c.get("max_breeds") or 0) for c in caps)) if all(
                c.get("enabled") and c.get("max_breeds") for c in caps) else "0"
        quota = f"{requests}/{limit}" if limit and limit != "0" else str(requests)
        clock = f"{uptime//3600:02}:{uptime//60%60:02}:{uptime%60:02}"
        self.session_readout.configure(text=f"{clock}   ·   Lệnh lai {quota}   ·   Phục hồi {retries}   ·   Chạy {len(running)}/{len(active)}")
        if self.multi_bots and active:
            if len(active) == 1 and getattr(active[0], "bag", None):
                bot = active[0]
                free = max(0, bot.bag.free - max(bot.stats.requests, bot.stats.kept))
                self.probe_readout.configure(text=f"Túi {bot.bag.capacity} ô · Dự kiến trống {free} · Chừa 2 ô",
                                             text_color=C["amber" if free <= 2 else "accent"])
            if not running:
                self.lbl_badge.configure(text="Tạm dừng", fg_color="#78350F", text_color="#FDE68A")
                self.btn_play_pause.configure(text="▶  TIẾP TỤC (Ctrl+Enter)", fg_color=C["green"], text_color="#052E16")
            if len(active) == 1:
                self.lbl_state.configure(text=active[0].stats.current_state[:34])
        self.after(1000 if active else 3000, self._refresh_session_panel)

    def _probe_adb(self, bag=False):
        if self._probe_busy:
            return
        serials = [s for s, v in self.adb_device_vars.items() if v.get()]
        if self._active_bots() or len(serials) != 1 or self.var_ctrl_mode_vn.get() != "Chạy Ngầm ADB":
            self.probe_readout.configure(text="Dừng bot và chọn đúng một thiết bị ADB để kiểm tra.", text_color=C["amber"])
            return
        self._probe_busy = True
        self.bag_button.configure(state="disabled")
        self.probe_button.configure(state="disabled", text="Đang quét…" if bag else "Đang đo…")
        if bag:
            self.probe_readout.configure(text="Đang lật trang túi rồng · Vui lòng không chạm vào game")
        def finish(text, color):
            self._probe_busy = False
            self.bag_button.configure(state="normal")
            self.probe_button.configure(state="normal", text="Đọc màn hình ADB")
            self.probe_readout.configure(text=text, text_color=C[color])
            self.append_log("[ĐỌC ADB] " + text)
        def worker():
            try:
                if bag:
                    report = scan_bag(self.adb_ctrl, serials[0])
                    self.after(0, finish, report.summary(), "accent" if report.budget else "amber")
                    return
                result = inspect_display(self.adb_ctrl, serials[0], TEMPLATES_DIR / "ui")
                text = f"{result.width}×{result.height}   ·   {result.latency_ms} ms/ảnh   ·   {result.screen}"
                color = "amber" if result.latency_ms > 500 or result.screen.startswith("Chưa") else "accent"
            except Exception as error:
                text, color = str(error)[:84], "red"
            self.after(0, finish, text, color)
        threading.Thread(target=worker, daemon=True).start()

    def _poll_emulator_status(self) -> None:
        try:
            if self.config_data.get("control_mode", "windows") == "adb":
                free = available_ram_gib()
                if free is not None:
                    self.lbl_memory.configure(text=f"RAM trống {free:.1f} GiB",
                                              text_color=C["amber"] if free < 1.5 else C["sub"])
                cnt = sum(1 for v in self.adb_device_vars.values() if v.get())
                txt = f"● ADB: {cnt}" if cnt > 0 else "● ADB"
                self.lbl_ld_status.configure(text=txt, text_color=C["green"] if cnt > 0 else C["amber"])
            else:
                kw = self.config_data.get("window_title_keyword", "AUTO")
                sv = getattr(self, "_status_vision", None)
                if sv is None or getattr(sv, "window_keyword", None) != kw:
                    sv = VisionEngine(kw)
                    self._status_vision = sv
                rect = sv.get_target_window()
                if rect.found_window:
                    self.lbl_ld_status.configure(text=f"● {(rect.title or 'Giả lập')[:14]} ({rect.width}×{rect.height})", text_color=C["green"])
                else:
                    self.lbl_ld_status.configure(text="● Chưa thấy giả lập", text_color=C["amber"])
        except Exception:
            pass
        self._refresh_scope()
        self.after(8000, self._poll_emulator_status)

    def _register_hotkeys(self) -> None:
        self.bind_all("<Control-Return>", lambda _e: self.on_toggle_start_stop())
        self.bind_all("<Escape>", lambda _e: self.on_stop_all())
        if keyboard is not None:
            try:
                keyboard.add_hotkey("ctrl+enter", lambda: self.after(0, self.on_toggle_start_stop), suppress=False)
                keyboard.add_hotkey("esc", lambda: self.after(0, self.on_stop_all), suppress=False)
            except Exception:
                pass
        self.append_log("Sẵn sàng • CTRL+ENTER: Chạy / Tạm dừng  |  ESC: Dừng khẩn cấp.")

    # ------------------------------------------------------------------
    # AUTO-UPDATE QUA GITHUB RELEASES
    # ------------------------------------------------------------------
    def _periodic_update_check(self) -> None:
        self._check_update_async(silent=True)
        self.after(3_600_000, self._periodic_update_check)

    def _check_update_async(self, silent: bool = False) -> None:
        url = self.config_data.get("update_manifest_url", "") or DEFAULT_MANIFEST_URL

        def worker() -> None:
            info = check_for_update(url)
            self.after(0, self._handle_update_result, info, silent)

        threading.Thread(target=worker, daemon=True).start()

    def _handle_update_result(self, info, silent: bool) -> None:
        if info.error:
            if not silent:
                messagebox.showwarning("Kiểm tra cập nhật", info.error, parent=self)
            return
        if info.has_update:
            self._pending_update_info = info
            note_short = (info.notes or "").strip()[:95]
            self.lbl_update_banner.configure(text=f"🔔 Có bản mới v{info.latest_version}! {note_short}")
            if not self.update_banner.winfo_ismapped():
                self.update_banner.pack(side="top", fill="x", before=self.content)
            # Đổi màu nút Cập nhật trên thanh tiêu đề để người đang mở app thấy ngay lập tức!
            self.btn_check_update.configure(
                text=f"● v{info.latest_version}",
                fg_color=C["amber"],
                hover_color="#D97706",
                text_color="#451A03",
            )
            if self._last_notified_update_ver != info.latest_version:
                self._last_notified_update_ver = info.latest_version
                self.append_log(f"🔔 [CẬP NHẬT] Đã có phiên bản mới v{info.latest_version}! Bấm 'Cập nhật ngay' trên thanh vàng.")
                if winsound is not None and self.config_data.get("sound_alert", True):
                    try:
                        winsound.MessageBeep(winsound.MB_ICONASTERISK)
                    except Exception:
                        pass
            if not silent:
                self._apply_pending_update()
        elif not silent:
            messagebox.showinfo("Cập nhật", f"Bạn đang dùng bản mới nhất (v{CURRENT_VERSION})!", parent=self)

    def _apply_pending_update(self) -> None:
        info = self._pending_update_info
        if not info or self._update_in_progress:
            return
        if not messagebox.askyesno("Cập nhật bản mới", f"Tải và cập nhật lên v{info.latest_version} ngay?\n(Toàn bộ rồng bố mẹ, luật rồng và Profile sẽ được giữ nguyên)", parent=self):
            return
        self.on_stop_all()
        self._update_in_progress = True
        win = ctk.CTkToplevel(self)
        win.title("Đang cập nhật...")
        win.geometry("380x120")
        win.attributes("-topmost", True)
        win.protocol("WM_DELETE_WINDOW", lambda: None)
        lbl = ctk.CTkLabel(win, text="Đang tải bản cập nhật...", font=ctk.CTkFont("Segoe UI", 12, "bold"))
        lbl.pack(pady=(18, 8))
        bar = ctk.CTkProgressBar(win, width=320)
        bar.set(0.05)
        bar.pack(pady=6)

        def show_error(error: str) -> None:
            self._update_in_progress = False
            win.destroy()
            messagebox.showerror("Lỗi cập nhật", error, parent=self)

        def worker() -> None:
            try:
                plan = download_and_prepare_update(
                    info.download_url, BASE_DIR, expected_sha256=getattr(info, "sha256", ""),
                    progress_cb=lambda r, t: self.after(0, lambda: (bar.set(r), lbl.configure(text=t))),
                )
                launch_updater_and_exit(plan)
            except Exception as exc:
                self.after(0, show_error, str(exc))
                return

        threading.Thread(target=worker, daemon=True).start()

    def _open_models_folder(self) -> None:
        folder = BASE_DIR / "models"
        folder.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(str(folder))
        except Exception:
            messagebox.showinfo("Thư mục AI Cấp 2", str(folder), parent=self)

    def _test_remote_notify(self) -> None:
        self._save_all_settings(silent=True)
        ntf = AlertNotifier(
            discord_webhook=self.var_dc_webhook.get().strip(),
            enabled=True,
        )
        def _run() -> None:
            ok, msg = ntf.send_test()
            self.after(0, lambda: (
                messagebox.showinfo("Thông báo điện thoại", msg, parent=self)
                if ok else messagebox.showwarning("Lỗi gửi thông báo", msg, parent=self)
            ))
        threading.Thread(target=_run, daemon=True).start()

    def _on_close(self) -> None:
        try:
            self._save_all_settings(silent=True)
        except Exception:
            pass
        self.on_stop_all()
        try:
            self.adb_ctrl.close_all_shells()
        except Exception:
            pass
        self.destroy()


def show_splash_and_launch() -> None:
    if "--inspect-adb" in sys.argv:
        from dataclasses import asdict
        options = json.loads(CONFIG_PATH.read_text(encoding="utf-8-sig"))
        controller = AdbController(BASE_DIR, options.get("adb_path", ""))
        devices = controller.list_devices(auto_connect_ports=False)
        if len(devices) != 1:
            raise SystemExit(2)
        report = inspect_display(controller, devices[0].serial, TEMPLATES_DIR / "ui")
        (BASE_DIR / "adb-diagnostic.json").write_text(json.dumps(asdict(report), ensure_ascii=False, indent=2), encoding="utf8")
        return
    app = DaoRongStudioV10()
    if "--smoke-test" in sys.argv:
        app.update()
        for key in ("dragons", "settings", "dashboard"):
            app._show_page(key)
            app.update_idletasks()
        app.destroy()
        return
    app.mainloop()


if __name__ == "__main__":
    show_splash_and_launch()
