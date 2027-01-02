from __future__ import annotations

import http.server
import io
import random
import stat
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
import warnings
import zipfile
from pathlib import Path
from unittest.mock import patch

from mux_core.acquisition import (
    AcquisitionLimits, AriaOptions, DownloadSource, _aria_args, _aria_download, _seven_members, _stream_tool,
    acquire_archive, acquire_local, acquire_url,
)
from mux_core.errors import AcquisitionError
from mux_core.models import SourceSnapshot


class AcquisitionFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.stage = self.root / "workspace"
        self.stage.mkdir()

    def archive(self, items):
        path = self.root / "test.zip"
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as z:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                for entry, data in items:
                    z.writestr(entry, data)
        return path

    def assert_clean(self):
        self.assertEqual(list(self.stage.iterdir()), [])


class LocalAndArchiveTests(AcquisitionFixture):
    def test_local_read_only(self):
        file = self.root / "a.mkv"
        file.write_bytes(b"media")
        before = SourceSnapshot.from_path(file)
        result = acquire_local([file])
        self.assertEqual(result.files, (before,))
        self.assertEqual(result.method, "local")
        self.assertIsNone(result.staging_path)
        self.assertEqual(SourceSnapshot.from_path(file), before)

    def test_native_zip_real_extraction_isolated(self):
        archive = self.archive([("season/", b""), ("season/show.S01E01.srt", b"subtitle"), ("readme.txt", b"note")])
        before = SourceSnapshot.from_path(archive)
        result = acquire_archive(archive, workspace=self.stage, backend="zip")
        self.assertEqual(result.method, "zip")
        self.assertEqual(result.staging_path.parent, self.stage)
        dest = result.staging_path / "season/show.S01E01.srt"
        self.assertEqual(dest.read_bytes(), b"subtitle")
        self.assertEqual(len(result.files), 2)
        self.assertEqual(SourceSnapshot.from_path(archive), before)
        second = acquire_archive(archive, workspace=self.stage, backend="zip")
        self.assertNotEqual(result.staging_path, second.staging_path)

    def test_auto_zip_fallback_visible(self):
        archive = self.archive([("test.srt", b"test")])
        with patch("mux_core.acquisition.shutil.which", return_value=None):
            result = acquire_archive(archive, workspace=self.stage)
        self.assertEqual(result.method, "zip")

    def test_unsafe_paths_fail_without_artifacts(self):
        for name in ("../escaped.txt", "/absolute.txt", "C:/escape.txt", "folder/../escape.txt",
                     "folder\\..\\escape.txt", "CON.txt", "foo. ", "a//b", "foo:bar", "x\nfile.txt"):
            with self.subTest(name=name):
                archive = self.archive([(name, b"bad"), ("normal.txt", b"good")])
                with self.assertRaises(AcquisitionError):
                    acquire_archive(archive, workspace=self.stage, backend="zip")
                self.assert_clean()
        self.assertFalse((self.root / "escaped.txt").exists())

    def test_duplicate_case_unicode_and_parent_collisions(self):
        for names in [
            ["same.txt", "same.txt"], ["ABC.srt", "abc.srt"], ["Folder/a", "folder/b"],
            ["a", "a/b"], ["café/a", "cafe\u0301/b"]
        ]:
            with self.subTest(names=names):
                archive = self.archive([(name, b"x") for name in names])
                with self.assertRaises(AcquisitionError):
                    acquire_archive(archive, workspace=self.stage, backend="zip")
                self.assert_clean()

    def test_symlink_archive_rejected(self):
        link = zipfile.ZipInfo("link")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        archive = self.archive([(link, b"../outside"), ("ok.txt", b"yes")])
        with self.assertRaisesRegex(AcquisitionError, "links"):
            acquire_archive(archive, workspace=self.stage, backend="zip")
        self.assert_clean()

    def test_limits_before_extract(self):
        archive = self.archive([("a.txt", b"x" * 8), ("b.txt", b"y" * 8)])
        for limits in (AcquisitionLimits(max_members=1), AcquisitionLimits(max_bytes=15),
                       AcquisitionLimits(max_file_bytes=7)):
            with self.subTest(limits=limits):
                with self.assertRaises(AcquisitionError):
                    acquire_archive(archive, workspace=self.stage, backend="zip", limits=limits)
                self.assert_clean()

    def test_corrupt_and_empty_archive(self):
        archive = self.archive([])
        with self.assertRaises(AcquisitionError):
            acquire_archive(archive, workspace=self.stage, backend="zip")
        archive.write_bytes(b"not an archive")
        with self.assertRaises(AcquisitionError):
            acquire_archive(archive, workspace=self.stage, backend="zip")
        self.assert_clean()

    def test_extract_failure_cleans_partial_files(self):
        archive = self.archive([("a.txt", b"abc"), ("b.txt", b"def")])
        with patch("mux_core.acquisition._copy_bounded", side_effect=AcquisitionError("simulated")):
            with self.assertRaises(AcquisitionError):
                acquire_archive(archive, workspace=self.stage, backend="zip")
        self.assert_clean()

    def test_external_backend_missing(self):
        archive = self.archive([("test.txt", b"x")])
        with patch("mux_core.acquisition.shutil.which", return_value=None):
            with self.assertRaisesRegex(AcquisitionError, "not found"):
                acquire_archive(archive, workspace=self.stage, backend="7zip")
        self.assert_clean()

    def test_workspace_symlink_not_used(self):
        archive = self.archive([("test.txt", b"x")])
        alias = self.root / "alias"
        try:
            alias.symlink_to(self.stage, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable")
        with self.assertRaises(AcquisitionError):
            acquire_archive(archive, workspace=alias, backend="zip")
        self.assert_clean()

    def test_external_7zip_argv_and_stream_contract(self):
        archive = self.archive([("safe.txt", b"abc")])
        listing = "Path = safe.txt\nSize = 3\nAttributes = A_ -rw-r--r--\nEncrypted = -\n"
        def fake_stream(args, target, **kwargs):
            self.assertIn("-so", args)
            self.assertIn("-spd", args)
            self.assertEqual(args[-1], "safe.txt")
            self.assertEqual(kwargs["size"], 3)
            target.write(b"abc")
        with patch("mux_core.acquisition.shutil.which", return_value="/tool/7z"), \
             patch("mux_core.acquisition.run_tool", return_value=listing) as run, \
             patch("mux_core.acquisition._stream_tool", side_effect=fake_stream):
            result = acquire_archive(archive, workspace=self.stage, backend="7zip")
        self.assertEqual(result.method, "7zip")
        self.assertEqual(result.files[0].path.read_bytes(), b"abc")
        self.assertIn("-slt", run.call_args.args[0])

    @unittest.skipUnless(any(shutil.which(n) for n in ("7z", "7zz", "7za")), "7-Zip executable unavailable")
    def test_real_7zip_archive(self):
        executable = next(shutil.which(n) for n in ("7z", "7zz", "7za") if shutil.which(n))
        fixture = self.root / "safe.srt"
        fixture.write_bytes(b"synthetic test")
        archive = self.root / "bundle.7z"
        subprocess.run([executable, "a", str(archive), fixture.name], cwd=self.root,
                       check=True, capture_output=True, timeout=20)
        result = acquire_archive(archive, workspace=self.stage, backend="7zip")
        self.assertEqual(result.files[0].path.read_bytes(), fixture.read_bytes())

    @unittest.skipUnless(any(shutil.which(n) for n in ("7z", "7zz", "7za")), "7-Zip executable unavailable")
    def test_encrypted_volume_set_requires_all_parts_and_the_password(self):
        executable = next(shutil.which(n) for n in ("7z", "7zz", "7za") if shutil.which(n))
        fixture = self.root / "fixture.srt"
        fixture.write_bytes(random.Random(7).randbytes(7600))
        password = "LocalFixturePassword"
        subprocess.run([executable, "a", "-v2k", "-mhe=on", f"-p{password}", "split.7z", fixture.name],
                       cwd=self.root, check=True, capture_output=True, timeout=20)
        first, *volumes = sorted(self.root.glob("split.7z.*"))
        originals = {path: path.read_bytes() for path in (first, *volumes)}
        with self.assertRaises(AcquisitionError):
            acquire_archive(first, workspace=self.stage)
        with self.assertRaises(AcquisitionError):
            acquire_archive(first, workspace=self.stage, volumes=tuple(volumes), password="WrongFixturePassword")
        self.assert_clean()
        progress = []
        result = acquire_archive(first, workspace=self.stage, volumes=tuple(volumes), password=password,
                                 progress=lambda count, total: progress.append((count, total)))
        self.assertEqual(result.files[0].path.read_bytes(), fixture.read_bytes())
        self.assertEqual(progress[-1], (fixture.stat().st_size,) * 2)
        self.assertEqual({path: path.read_bytes() for path in originals}, originals)

    @unittest.skipUnless(any(shutil.which(n) for n in ("7z", "7zz", "7za")), "7-Zip executable unavailable")
    def test_real_tar_and_compressed_tar_stage_the_members(self):
        folder = self.root / "fixtures"
        folder.mkdir()
        fixture = folder / "துணை (1).srt"
        fixture.write_bytes(b"subtitle data")
        for suffix, mode in (("tar", "w"), ("tar.gz", "w:gz"), ("tar.bz2", "w:bz2"),
                             ("tar.xz", "w:xz"), ("tgz", "w:gz")):
            with self.subTest(suffix=suffix):
                archive = self.root / f"feature.{suffix}"
                with tarfile.open(archive, mode) as bundle:
                    bundle.add(folder, arcname=".")
                original = SourceSnapshot.from_path(archive)
                progress = []
                result = acquire_archive(archive, workspace=self.stage, backend="7zip",
                                         progress=lambda done, total: progress.append((done, total)))
                member, = result.files
                self.assertEqual(member.path.name, fixture.name)
                self.assertEqual(member.path.read_bytes(), fixture.read_bytes())
                self.assertEqual(progress[-1], (member.size, member.size))
                self.assertEqual(SourceSnapshot.from_path(archive), original)
        self.assertFalse(list(self.stage.glob("batchmuxer-layer-*")))

    def test_external_listing_rejects_links_and_malformed_values(self):
        for listing in (
            "Path = ../escape\nSize = 1",
            "Path = x\nSize = 1\nSymbolic Link = target",
            "Path = x\nSize = 1\nAttributes = A_ lrwxrwxrwx",
            "Path = x\nSize = 1\nEncrypted = +",
            "Path = x\nSize = -1",
            "Path = x\nPath = y\nSize = 1",
            "Path = @file\nSize = 1",
        ):
            with self.subTest(listing=listing), self.assertRaises(AcquisitionError):
                _seven_members(listing, AcquisitionLimits())

    def test_bounded_binary_process(self):
        out = io.BytesIO()
        _stream_tool([sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'abc')"],
                     out, size=3, deadline=time.monotonic() + 5)
        self.assertEqual(out.getvalue(), b"abc")
        with self.assertRaises(AcquisitionError):
            _stream_tool([sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'abcd')"],
                         io.BytesIO(), size=3, deadline=time.monotonic() + 5)
        with self.assertRaises(AcquisitionError):
            _stream_tool([sys.executable, "-c", "import time; time.sleep(3)"],
                         io.BytesIO(), size=3, deadline=time.monotonic() + 0.2)


class _FixtureHTTP(http.server.BaseHTTPRequestHandler):
    payload = b"synthetic test data\n"
    slow_size = 50 * 32768
    def log_message(self, *_):
        pass

    def do_GET(self):
        if self.path == "/slow":
            self.send_response(200)
            self.send_header("Content-Length", str(self.slow_size))
            self.end_headers()
            for _ in range(50):
                self.wfile.write(b"x" * 32768)
                self.wfile.flush()
                time.sleep(.045)
        elif self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/test")
            self.end_headers()
        elif self.path == "/truncated":
            self.send_response(200)
            self.send_header("Content-Length", "100")
            self.end_headers()
            self.wfile.write(b"x")
        elif self.path == "/unbounded":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(self.payload)
        elif self.path == "/test":
            self.send_response(200)
            self.send_header("Content-Length", str(len(self.payload)))
            self.end_headers()
            self.wfile.write(self.payload)
        else:
            self.send_error(404)


class URLTests(AcquisitionFixture):
    def setUp(self):
        super().setUp()
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _FixtureHTTP)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        def cleanup():
            server.shutdown()
            server.server_close()
            worker.join()
        self.addCleanup(cleanup)
        self.url = f"http://127.0.0.1:{server.server_port}"

    def test_explicit_network_opt_in(self):
        with self.assertRaisesRegex(AcquisitionError, "opt-in"):
            acquire_url(self.url + "/test", filename="file.srt", workspace=self.stage)
        self.assert_clean()

    def test_download_real_local_http(self):
        result = acquire_url(self.url + "/test", filename="file.srt", workspace=self.stage,
                             backend="http", allow_network=True)
        self.assertEqual(result.method, "http")
        self.assertEqual(result.files[0].path.read_bytes(), _FixtureHTTP.payload)

    def test_redirect_and_auto_fallback(self):
        with patch("mux_core.acquisition.shutil.which", return_value=None):
            result = acquire_url(self.url + "/redirect", filename="file.srt", workspace=self.stage, allow_network=True)
        self.assertEqual(result.files[0].path.read_bytes(), _FixtureHTTP.payload)

    def test_bounds_with_and_without_content_length(self):
        for suffix in ("/test", "/unbounded"):
            with self.subTest(path=suffix):
                with self.assertRaises(AcquisitionError):
                    acquire_url(self.url + suffix, filename="file.srt", workspace=self.stage,
                                backend="http", allow_network=True, limits=AcquisitionLimits(max_bytes=5))
                self.assert_clean()

    def test_truncated_and_404_cleanup(self):
        for suffix in ("/truncated", "/missing"):
            with self.subTest(path=suffix):
                with self.assertRaises(AcquisitionError):
                    acquire_url(self.url + suffix, filename="file.srt", workspace=self.stage,
                                backend="http", allow_network=True)
                self.assert_clean()

    def test_invalid_protocol_credentials_filename(self):
        for url, filename in [("file:///etc/passwd", "a.txt"), ("https://user:password@example.org", "a.txt"),
                             ("https://example.org/#fragment", "a.txt"), (self.url, "../a.txt"), (self.url, "a/b.txt"),
                             (self.url, "NUL.txt")]:
            with self.subTest(url=url, name=filename), self.assertRaises(AcquisitionError):
                acquire_url(url, filename=filename, workspace=self.stage, backend="http", allow_network=True)
            self.assert_clean()

    def test_aria2_args_and_mocked_backend(self):
        args = _aria_args("/tool/aria2c", self.url, self.stage / "x.srt")
        for flag in ("--no-conf=true", "--follow-torrent=false", "--allow-overwrite=false", "--enable-rpc=false"):
            self.assertIn(flag, args)
        self.assertEqual(args[-1], self.url)
        def fake_download(executable, url, path, **kwargs):
            self.assertEqual(executable, "/tool/aria2c")
            self.assertEqual(url, self.url)
            path.write_bytes(b"abc")
        with patch("mux_core.acquisition.shutil.which", return_value="/tool/aria2c"), \
             patch("mux_core.acquisition._aria_download", side_effect=fake_download):
            result = acquire_url(self.url, filename="x.srt", workspace=self.stage, allow_network=True)
        self.assertEqual(result.method, "aria2")
        self.assertEqual(result.files[0].path.read_bytes(), b"abc")

    @unittest.skipUnless(shutil.which("aria2c"), "Aria2 executable unavailable")
    def test_real_aria2_local_http(self):
        result = acquire_url(self.url + "/test", filename="file.srt", workspace=self.stage,
                             backend="aria2", allow_network=True, limits=AcquisitionLimits(timeout=20))
        self.assertEqual(result.files[0].path.read_bytes(), _FixtureHTTP.payload)

    @unittest.skipUnless(shutil.which("aria2c"), "Aria2 executable unavailable")
    def test_grouped_downloads_share_one_staging_directory(self):
        source = self.url + "/test"
        settings = AriaOptions(connections=2, max_tries=2, speed_kib=256, timeout_seconds=12)
        args = _aria_args("aria2c", source, self.stage / "first.srt", settings)
        self.assertIn("--max-download-limit=256K", args)
        self.assertIn("--split=2", args)
        progress = []
        staged = acquire_url(source, filename="first.srt", workspace=self.stage, backend="aria2", options=settings,
                             parts=(DownloadSource(url=source, filename="second.srt"),), allow_network=True,
                             progress=lambda done, total: progress.append((done, total)))
        self.assertEqual([file.path.name for file in staged.files], ["first.srt", "second.srt"])
        self.assertTrue(all(file.path.parent == staged.staging_path for file in staged.files))
        self.assertEqual(progress[-1], (len(_FixtureHTTP.payload) * 2,) * 2)

    @unittest.skipUnless(shutil.which("aria2c"), "Aria2 executable unavailable")
    def test_aria2_reports_known_total_during_transfer(self):
        progress = []
        result = acquire_url(self.url + "/slow", filename="feature.mkv", workspace=self.stage,
                             backend="aria2", allow_network=True, limits=AcquisitionLimits(timeout=20),
                             progress=lambda done, total: progress.append((done, total)))
        size = _FixtureHTTP.slow_size
        self.assertTrue(any(0 < done < size and total == size for done, total in progress), progress)
        self.assertEqual(progress[-1], (size, size))
        self.assertEqual(result.files[0].size, size)

    def test_aria_monitor_real_process(self):
        path = self.stage / "file.srt"
        code = f"from pathlib import Path; Path({str(path)!r}).write_bytes(b'abc')"
        with patch("mux_core.acquisition._aria_args", return_value=[sys.executable, "-c", code]):
            _aria_download("tool", self.url, path, limit=3, deadline=time.monotonic()+3)
        self.assertEqual(path.read_bytes(), b"abc")
        path.unlink()
        with patch("mux_core.acquisition._aria_args", return_value=[sys.executable, "-c", code]):
            with self.assertRaisesRegex(AcquisitionError, "byte limit"):
                _aria_download("tool", self.url, path, limit=2, deadline=time.monotonic()+3)

    def test_aria2_required_missing(self):
        with patch("mux_core.acquisition.shutil.which", return_value=None):
            with self.assertRaisesRegex(AcquisitionError, "not found"):
                acquire_url(self.url, filename="x.srt", workspace=self.stage, allow_network=True, backend="aria2")
        self.assert_clean()


if __name__ == "__main__":
    unittest.main()
