"""Isolated Windows update worker. Only packaged assets may be replaced."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import tempfile

EXE = "DaoRong_tool.exe"
ASSETS = ("app_icon.ico", "app_icon.png", "dragons_db.json")


def _payload(source: Path):
    if not (source / EXE).is_file():
        raise FileNotFoundError(EXE)
    if (source / "_internal").is_dir():
        if not (source / "_internal/UpdateAgent.exe").is_file():
            raise ValueError("Thiếu trình khôi phục trong gói cập nhật đầy đủ.")
        yield Path("_internal")
    for name in ASSETS:
        if (source / name).is_file():
            yield Path(name)
    for folder in ("templates/ui", "models"):
        for item in (source / folder).rglob("*"):
            if item.is_file():
                yield item.relative_to(source)
    yield Path(EXE)


def _env():
    return dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")


def check_startup(app: Path):
    subprocess.run([str(app / EXE), "--smoke-test"], cwd=app, env=_env(),
                   check=True, timeout=90)


def restart(app: Path):
    subprocess.Popen([str(app / EXE)], cwd=app, env=_env())


def install(app: Path, source: Path, *, check=check_startup, launch=restart):
    """Stage on the destination volume and reverse completed renames on failure."""
    app = app.resolve()
    if not (app / EXE).is_file():
        raise FileNotFoundError(app / EXE)
    work = app / ".daorong-update"
    if work.resolve() != work:
        raise ValueError("Invalid update directory")
    work.mkdir()  # Exclusive. Never overwrite an interrupted transaction.
    fresh, backup = work / "new", work / "old"
    undo = []
    try:
        paths = list(_payload(source))
        for rel in paths:
            src, dest = source / rel, fresh / rel
            if (app / rel).resolve() != app / rel or not src.resolve().is_relative_to(source.resolve()):
                raise ValueError(f"Invalid asset path: {rel}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            if src.is_dir():
                shutil.copytree(src, dest)
            else:
                shutil.copy2(src, dest)
        for rel in paths:
            live, saved = app / rel, backup / rel
            if live.exists():
                saved.parent.mkdir(parents=True, exist_ok=True)
                live.rename(saved)
                undo.append((saved, live))
            live.parent.mkdir(parents=True, exist_ok=True)
            (fresh / rel).rename(live)
            undo.append((live, fresh / rel))
        check(app)
        if (app / "update-error.log").is_file():
            (app / "update-error.log").replace(app / "update-error.previous.log")
        launch(app)
    except Exception as error:
        failures = []
        for current, original in reversed(undo):
            try:
                current.rename(original)
            except OSError as exc:
                failures.append(str(exc))
        if failures:
            raise RuntimeError(f"Khôi phục chưa hoàn tất. Giữ lại {backup}. {failures}") from error
        shutil.rmtree(work, ignore_errors=True)
        raise
    shutil.rmtree(work, ignore_errors=True)


def run(plan: Path, *, verify_only=False):
    root = plan.resolve().parent
    app = Path(sys.executable).resolve().parent
    if root.parent != Path(tempfile.gettempdir()).resolve():
        raise ValueError("Invalid staging location")
    if not root.name.startswith("DaoRong_tool_update_") or plan.name != "plan.json":
        raise ValueError("Invalid update plan")
    data = json.loads(plan.read_text(encoding="utf-8"))
    source = (root / data["payload"]).resolve()
    if Path(data["destination"]).resolve() != app / EXE or not source.is_relative_to(root / "extracted"):
        raise ValueError("Invalid update destination")
    # The parent waits for an acknowledgement before leaving the running app.
    (root / "ready").touch()
    for _ in range(300):
        if (root / "apply").is_file():
            break
        time.sleep(.1)
    else:
        return
    try:
        import ctypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = ctypes.c_void_p
        handle = kernel.OpenProcess(0x00100000, False, data["pid"])
        if handle:
            try:
                if kernel.WaitForSingleObject(ctypes.c_void_p(handle), 30000) != 0:
                    raise TimeoutError("Ứng dụng cũ chưa đóng.")
            finally:
                kernel.CloseHandle(ctypes.c_void_p(handle))
        elif ctypes.get_last_error() != 87:  # An exited PID is no longer valid.
            raise ctypes.WinError(ctypes.get_last_error())
        install(app, source, launch=check_startup if verify_only else restart)
    except Exception as exc:
        (app / "update-error.log").write_text(str(exc), encoding="utf-8")
        if not verify_only and not (app / ".daorong-update").exists():
            restart(app)
        return 1
    finally:
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(run(Path(sys.argv[1]), verify_only="--verify-only" in sys.argv[2:]))
