"""Exercise the Windows worker on a disposable copy. Never start normal bot mode."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").digest()


def exercise(package, live, broken):
    with tempfile.TemporaryDirectory(prefix="DaoRong_tool_update_") as tmp:
        root = Path(tmp)
        src = root / "extracted"
        if broken:
            src.mkdir()
            (src / "DaoRong_tool.exe").write_bytes(b"invalid executable")
            (src / "dragons_db.json").write_bytes(b"invalid catalog")
        else:
            shutil.copytree(package, src)
        exe = live / "DaoRong_tool.exe"
        plan = root / "plan.json"
        with subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE) as parent:
            plan.write_text(json.dumps({"destination": str(exe), "payload": "extracted",
                                        "pid": parent.pid}), encoding="utf-8")
            worker = subprocess.Popen([str(live / "DaoRong_Update.exe"), str(plan), "--verify-only"], cwd=live)
            deadline = time.monotonic() + 30
            while not (root / "ready").exists():
                if worker.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError("Worker failed to signal readiness")
                time.sleep(.1)
            (root / "apply").touch()
            parent.communicate(b"exit\n", timeout=10)
            code = worker.wait(timeout=210)
        assert code == int(broken), (code, broken)
        assert digest(exe) == digest(package / exe.name)
        assert digest(live / "dragons_db.json") == digest(package / "dragons_db.json")
        assert (live / "config.json").read_bytes() == b'{"control_mode":"adb"}'
        assert (live / "profiles/private.json").read_bytes() == b"{}"
        assert (live / "update-error.log").exists() == broken
        assert not (live / ".daorong-update").exists()


if __name__ == "__main__":
    package = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as sandbox:
        live = Path(sandbox) / "Đảo Rồng thử"
        (live / "profiles").mkdir(parents=True)
        (live / "profiles/private.json").write_bytes(b"{}")
        (live / "config.json").write_bytes(b'{"control_mode":"adb"}')
        (live / "DaoRong_tool.exe").write_bytes(b"previous binary")
        shutil.copy2(package / "_internal/UpdateAgent.exe", live / "DaoRong_Update.exe")
        exercise(package, live, False)
        print("Full install and startup passed", flush=True)
        exercise(package, live, True)
        print("Broken executable restored successfully", flush=True)
