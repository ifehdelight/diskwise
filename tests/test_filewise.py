"""Tests for Filewise size reporting and scan totals.

Run from the project root:  python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import io
import json
import sys
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

import os

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cleaner  # noqa: E402
from safety import check_path  # noqa: E402
from scanner import measure, scan  # noqa: E402


def write_file(path: Path, size: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)


class MeasureTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = TemporaryDirectory()
        self.root = Path(self._tmp.name)
        write_file(self.root / "a.txt", 100)
        write_file(self.root / "sub" / "big.bin", 300)
        write_file(self.root / "sub" / "small.bin", 50)
        write_file(self.root / "sub" / "deep" / "x.bin", 200)
        # Protected-from-deletion dirs still count toward an honest total.
        write_file(self.root / ".git" / "config", 40)
        try:
            (self.root / "linkdir").symlink_to(self.root / "sub")
            (self.root / "linkfile").symlink_to(self.root / "a.txt")
        except OSError as exc:  # pragma: no cover - exotic filesystems
            self.skipTest(f"symlinks unavailable: {exc}")
        self.linkfile_size = (self.root / "linkfile").lstat().st_size

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_total_counts_everything_under_root(self) -> None:
        report = measure(self.root)
        expected = 100 + 300 + 50 + 200 + 40 + self.linkfile_size
        self.assertEqual(report.total_bytes, expected)
        self.assertEqual(report.file_count, 6)

    def test_symlinked_dir_is_not_double_counted(self) -> None:
        report = measure(self.root)
        # Without symlink pruning, sub/'s 550 bytes would be counted twice.
        self.assertLess(report.total_bytes, 100 + 550 + 200 + 40 + 100)

    def test_dir_count_excludes_root_and_symlink_dirs(self) -> None:
        report = measure(self.root)
        self.assertEqual(report.dir_count, 3)  # sub, sub/deep, .git

    def test_subfolder_totals(self) -> None:
        report = measure(self.root)
        by_name = {sub.name: sub for sub in report.subfolders}
        self.assertEqual(by_name["sub"].size, 550)
        self.assertEqual(by_name["sub"].file_count, 3)
        self.assertEqual(by_name[".git"].size, 40)
        self.assertEqual(by_name["."].size, 100 + self.linkfile_size)
        # Sorted largest-first.
        sizes = [sub.size for sub in report.subfolders]
        self.assertEqual(sizes, sorted(sizes, reverse=True))

    def test_largest_files_ordered_by_size(self) -> None:
        report = measure(self.root, top=2)
        self.assertEqual([e.size for e in report.largest], [300, 200])
        self.assertEqual(report.largest[0].path.name, "big.bin")

    def test_top_zero_lists_no_files(self) -> None:
        self.assertEqual(measure(self.root, top=0).largest, [])

    def test_single_file_root(self) -> None:
        report = measure(self.root / "a.txt")
        self.assertEqual(report.total_bytes, 100)
        self.assertEqual(report.file_count, 1)
        self.assertEqual(report.largest[0].path, self.root.resolve() / "a.txt")

    def test_missing_root_reports_error(self) -> None:
        report = measure(self.root / "does-not-exist")
        self.assertEqual(report.total_bytes, 0)
        self.assertEqual(len(report.errors), 1)


class ScanTotalsTests(unittest.TestCase):
    def test_scanned_totals_exclude_protected_dirs(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root / "keep.txt", 100)
            write_file(root / "node_modules" / "big.bin", 999)
            result = scan(root)
            self.assertEqual(result.scanned_bytes, 100)
            self.assertEqual(result.scanned_files, 1)


class SizeCommandTests(unittest.TestCase):
    def run_main(self, argv: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cleaner.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_size_json(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root / "sub" / "big.bin", 300)
            write_file(root / "a.txt", 100)
            code, out, _ = self.run_main(["size", str(root), "--json"])
            self.assertEqual(code, 0)
            payload = json.loads(out)
            self.assertEqual(payload["total_bytes"], 400)
            self.assertEqual(payload["file_count"], 2)
            self.assertEqual(payload["largest_files"][0]["size"], 300)
            self.assertEqual(payload["subfolders"][0]["name"], "sub")

    def test_size_text_mentions_total(self) -> None:
        with TemporaryDirectory() as tmp:
            write_file(Path(tmp) / "a.txt", 2048)
            code, out, _ = self.run_main(["size", tmp])
            self.assertEqual(code, 0)
            self.assertIn("Total size: 2.0KB (2,048 bytes)", out)
            self.assertIn("By subfolder:", out)

    def test_size_missing_path_returns_2(self) -> None:
        code, _, err = self.run_main(["size", "/definitely/not/here"])
        self.assertEqual(code, 2)
        self.assertIn("does not exist", err)

    def test_size_single_file_positional(self) -> None:
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / "a.txt"
            write_file(target, 512)
            code, out, _ = self.run_main(["size", str(target)])
            self.assertEqual(code, 0)
            self.assertIn("512 bytes", out)


class PortabilityTests(unittest.TestCase):
    """Case-insensitive filesystems (Windows/macOS) and stream encoding."""

    def test_uppercase_protected_names_and_suffixes(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertFalse(check_path(root / "FILE.PY", root=root).safe)
            self.assertFalse(check_path(root / "Photo.JPG", root=root).safe)
            self.assertFalse(check_path(root / "License", root=root).safe)
            self.assertFalse(
                check_path(root / "Node_Modules" / "inner.bin", root=root).safe
            )

    def test_uppercase_cache_dir_is_still_a_cache(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertTrue(
                check_path(root / ".CACHE" / "data.bin", root=root).safe
            )
            self.assertTrue(check_path(root / "keep.bin", root=root).safe)

    def test_scanner_classifies_uppercase_pyc(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root / "DATA.PYC", 10)
            result = scan(root)
            self.assertEqual(result.scanned_files, 1)
            self.assertEqual(len(result.candidates.get("python-cache", [])), 1)

    def test_check_path_accepts_unresolved_root_spelling(self) -> None:
        # Regression: on macOS the temp dir is under /var (a symlink to
        # /private/var). Passing the unresolved root must not make the
        # ancestor walk climb past it and veto everything as symlinked.
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            real = root / "real"
            real.mkdir()
            try:
                alias = root / "alias"
                alias.symlink_to(real, target_is_directory=True)
            except OSError as exc:  # pragma: no cover - exotic filesystems
                self.skipTest(f"symlinks unavailable: {exc}")
            self.assertTrue(check_path(alias / "data.bin", root=alias).safe)

    def test_configure_output_streams_reconfigures_real_streams(self) -> None:
        from unittest.mock import patch

        class FakeStream:
            def __init__(self) -> None:
                self.calls: list[dict] = []

            def reconfigure(self, **kwargs) -> None:
                self.calls.append(kwargs)

        out, err = FakeStream(), FakeStream()
        with patch.object(sys, "stdout", out), patch.object(sys, "stderr", err):
            cleaner.configure_output_streams()
        self.assertEqual(out.calls, [{"encoding": "utf-8", "errors": "replace"}])
        self.assertEqual(err.calls, [{"encoding": "utf-8", "errors": "replace"}])

    def test_configure_output_streams_tolerates_plain_streams(self) -> None:
        from unittest.mock import patch

        with patch.object(sys, "stdout", io.StringIO()), patch.object(
            sys, "stderr", io.StringIO()
        ):
            cleaner.configure_output_streams()  # must not raise


class VersionTests(unittest.TestCase):
    def test_version_flag(self) -> None:
        out = io.StringIO()
        with redirect_stdout(out), self.assertRaises(SystemExit) as ctx:
            cleaner.main(["--version"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertEqual(out.getvalue().strip(), f"filewise {cleaner.__version__}")


    def test_scanner_collects_empty_folders(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            empty = root / "completely" / "empty"
            empty.mkdir(parents=True)
            # Make it old enough
            old = time.time() - 8 * 86400
            os.utime(empty, (old, old))
            non_empty = root / "not" / "empty"
            non_empty.mkdir(parents=True)
            write_file(non_empty / "file.txt", 10)
            result = scan(root)
            rel = {d.relative_to(root) for d in result.empty_dirs}
            self.assertIn(Path("completely") / "empty", rel)
            self.assertNotIn(Path("not") / "empty", rel)

    def test_scanner_ignores_recent_empty_folders(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            recent = root / "recent_empty"
            recent.mkdir()
            result = scan(root)
            rel = {d.relative_to(root) for d in result.empty_dirs}
            self.assertNotIn(Path("recent_empty"), rel)


if __name__ == "__main__":
    unittest.main()
