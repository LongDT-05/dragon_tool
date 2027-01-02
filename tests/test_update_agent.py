from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from update_agent import EXE, install


class RollbackTests(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.app = Path(sandbox.name) / "Bản đang dùng"
        self.source = Path(sandbox.name) / "Gói mới"
        for base, value in ((self.app, b"old"), (self.source, b"new")):
            for name in (EXE, "_internal/UpdateAgent.exe", "templates/ui/ok.png",
                         "models/model.onnx", "dragons_db.json", "config.json",
                         "profiles/main.json", "templates/parents/one.png",
                         "templates/protect_dust/rare.png", "pair_stats.json"):
                f = base / name
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(value)
        (self.source / "templates/ui/extra.png").touch()
        self.before = self.contents()

    def contents(self):
        return {p.relative_to(self.app).as_posix(): p.read_bytes()
                for p in self.app.rglob("*") if p.is_file()}

    def test_full_update_preserves_personal_files(self):
        check, launch = Mock(), Mock()
        install(self.app, self.source, check=check, launch=launch)
        check.assert_called_once_with(self.app.resolve())
        launch.assert_called_once_with(self.app.resolve())
        after = self.contents()
        for name, value in self.before.items():
            managed = name in (EXE, "_internal/UpdateAgent.exe", "templates/ui/ok.png",
                               "models/model.onnx", "dragons_db.json")
            self.assertEqual(after[name], b"new" if managed else value, name)
        self.assertIn("templates/ui/extra.png", after)

    def test_patch_keeps_runtime(self):
        patch_dir = self.source / "patch"
        patch_dir.mkdir()
        (patch_dir / EXE).write_bytes(b"patch")
        install(self.app, patch_dir, check=Mock(), launch=Mock())
        self.assertEqual(self.contents(), {**self.before, EXE: b"patch"})

    def test_startup_and_launch_errors_restore_every_old_file(self):
        for failure in ("check", "launch"):
            check, launch = Mock(), Mock()
            (check if failure == "check" else launch).side_effect = OSError("startup failed")
            with self.subTest(failure=failure), self.assertRaisesRegex(OSError, "startup failed"):
                install(self.app, self.source, check=check, launch=launch)
            self.assertEqual(self.contents(), self.before)
            if failure == "check":
                launch.assert_not_called()

    def test_locked_exe_rolls_back_earlier_replacements(self):
        original = Path.rename
        def rename(path, target):
            if path == self.app.resolve() / EXE:
                raise PermissionError("locked")
            return original(path, target)
        with patch.object(Path, "rename", rename), self.assertRaises(PermissionError):
            install(self.app, self.source, check=Mock(), launch=Mock())
        self.assertEqual(self.contents(), self.before)

    def test_unfinished_transaction_is_not_overwritten(self):
        old = self.app / ".daorong-update/old"
        old.mkdir(parents=True)
        (old / EXE).write_bytes(b"recovery")
        with self.assertRaises(FileExistsError):
            install(self.app, self.source, check=Mock(), launch=Mock())
        self.assertEqual((old / EXE).read_bytes(), b"recovery")

    def test_incomplete_runtime_rejected_before_replacement(self):
        (self.source / "_internal/UpdateAgent.exe").unlink()
        with self.assertRaises(ValueError):
            install(self.app, self.source, check=Mock(), launch=Mock())
        self.assertEqual(self.contents(), self.before)
