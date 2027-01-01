"""
updater.py - Hệ thống Tự Động Cập Nhật (Auto-Updater v9.0) qua GitHub Releases.
- Hỗ trợ cả bản Full Update lẫn bản Patch Update siêu nhẹ (~2-5 MB, chỉ cập nhật exe + dữ liệu,
  giữ nguyên _internal, config.json, profiles/ và toàn bộ templates/ của người dùng).
- Dùng hoàn toàn thư viện chuẩn Python (urllib, zipfile, subprocess).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional, Tuple

CURRENT_VERSION = "17.3.1"

DEFAULT_MANIFEST_URL = "https://github.com/LongDT-05/dragon_tool/releases/latest/download/version.json"


def parse_version(ver: str) -> Tuple[int, ...]:
    """Chuyển chuỗi phiên bản ('9.0', 'v9.1.2') thành tuple số nguyên để so sánh chính xác."""
    clean = (ver or "0").strip().lstrip("vV")
    parts = []
    for p in clean.split("."):
        digits = "".join(ch for ch in p if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts) or (0,)


def is_newer_version(remote_ver: str, local_ver: str = CURRENT_VERSION) -> bool:
    return parse_version(remote_ver) > parse_version(local_ver)


@dataclass
class UpdateInfo:
    has_update: bool
    current_version: str
    latest_version: str = ""
    download_url: str = ""
    notes: str = ""
    is_patch: bool = False
    error: str = ""
    sha256: str = ""


def check_for_update(manifest_url: str, timeout: float = 8.0) -> UpdateInfo:
    """Tải file version.json từ GitHub Releases để kiểm tra có bản mới hay không."""
    url = (manifest_url or DEFAULT_MANIFEST_URL).strip()
    if not url:
        return UpdateInfo(
            has_update=False,
            current_version=CURRENT_VERSION,
            error="Chưa cấu hình link file version.json.",
        )

    try:
        import time as _t
        sep = "&" if "?" in url else "?"
        bust_url = f"{url}{sep}t={int(_t.time())}"
        req = urllib.request.Request(
            bust_url,
            headers={
                "User-Agent": f"DaoRong_tool/{CURRENT_VERSION}",
                "Cache-Control": "no-cache",
                "Pragma": "no-cache",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8-sig")
        data = json.loads(raw)
        latest = str(data.get("version", "")).strip()
        dl_url = str(data.get("download_url", "")).strip()
        digest = str(data.get("sha256", "")).strip().lower()
        if is_newer_version(latest, CURRENT_VERSION):
            if not dl_url.startswith("https://") or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
                raise ValueError("Bản cập nhật thiếu liên kết HTTPS hoặc mã SHA-256 hợp lệ.")
        notes = str(data.get("notes", "")).strip()
        is_patch = bool(data.get("patch", False))
        if not latest or not dl_url:
            return UpdateInfo(
                has_update=False,
                current_version=CURRENT_VERSION,
                error="File version.json thiếu trường 'version' hoặc 'download_url'.",
            )
        return UpdateInfo(
            has_update=is_newer_version(latest, CURRENT_VERSION),
            current_version=CURRENT_VERSION,
            latest_version=latest,
            download_url=dl_url,
            sha256=digest,
            notes=notes,
            is_patch=is_patch,
        )
    except Exception as exc:
        return UpdateInfo(
            has_update=False,
            current_version=CURRENT_VERSION,
            error=f"Không kiểm tra được cập nhật: {exc}",
        )


def download_and_prepare_update(
    download_url: str,
    app_dir: Path,
    progress_cb: Optional[Callable[[float, str], None]] = None,
    *, expected_sha256: str = "",
) -> Path:
    """
    Tải gói cập nhật (Full hoặc Patch siêu nhẹ), giải nén, kiểm tra tính toàn vẹn
    và tạo kế hoạch cập nhật (tuyệt đối KHÔNG đụng config.json, profiles/ & templates rồng).
    """
    tmp_root = Path(tempfile.mkdtemp(prefix="DaoRong_tool_update_"))
    try:
        return _stage_update(tmp_root, download_url, app_dir, progress_cb, expected_sha256)
    except Exception:
        shutil.rmtree(tmp_root, ignore_errors=True)
        raise


def _stage_update(
    tmp_root: Path,
    download_url: str,
    app_dir: Path,
    progress_cb: Optional[Callable[[float, str], None]],
    expected_sha256: str,
) -> Path:
    zip_file = tmp_root / "update.zip"
    extract_dir = tmp_root / "extracted"

    if progress_cb:
        progress_cb(0.05, "Đang kết nối máy chủ tải bản cập nhật...")

    req = urllib.request.Request(
        download_url, headers={"User-Agent": f"DaoRong_tool/{CURRENT_VERSION}"}
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        total = int(resp.headers.get("Content-Length") or 0)
        checksum = hashlib.sha256()
        downloaded = 0
        chunk_size = 64 * 1024
        with open(zip_file, "wb") as out:
            while True:
                chunk = resp.read(chunk_size)
                if not chunk:
                    break
                checksum.update(chunk)
                out.write(chunk)
                downloaded += len(chunk)
                if progress_cb and total > 0:
                    ratio = min(0.85, 0.05 + 0.80 * (downloaded / total))
                    mb_done = downloaded / (1024 * 1024)
                    mb_all = total / (1024 * 1024)
                    progress_cb(ratio, f"Đang tải... {mb_done:.1f} / {mb_all:.1f} MB")

    if expected_sha256 and checksum.hexdigest() != expected_sha256.lower():
        raise ValueError("Gói cập nhật không khớp SHA-256. Đã hủy cài đặt.")

    if progress_cb:
        progress_cb(0.90, "Đang giải nén và kiểm tra gói cập nhật...")

    extract_dir.mkdir()

    with zipfile.ZipFile(zip_file, "r") as zf:
        for member in zf.namelist():
            if not (extract_dir / member).resolve().is_relative_to(extract_dir.resolve()):
                raise ValueError("Đường dẫn trong gói cập nhật không hợp lệ.")
        zf.extractall(extract_dir)

    exe_matches = list(extract_dir.rglob("DaoRong_tool.exe"))
    if len(exe_matches) != 1:
        raise RuntimeError("Gói cập nhật không hợp lệ (không tìm thấy DaoRong_tool.exe bên trong).")
    src_app_dir = exe_matches[0].parent

    plan = tmp_root / "plan.json"
    plan.write_text(json.dumps({
        "destination": str(app_dir.resolve() / "DaoRong_tool.exe"),
        "payload": str(src_app_dir.relative_to(tmp_root)),
        "pid": os.getpid(),
    }, ensure_ascii=False), encoding="utf-8")
    if progress_cb:
        progress_cb(1.0, "Sẵn sàng áp dụng bản cập nhật!")
    return plan


def launch_updater_and_exit(plan: Path) -> None:
    """Wait for the independent worker to start before closing the UI."""
    if not getattr(sys, "frozen", False):
        raise OSError("Hãy dùng bản EXE để cập nhật tự động.")
    app = Path(sys.executable).resolve().parent
    if (app / ".daorong-update").exists():
        raise OSError("Còn bản sao lưu từ lần cập nhật trước. Xem update-error.log trước khi tiếp tục.")
    agent = app / "DaoRong_Update.exe"
    if agent.resolve() != agent:
        raise OSError("Đường dẫn cập nhật không hợp lệ.")
    shutil.copy2(app / "_internal/UpdateAgent.exe", agent)
    worker = subprocess.Popen([str(agent), str(plan)], cwd=app,
                              env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1"))
    deadline = time.monotonic() + 30
    while not (plan.parent / "ready").exists():
        if worker.poll() is not None or time.monotonic() > deadline:
            raise OSError("Trình cập nhật không khởi động được. Ứng dụng vẫn đang chạy.")
        time.sleep(.1)
    (plan.parent / "apply").touch()
    os._exit(0)
