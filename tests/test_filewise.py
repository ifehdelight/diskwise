"""Tests for Diskwise size reporting and scan totals.

Run from the project root:  python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import cleaner  # noqa: E402
from folders import known_folders, resolve_path_arg  # noqa: E402
from safety import check_path  # noqa: E402
from scanner import find_duplicates, measure, scan, search_files, top_files  # noqa: E402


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
        self.assertEqual(out.getvalue().strip(), f"diskwise {cleaner.__version__}")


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
            # scan() resolves the root internally; compare against the
            # resolved spelling (macOS /var vs /private/var, Windows
            # 8.3 short names vs long names).
            resolved_root = root.resolve()
            rel = {d.relative_to(resolved_root) for d in result.empty_dirs}
            self.assertIn(Path("completely") / "empty", rel)
            self.assertNotIn(Path("not") / "empty", rel)

    def test_scanner_ignores_recent_empty_folders(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            recent = root / "recent_empty"
            recent.mkdir()
            result = scan(root)
            rel = {d.relative_to(root.resolve()) for d in result.empty_dirs}
            self.assertNotIn(Path("recent_empty"), rel)


class LauncherTests(unittest.TestCase):
    """The repo-root `diskwise` launcher must work from any directory."""

    def run_launcher(self, *args: str, direct: bool = False) -> subprocess.CompletedProcess:
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        argv = [str(ROOT / "diskwise"), *args] if direct else [sys.executable, str(ROOT / "diskwise"), *args]
        return subprocess.run(
            argv, cwd=str(ROOT.parent), capture_output=True, text=True, env=env, timeout=60
        )

    def test_launcher_version_from_other_cwd(self) -> None:
        result = self.run_launcher("--version")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(cleaner.__version__, result.stdout)

    @unittest.skipUnless(os.name == "posix", "direct exec needs a POSIX shell/shebang")
    def test_launcher_direct_execution(self) -> None:
        self.assertTrue(os.access(ROOT / "diskwise", os.X_OK), "launcher must be executable")
        result = self.run_launcher("--version", direct=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(cleaner.__version__, result.stdout)

    def test_launcher_size_command(self) -> None:
        with TemporaryDirectory() as tmp:
            write_file(Path(tmp) / "a.bin", 2048)
            result = self.run_launcher("size", tmp, "--json")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["total_bytes"], 2048)


class ParseSizeArgTests(unittest.TestCase):
    def test_units(self) -> None:
        self.assertEqual(cleaner.parse_size_arg("512"), 512)
        self.assertEqual(cleaner.parse_size_arg("512B"), 512)
        self.assertEqual(cleaner.parse_size_arg("10KB"), 10 * 1024)
        self.assertEqual(cleaner.parse_size_arg("10kb"), 10 * 1024)
        self.assertEqual(cleaner.parse_size_arg("1.5MB"), int(1.5 * 1024**2))
        self.assertEqual(cleaner.parse_size_arg("2GB"), 2 * 1024**3)

    def test_invalid(self) -> None:
        with self.assertRaises(Exception):
            cleaner.parse_size_arg("lots")

    def test_cli_human_min_size(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root / "big" / "f.bin", 5000)
            write_file(root / "tiny" / "f.bin", 10)
            out = io.StringIO()
            with redirect_stdout(out):
                code = cleaner.main(["size", str(root), "--min-size", "1KB"])
            self.assertEqual(code, 0)
            self.assertIn("big/", out.getvalue())
            # Min-size filters the subfolder breakdown (largest-files list
            # still shows every large file regardless).
            self.assertNotIn("tiny/  (", out.getvalue())


class MeasureEmptyDirTests(unittest.TestCase):
    def test_empty_subfolders_not_in_breakdown(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "empty_sub").mkdir()
            write_file(root / "full" / "f.bin", 10)
            report = measure(root)
            names = {s.name for s in report.subfolders}
            self.assertNotIn("empty_sub", names)
            self.assertIn("full", names)


class EmptyDirCleanTests(unittest.TestCase):
    def _prepare(self, root: Path) -> tuple[list[dict], list[Path]]:
        write_file(root / ".cache" / "a.bin", 10)
        empty = root / "stale_empty"
        empty.mkdir(parents=True)
        old = time.time() - 8 * 86400
        os.utime(empty, (old, old))
        result = scan(root.resolve())
        return cleaner.candidate_records(result, root.resolve()), result.empty_dirs

    def test_delete_files_removes_empty_dirs_and_logs(self) -> None:
        from unittest.mock import patch

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            files, empty_dirs = self._prepare(root)
            resolved = root.resolve()
            log_path = root / "delete.log"
            with patch.object(cleaner, "DELETE_LOG", log_path):
                deleted, failed, freed, removed, dirs_failed = cleaner.delete_files(
                    files, resolved, empty_dirs
                )
            self.assertEqual((deleted, failed, removed, dirs_failed), (1, 0, 1, 0))
            self.assertFalse((root / ".cache" / "a.bin").exists())
            self.assertFalse((root / "stale_empty").exists())
            log_text = log_path.read_text(encoding="utf-8")
            # Native separators: backslash on Windows, slash elsewhere.
            self.assertIn(f"DELETE {Path('.cache') / 'a.bin'}", log_text)
            self.assertIn("RMDIR stale_empty", log_text)

    def test_refilled_empty_dir_is_left_alone(self) -> None:
        from unittest.mock import patch

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            files, empty_dirs = self._prepare(root)
            # Something new lands in the folder after the scan.
            write_file(root / "stale_empty" / "surprise.txt", 5)
            with patch.object(cleaner, "DELETE_LOG", root / "delete.log"):
                _, _, _, removed, dirs_failed = cleaner.delete_files(
                    files, root.resolve(), empty_dirs
                )
            self.assertEqual(removed, 0)
            self.assertEqual(dirs_failed, 1)
            self.assertTrue((root / "stale_empty" / "surprise.txt").exists())


class ByExtensionTests(unittest.TestCase):
    def test_extension_aggregation_and_sorting(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root / "a.bin", 100)
            write_file(root / "sub" / "b.BIN", 50)  # case-insensitive ext
            write_file(root / "c.txt", 500)
            write_file(root / "noext", 25)
            report = measure(root)
            by_ext = {e.extension: e for e in report.by_extension}
            self.assertEqual(by_ext[".bin"].size, 150)
            self.assertEqual(by_ext[".bin"].file_count, 2)
            self.assertEqual(by_ext[".txt"].size, 500)
            self.assertEqual(by_ext["(no extension)"].size, 25)
            sizes = [e.size for e in report.by_extension]
            self.assertEqual(sizes, sorted(sizes, reverse=True))

    def test_min_size_filters_extensions(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root / "big.bin", 1000)
            write_file(root / "small.txt", 10)
            report = measure(root, min_size=100)
            exts = {e.extension for e in report.by_extension}
            self.assertEqual(exts, {".bin"})

    def test_size_json_includes_by_extension(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root / "a.bin", 100)
            out = io.StringIO()
            with redirect_stdout(out):
                cleaner.main(["size", str(root), "--json"])
            payload = json.loads(out.getvalue())
            self.assertEqual(payload["by_extension"][0]["extension"], ".bin")
            self.assertEqual(payload["by_extension"][0]["size"], 100)


class ReviewSortTests(unittest.TestCase):
    def _tree(self, root: Path) -> None:
        now = time.time()
        write_file(root / "old_small.bin", 150)
        write_file(root / "mid.bin", 400)
        write_file(root / "new_big.bin", 900)
        os.utime(root / "old_small.bin", (now - 30000, now - 30000))
        os.utime(root / "mid.bin", (now - 20000, now - 20000))
        os.utime(root / "new_big.bin", (now - 10000, now - 10000))

    def test_age_sort_is_default(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._tree(root)
            result = scan(root, large_min_bytes=100)
            self.assertEqual(
                [e.size for e in result.reviewed_files], [150, 400, 900]
            )

    def test_size_sort(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._tree(root)
            result = scan(root, large_min_bytes=100, review_sort="size")
            self.assertEqual(
                [e.size for e in result.reviewed_files], [900, 400, 150]
            )

    def test_invalid_sort_rejected(self) -> None:
        with TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                scan(Path(tmp), review_sort="bogus")

    def test_cli_rejects_invalid_sort(self) -> None:
        with self.assertRaises(SystemExit) as ctx:
            cleaner.main(["scan", "--sort", "bogus"])
        self.assertEqual(ctx.exception.code, 2)


class ProgressTests(unittest.TestCase):
    def test_scan_progress_callback(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for i in range(5):
                write_file(root / f"f{i}.bin", 10)
            calls: list[int] = []
            scan(root, progress=calls.append, progress_interval=2)
            self.assertEqual(calls, [2, 4])

    def test_measure_progress_callback(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for i in range(5):
                write_file(root / f"f{i}.bin", 10)
            calls: list[int] = []
            measure(root, progress=calls.append, progress_interval=2)
            self.assertEqual(calls, [2, 4])

    def test_reporter_disabled_when_stderr_not_tty(self) -> None:
        from unittest.mock import patch

        with patch.object(sys, "stderr", io.StringIO()):
            self.assertIsNone(cleaner.progress_reporter())

    def test_reporter_writes_to_tty_stderr(self) -> None:
        from unittest.mock import patch

        class FakeTTY(io.StringIO):
            def isatty(self) -> bool:
                return True

        fake = FakeTTY()
        with patch.object(sys, "stderr", fake):
            reporter = cleaner.progress_reporter()
            self.assertIsNotNone(reporter)
            reporter(1234)
            cleaner.finish_progress(reporter)
        self.assertIn("Scanned 1,234 files...", fake.getvalue())


class DuplicateTests(unittest.TestCase):
    def test_finds_content_duplicates(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.bin").write_bytes(b"A" * 2048)
            (root / "sub").mkdir()
            (root / "sub" / "copy.bin").write_bytes(b"A" * 2048)
            (root / "different.bin").write_bytes(b"B" * 2048)
            (root / "unique.bin").write_bytes(b"C" * 3000)
            report = find_duplicates(root, min_size=100)
            self.assertEqual(len(report.groups), 1)
            group = report.groups[0]
            self.assertEqual(group.size, 2048)
            self.assertEqual(len(group.files), 2)
            self.assertEqual(group.wasted, 2048)
            self.assertEqual(report.wasted_bytes, 2048)
            # Only same-size collisions get hashed (3 of 4 files).
            self.assertEqual(report.hashed_files, 3)

    def test_min_size_excludes_small_duplicates(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.bin").write_bytes(b"A" * 50)
            (root / "b.bin").write_bytes(b"A" * 50)
            report = find_duplicates(root, min_size=100)
            self.assertEqual(report.groups, [])

    def test_three_copies_waste_two(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("a.bin", "b.bin", "c.bin"):
                (root / name).write_bytes(b"Z" * 1000)
            report = find_duplicates(root, min_size=100)
            self.assertEqual(len(report.groups), 1)
            self.assertEqual(report.groups[0].wasted, 2000)

    def test_cli_json_and_missing_path(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.bin").write_bytes(b"A" * 2048)
            (root / "b.bin").write_bytes(b"A" * 2048)
            out = io.StringIO()
            with redirect_stdout(out):
                code = cleaner.main(
                    ["dupes", str(root), "--min-size", "100", "--json"]
                )
            self.assertEqual(code, 0)
            payload = json.loads(out.getvalue())
            self.assertEqual(payload["group_count"], 1)
            self.assertEqual(payload["wasted_bytes"], 2048)

            err = io.StringIO()
            with redirect_stderr(err):
                code = cleaner.main(["dupes", "/definitely/not/here"])
            self.assertEqual(code, 2)


class KnownFoldersTests(unittest.TestCase):
    def test_desktop_platform_defaults(self) -> None:
        with TemporaryDirectory() as tmp:
            home = Path(tmp)
            folders = known_folders(home)
            self.assertEqual(folders["downloads"], home / "Downloads")
            self.assertEqual(folders["videos"], home / "Videos")
            self.assertEqual(folders["home"], home)

    def test_shared_storage_preferred_when_present(self) -> None:
        with TemporaryDirectory() as tmp:
            home = Path(tmp)
            shared = home / "storage" / "shared"
            (shared / "Download").mkdir(parents=True)
            folders = known_folders(home)
            self.assertEqual(folders["downloads"], shared / "Download")
            self.assertEqual(folders["download"], shared / "Download")
            self.assertEqual(folders["movies"], shared / "Movies")
            self.assertEqual(folders["dcim"], shared / "DCIM")

    def test_resolve_alias_is_case_insensitive(self) -> None:
        with TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / "storage" / "shared").mkdir(parents=True)
            expected = home / "storage" / "shared" / "Download"
            for alias in ("downloads", "Downloads", "DOWNLOAD", "Download"):
                self.assertEqual(resolve_path_arg(alias, home=home), expected)

    def test_resolve_literal_paths_unchanged(self) -> None:
        with TemporaryDirectory() as tmp:
            home = Path(tmp)
            self.assertEqual(
                resolve_path_arg("some/relative/path", home=home),
                Path("some/relative/path"),
            )
            self.assertEqual(
                resolve_path_arg("./downloads", home=home), Path("./downloads")
            )

    def test_cli_folders_json(self) -> None:
        out = io.StringIO()
        with redirect_stdout(out):
            code = cleaner.main(["folders", "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertIn("downloads", payload)
        self.assertIn("path", payload["downloads"])
        self.assertIn("exists", payload["downloads"])

    def test_cli_size_accepts_downloads_alias(self) -> None:
        target = resolve_path_arg("downloads")
        if not target.exists():
            self.skipTest("no Downloads folder on this machine")
        out = io.StringIO()
        with redirect_stdout(out):
            code = cleaner.main(["size", "downloads", "--top", "0"])
        self.assertEqual(code, 0)
        self.assertIn("Total size:", out.getvalue())


class TopFilesTests(unittest.TestCase):
    def test_by_size_limit_and_min_size(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root / "small.bin", 10)
            write_file(root / "big.mkv", 900)
            write_file(root / "mid.bin", 400)
            report = top_files(root, by="size", limit=2)
            self.assertEqual([e.path.name for e in report.entries], ["big.mkv", "mid.bin"])
            report = top_files(root, by="size", limit=10, min_size=500)
            self.assertEqual([e.path.name for e in report.entries], ["big.mkv"])

    def test_by_age_oldest_access_first(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            now = time.time()
            write_file(root / "recent.bin", 100)
            write_file(root / "old.bin", 100)
            write_file(root / "mid.bin", 100)
            os.utime(root / "recent.bin", (now - 1000, now - 1000))
            os.utime(root / "old.bin", (now - 90000, now - 90000))
            os.utime(root / "mid.bin", (now - 50000, now - 50000))
            report = top_files(root, by="age", limit=10)
            self.assertEqual(
                [e.path.name for e in report.entries],
                ["old.bin", "mid.bin", "recent.bin"],
            )

    def test_hard_protections_still_apply_in_explicit_mode(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root / "movie.mkv", 900)  # suffix-protected normally
            write_file(root / ".env", 999)
            write_file(root / "LICENSE", 998)
            write_file(root / ".git" / "big.bin", 997)
            report = top_files(root, by="size", limit=10)
            names = [e.path.name for e in report.entries]
            self.assertEqual(names, ["movie.mkv"])

    def test_explicit_check_path_suffix_bypass_only(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            movie = root / "movie.mkv"
            self.assertFalse(check_path(movie, root=root).safe)
            self.assertTrue(check_path(movie, root=root, explicit=True).safe)
            self.assertFalse(check_path(root / ".env", root=root, explicit=True).safe)

    def test_cli_top_apply_deletes_only_listed(self) -> None:
        from unittest.mock import patch

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root / "big.bin", 900)
            write_file(root / "small.bin", 10)
            log_path = root / "top.log"
            with patch.object(cleaner, "DELETE_LOG", log_path), patch(
                "builtins.input", return_value="delete"
            ):
                out = io.StringIO()
                with redirect_stdout(out):
                    code = cleaner.main(
                        ["top", str(root), "--by", "size", "--limit", "1", "--apply"]
                    )
            self.assertEqual(code, 0)
            self.assertFalse((root / "big.bin").exists())
            self.assertTrue((root / "small.bin").exists())

    def test_cli_top_json_and_apply_conflict(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root / "a.bin", 100)
            out = io.StringIO()
            with redirect_stdout(out):
                cleaner.main(["top", str(root), "--json"])
            payload = json.loads(out.getvalue())
            self.assertEqual(payload["files"][0]["relative"], "a.bin")

            err = io.StringIO()
            with redirect_stderr(err):
                code = cleaner.main(["top", str(root), "--json", "--apply"])
            self.assertEqual(code, 2)
            self.assertTrue((root / "a.bin").exists())


class SearchFilesTests(unittest.TestCase):
    def test_dotted_release_names_match_spaced_query(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root / "Mr.Robot.S01E01.1080p.mkv", 1000)
            write_file(root / "Mr.Robot.S01E02.1080p.mkv", 1000)
            write_file(root / "Other.Show.mkv", 1000)
            report = search_files(root, "mr robot")
            self.assertEqual(
                [e.path.name for e in report.entries],
                ["Mr.Robot.S01E01.1080p.mkv", "Mr.Robot.S01E02.1080p.mkv"],
            )

    def test_files_inside_matching_folder_match(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root / "Mr Robot" / "ep01.mkv", 1000)
            write_file(root / "Mr Robot" / "ep02.mkv", 1000)
            report = search_files(root, "Mr Robot")
            self.assertEqual(len(report.entries), 2)

    def test_token_order_does_not_matter(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root / "Robot.Mr.E03.mkv", 1000)
            report = search_files(root, "mr robot")
            self.assertEqual(len(report.entries), 1)

    def test_short_query_rejected(self) -> None:
        with TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                search_files(Path(tmp), "x")

    def test_hard_protections_still_apply(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root / "mr robot ep1.mkv", 1000)
            write_file(root / ".git" / "mr-robot.bin", 1000)
            report = search_files(root, "mr robot")
            names = [e.path.name for e in report.entries]
            self.assertEqual(names, ["mr robot ep1.mkv"])

    def test_cli_apply_deletes_only_matches(self) -> None:
        from unittest.mock import patch

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root / "Mr.Robot.E01.mkv", 1000)
            write_file(root / "Mr.Robot.E02.mkv", 1000)
            write_file(root / "Other.mkv", 1000)
            with patch.object(cleaner, "DELETE_LOG", root / "find.log"), patch(
                "builtins.input", return_value="delete"
            ):
                out = io.StringIO()
                with redirect_stdout(out):
                    code = cleaner.main(
                        ["find", "mr robot", str(root), "--apply"]
                    )
            self.assertEqual(code, 0)
            self.assertFalse((root / "Mr.Robot.E01.mkv").exists())
            self.assertFalse((root / "Mr.Robot.E02.mkv").exists())
            self.assertTrue((root / "Other.mkv").exists())

    def test_cli_short_query_returns_2(self) -> None:
        err = io.StringIO()
        with redirect_stderr(err):
            code = cleaner.main(["find", "x"])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
