"""Explicit local acquisitions and isolated archive/URL staging."""
from __future__ import annotations

import http.client
import re
import shutil
import stat
import subprocess
import tempfile
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zlib
from contextlib import contextmanager
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Literal

from pydantic import Field, model_validator

from .backends import run_tool
from .discovery import ScanWarning, scan
from .errors import AcquisitionCancelled, AcquisitionError, BackendError
from .models import Contract, SourceSnapshot

ArchiveBackend = Literal["auto", "7zip", "zip"]
URLBackend = Literal["auto", "aria2", "http"]
TransferProgress = Callable[[int, int | None], None]
_CHUNK = 128 * 1024
_RESERVED = re.compile(r"^(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\.|$)", re.I)
_COMPRESSION = {".gz": "gzip", ".bz2": "bzip2", ".xz": "xz"}
_COMPRESSED_TAR = {".tgz": "gzip", ".tbz": "bzip2", ".tbz2": "bzip2", ".txz": "xz",
                   **{f".tar{suffix}": kind for suffix, kind in _COMPRESSION.items()}}
ARCHIVE_EXTENSIONS = frozenset({".zip", ".7z", ".rar", ".tar", ".tgz", ".tbz", ".tbz2", ".txz", *_COMPRESSION})
_ARIA_PROGRESS = re.compile(rb"\[#[a-f0-9]+ (\d+)B/(\d+)B(?:\(\d+%\))? ")


class AcquisitionLimits(Contract):
    max_members: int = Field(default=10_000, ge=1, le=1_000_000)
    max_bytes: int = Field(default=100 * 1024**3, gt=0)
    max_file_bytes: int = Field(default=50 * 1024**3, gt=0)
    timeout: float = Field(default=1800, gt=0, le=86_400)


class AcquisitionResult(Contract):
    method: Literal["local", "zip", "7zip", "http", "aria2"]
    files: tuple[SourceSnapshot, ...]
    staging_path: Path | None = None
    warnings: tuple[ScanWarning, ...] = ()

    @model_validator(mode="after")
    def consistent(self) -> AcquisitionResult:
        paths = [file.path for file in self.files]
        if len(set(paths)) != len(paths):
            raise ValueError("duplicate acquired source")
        if self.method == "local":
            if self.staging_path is not None:
                raise ValueError("local acquisition must not use staging")
        elif (self.staging_path is None or not self.staging_path.is_absolute() or not paths
              or any(path == self.staging_path or not path.is_relative_to(self.staging_path) for path in paths)):
            raise ValueError("staged acquisition must contain regular file snapshots under its staging root")
        return self


def acquire_local(paths: list[str | Path] | tuple[str | Path, ...], *, recursive: bool = True) -> AcquisitionResult:
    result = scan(paths, recursive=recursive)
    return AcquisitionResult(method="local", files=result.files, warnings=result.warnings)


def _link(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()


def _safe_parts(name: str, *, directory: bool = False) -> tuple[str, ...]:
    # Reject Windows specials on every platform for portable staged results.
    name = name.replace("\\", "/")
    if directory and name.endswith("/"):
        name = name[:-1]
    parts = tuple(name.split("/"))
    for part in parts:
        if (not part or part in (".", "..") or part != part.strip() or part.endswith(".")
                or _RESERVED.match(part) or any(c in '<>:"|?*' or ord(c) < 32 or ord(c) == 127 for c in part)
                or len(part) > 240):
            raise AcquisitionError("unsafe or nonportable archive/member filename")
    if len(parts) > 64:
        raise AcquisitionError("archive path is too deeply nested")
    return parts


def _portable_key(parts: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(unicodedata.normalize("NFC", p).casefold() for p in parts)


def _remaining(deadline: float, cancel: threading.Event | None = None) -> float:
    if cancel is not None and cancel.is_set():
        raise AcquisitionCancelled("acquisition cancelled")
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise AcquisitionError("acquisition timed out")
    return seconds


@contextmanager
def _staging(workspace: str | Path):
    raw = Path(workspace).expanduser().absolute()
    stage = None
    try:
        if any(_link(p) for p in (raw, *raw.parents)) or not raw.is_dir():
            raise AcquisitionError("workspace must be an existing directory without symlink aliases")
        stage = Path(tempfile.mkdtemp(prefix="batchmuxer-acquire-", dir=raw.resolve()))
        yield stage
    except BaseException:
        if stage is not None:
            shutil.rmtree(stage, ignore_errors=True)
        raise


@dataclass(frozen=True)
class _Member:
    original: str
    parts: tuple[str, ...]
    size: int
    directory: bool


def _validate_members(members: list[_Member], limits: AcquisitionLimits) -> None:
    if len(members) > limits.max_members:
        raise AcquisitionError("archive exceeds member count limit")
    if not any(not m.directory for m in members):
        raise AcquisitionError("archive contains no regular files")
    total = 0
    entries: dict[tuple[str, ...], bool] = {}
    spellings: dict[tuple[str, ...], tuple[str, ...]] = {}
    for member in members:
        key = _portable_key(member.parts)
        if key in entries:
            raise AcquisitionError("duplicate or case-colliding archive member")
        entries[key] = member.directory
        for length in range(1, len(member.parts) + 1):
            prefix, spelling = key[:length], member.parts[:length]
            if prefix in spellings and spellings[prefix] != spelling:
                raise AcquisitionError("case or Unicode-colliding archive directory")
            spellings[prefix] = spelling
        if member.size < 0 or member.size > limits.max_file_bytes:
            raise AcquisitionError("archive member exceeds size limit")
        if member.directory and member.size != 0:
            raise AcquisitionError("directory has nonzero stored size")
        total += member.size
        if total > limits.max_bytes:
            raise AcquisitionError("archive exceeds total uncompressed size limit")
    for key in entries:
        if any(entries.get(key[:i]) is False for i in range(1, len(key))):
            raise AcquisitionError("archive file is also a parent directory")


def _copy_bounded(source: BinaryIO, target: BinaryIO, *, size_limit: int, deadline: float,
                  expected: int | None = None, cancel: threading.Event | None = None,
                  progress: TransferProgress | None = None) -> int:
    count = 0
    while True:
        _remaining(deadline, cancel)
        chunk = source.read(min(_CHUNK, size_limit - count + 1))
        if not chunk:
            break
        count += len(chunk)
        if count > size_limit:
            raise AcquisitionError("acquisition exceeds byte limit")
        target.write(chunk)
        if progress:
            progress(count, expected)
    if expected is not None and count != expected:
        raise AcquisitionError("acquired data size differs from declared size")
    return count


def _zip_extract(archive: Path, stage: Path, limits: AcquisitionLimits, deadline: float,
                 cancel: threading.Event | None, progress: TransferProgress | None) -> list[Path]:
    with zipfile.ZipFile(archive) as bundle:
        infos = bundle.infolist()
        members = []
        for info in infos:
            if info.orig_filename != info.filename:
                raise AcquisitionError("archive member name contains a NUL character")
            mode = info.external_attr >> 16
            file_type = stat.S_IFMT(mode) if info.create_system == 3 else 0
            if file_type not in (0, stat.S_IFREG, stat.S_IFDIR):
                raise AcquisitionError("links and special archive members are not supported")
            directory = info.is_dir()
            if (file_type == stat.S_IFDIR and not directory) or (file_type == stat.S_IFREG and directory):
                raise AcquisitionError("inconsistent archive member type")
            if info.flag_bits & 1:
                raise AcquisitionError("encrypted archives are not supported")
            members.append(_Member(info.filename, _safe_parts(info.filename, directory=directory),
                                   info.file_size, directory))
        _validate_members(members, limits)
        paths = []
        transferred = 0
        total = sum(member.size for member in members)
        if progress:
            progress(0, total)

        def report(count: int, _expected: int | None) -> None:
            if progress:
                progress(transferred + count, total)

        for member, info in zip(members, infos, strict=True):
            _remaining(deadline, cancel)
            destination = stage.joinpath(*member.parts)
            if member.directory:
                destination.mkdir(parents=True, exist_ok=True)
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            with bundle.open(info) as src, destination.open("xb") as dst:
                _copy_bounded(src, dst, size_limit=member.size, expected=member.size, deadline=deadline,
                              cancel=cancel, progress=report)
            transferred += member.size
            paths.append(destination)
        return paths


def _tool(name: str, *aliases: str) -> str:
    executable = next((path for alias in (name, *aliases) if (path := shutil.which(alias))), None)
    if executable is None:
        raise AcquisitionError(f"{name} not found on PATH")
    return executable


def _seven_members(listing: str, limits: AcquisitionLimits, *, tar: bool = False) -> list[_Member]:
    members = []
    # -slt -ba outputs blank-line-separated property records, not the archive header.
    for block in re.split(r"\n\s*\n", listing.strip("\r\n")):
        fields = {}
        for line in block.splitlines():
            key, sep, value = line.partition(" = ")
            if not sep or key in fields:
                raise AcquisitionError("unrecognized or ambiguous 7-Zip listing")
            fields[key] = value
        if not fields or "Path" not in fields or "Size" not in fields:
            raise AcquisitionError("7-Zip listing missing member path or size")
        if any(fields.get(k) not in (None, "", "-") for k in ("Symbolic Link", "Hard Link", "Alternate Stream", "Reparse Point", "Encrypted")):
            raise AcquisitionError("linked, encrypted or special 7-Zip member")
        attr = fields.get("Attributes", fields.get("Mode", ""))
        mode = re.search(r"(?:^|\s)([bcdlps-])[rwxStTs-]{9}(?:\s|$)", attr)
        if mode and mode[1] not in ("-", "d"):
            raise AcquisitionError("special 7-Zip member")
        directory = fields.get("Folder") == "+" or attr.startswith("D") or bool(mode and mode[1] == "d")
        name = fields["Path"]
        member_path = name
        if tar:
            while member_path.startswith("./"):
                member_path = member_path[2:]
            if directory and member_path in ("", ".") and fields["Size"] == "0":
                continue
        if member_path.startswith("@") or not re.fullmatch(r"\d+", fields["Size"]):
            raise AcquisitionError("invalid 7-Zip filename or size")
        members.append(_Member(name, _safe_parts(member_path, directory=directory), int(fields["Size"]), directory))
    _validate_members(members, limits)
    return members


def _stream_tool(args: list[str], target: BinaryIO, *, size: int, deadline: float,
                 cancel: threading.Event | None = None, progress: TransferProgress | None = None,
                 exact: bool = True) -> None:
    """Allow only bounded binary stdout; the extractor never chooses a disk path."""
    failure: list[Exception] = []
    with tempfile.TemporaryFile() as stderr:
        with subprocess.Popen(args, shell=False, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=stderr) as process:
            assert process.stdout is not None

            def reader() -> None:
                try:
                    _copy_bounded(process.stdout, target, size_limit=size, expected=size if exact else None, deadline=deadline,
                                  cancel=cancel, progress=progress)
                except Exception as exc:
                    failure.append(exc)
                    if process.poll() is None:
                        process.kill()

            worker = threading.Thread(target=reader, daemon=True)
            worker.start()
            try:
                while process.poll() is None:
                    try:
                        process.wait(timeout=min(0.1, _remaining(deadline, cancel)))
                    except subprocess.TimeoutExpired:
                        continue
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
                worker.join()
            _remaining(deadline, cancel)
            if failure:
                raise AcquisitionError(f"archive extraction failed: {failure[0]}") from failure[0]
            if process.returncode:
                raise AcquisitionError(f"7-Zip extraction failed (exit {process.returncode})")


def _seven_extract(archive: Path, stage: Path, limits: AcquisitionLimits, deadline: float, executable: str,
                   cancel: threading.Event | None, progress: TransferProgress | None) -> list[Path]:
    tar = archive.suffix.lower() == ".tar"
    format_args = ["-ttar"] if tar else []
    listing = run_tool([executable, "l", "-slt", "-ba", "-sccUTF-8", *format_args, "--", str(archive)],
                       timeout=_remaining(deadline, cancel))
    members = _seven_members(listing, limits, tar=tar)
    paths = []
    transferred = 0
    total = sum(member.size for member in members)
    if progress:
        progress(0, total)

    def report(count: int, _expected: int | None) -> None:
        if progress:
            progress(transferred + count, total)

    for member in members:
        _remaining(deadline, cancel)
        destination = stage.joinpath(*member.parts)
        if member.directory:
            destination.mkdir(parents=True, exist_ok=True)
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("xb") as target:
            _stream_tool([executable, "x", "-so", "-spd", "-y", "-bb0", "-sccUTF-8", *format_args,
                          "--", str(archive), member.original], target, size=member.size, deadline=deadline,
                         cancel=cancel, progress=report)
        transferred += member.size
        paths.append(destination)
    return paths


def _extract_7zip_archive(archive: Path, stage: Path, limits: AcquisitionLimits, deadline: float, executable: str,
                          cancel: threading.Event | None, progress: TransferProgress | None) -> list[Path]:
    suffixes = archive.name.lower()
    tar_compression = next((kind for suffix, kind in _COMPRESSED_TAR.items() if suffixes.endswith(suffix)), None)
    compression = tar_compression or _COMPRESSION.get(archive.suffix.lower())
    if not compression:
        return _seven_extract(archive, stage, limits, deadline, executable, cancel, progress)

    command = [executable, "x", f"-t{compression}", "-so", "-bb0", "-y", "--", str(archive)]
    if tar_compression:
        # Bound the wrapper independently. The inner listing enforces per-member and total content limits.
        overhead = min(limits.max_members * 4096, 64 * 1024**2) + 10 * 1024
        with tempfile.TemporaryDirectory(prefix="batchmuxer-layer-", dir=stage.parent) as scratch:
            inner = Path(scratch) / "contents.tar"
            with inner.open("xb") as target:
                _stream_tool(command, target, size=limits.max_bytes + overhead, exact=False,
                             deadline=deadline, cancel=cancel)
            return _seven_extract(inner, stage, limits, deadline, executable, cancel, progress)

    output = stage.joinpath(*_safe_parts(archive.stem))
    with output.open("xb") as target:
        _stream_tool(command, target, size=min(limits.max_bytes, limits.max_file_bytes), exact=False,
                     deadline=deadline, cancel=cancel, progress=progress)
    return [output]


def _snapshots(paths: list[Path]) -> tuple[SourceSnapshot, ...]:
    return tuple(SourceSnapshot.from_path(p) for p in sorted(paths, key=lambda p: (str(p).casefold(), str(p))))


def acquire_archive(path: str | Path, *, workspace: str | Path, backend: ArchiveBackend = "auto",
                    limits: AcquisitionLimits | None = None, cancel: threading.Event | None = None,
                    progress: TransferProgress | None = None) -> AcquisitionResult:
    limits = limits or AcquisitionLimits()
    deadline = time.monotonic() + limits.timeout
    try:
        _remaining(deadline, cancel)
        source = SourceSnapshot.from_path(path)
        if source.path.suffix.lower() not in ARCHIVE_EXTENSIONS:
            raise AcquisitionError("unsupported archive extension")
        if backend not in ("auto", "7zip", "zip"):
            raise AcquisitionError("unsupported archive backend")
        executable = None
        if backend in ("auto", "7zip"):
            try:
                executable = _tool("7z", "7zz", "7za")
            except AcquisitionError:
                if backend == "7zip" or source.path.suffix.lower() != ".zip":
                    raise
        actual = "7zip" if executable else "zip"
        if actual == "zip" and source.path.suffix.lower() != ".zip":
            raise AcquisitionError("native ZIP backend only supports .zip")
        with _staging(workspace) as stage:
            paths = (_extract_7zip_archive(source.path, stage, limits, deadline, executable, cancel, progress) if executable
                     else _zip_extract(source.path, stage, limits, deadline, cancel, progress))
            _remaining(deadline, cancel)
            if SourceSnapshot.from_path(source.path) != source:
                raise AcquisitionError("archive changed during acquisition")
            return AcquisitionResult(method=actual, files=_snapshots(paths), staging_path=stage)
    except AcquisitionError:
        raise
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile, zipfile.LargeZipFile, BackendError, NotImplementedError, EOFError, zlib.error) as exc:
        raise AcquisitionError(f"archive acquisition failed: {exc}") from exc


def _validate_url(url: str) -> None:
    try:
        if any(ord(c) <= 32 or ord(c) == 127 for c in url):
            raise ValueError("invalid whitespace")
        parsed = urllib.parse.urlsplit(url)
        if (parsed.scheme.lower() not in ("http", "https") or not parsed.hostname
                or parsed.username is not None or parsed.password is not None or parsed.fragment):
            raise ValueError("invalid URL")
        _ = parsed.port
    except ValueError as exc:
        raise AcquisitionError("only HTTP(S) URLs without embedded credentials or fragments are supported") from exc


class _Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _validate_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _http_download(url: str, path: Path, *, limit: int, deadline: float,
                   cancel: threading.Event | None = None, progress: TransferProgress | None = None) -> None:
    opener = urllib.request.build_opener(_Redirect())
    request = urllib.request.Request(url, headers={"User-Agent": "BatchMuxer/0.1", "Accept-Encoding": "identity"})
    with opener.open(request, timeout=min(30, _remaining(deadline, cancel))) as response:
        _validate_url(response.geturl())
        if response.status != 200:
            raise AcquisitionError("download requires a complete HTTP 200 response")
        if response.headers.get("Content-Encoding", "identity").lower() != "identity":
            raise AcquisitionError("encoded HTTP responses are not supported")
        lengths = response.headers.get_all("Content-Length") or []
        if len(set(lengths)) > 1:
            raise AcquisitionError("conflicting HTTP content lengths")
        raw_size = lengths[0] if lengths else None
        expected = int(raw_size) if raw_size is not None else None
        if expected is not None and not 0 <= expected <= limit:
            raise AcquisitionError("HTTP response exceeds byte limit")
        with path.open("xb") as target:
            _copy_bounded(response, target, size_limit=limit, deadline=deadline, expected=expected,
                          cancel=cancel, progress=progress)


def _aria_args(executable: str, url: str, path: Path) -> list[str]:
    return [executable, "--no-conf=true", "--enable-rpc=false", "--follow-torrent=false",
            "--follow-metalink=false", "--allow-overwrite=false", "--auto-file-renaming=false",
            "--continue=false", "--file-allocation=none", "--max-connection-per-server=1", "--split=1",
            "--max-tries=1", "--connect-timeout=15", "--timeout=30", "--summary-interval=1",
            "--show-console-readout=true", "--truncate-console-readout=false", "--enable-color=false",
            "--human-readable=false",
            "--console-log-level=error", "--download-result=hide", "--max-download-limit=8M",
            f"--dir={path.parent}", f"--out={path.name}", "--", url]


def _aria_download(executable: str, url: str, path: Path, *, limit: int, deadline: float,
                   cancel: threading.Event | None = None, progress: TransferProgress | None = None) -> None:
    control = path.with_name(path.name + ".aria2")
    stats: tuple[int, int | None] = (0, None)
    with subprocess.Popen(_aria_args(executable, url, path), shell=False, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
        assert process.stdout is not None

        def monitor() -> None:
            nonlocal stats
            for line in iter(lambda: process.stdout.readline(8192), b""):
                match = _ARIA_PROGRESS.search(line)
                if match:
                    stats = int(match[1]), int(match[2]) or None

        worker = threading.Thread(target=monitor, daemon=True)
        worker.start()
        try:
            while True:
                transferred, expected = stats
                if expected is not None and expected > limit:
                    raise AcquisitionError("download exceeds byte limit")
                for item in path.parent.iterdir():
                    if item not in (path, control):
                        raise AcquisitionError("Aria2 created an unexpected output")
                    try:
                        info = item.lstat()
                    except FileNotFoundError:
                        # Aria2 can remove its progress file between listing and stat.
                        continue
                    if not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                        raise AcquisitionError("Aria2 created an unexpected output")
                    if item == path:
                        count = info.st_size
                        if count > limit:
                            raise AcquisitionError("download exceeds byte limit")
                        if progress:
                            # File length can include allocated space. Prefer Aria2's transfer count.
                            progress(transferred if expected is not None else count, expected)
                if process.poll() is not None:
                    break
                time.sleep(min(0.1, _remaining(deadline, cancel)))
            if process.returncode or not path.is_file() or control.exists():
                reasons = {2: "Connection timed out.", 3: "Resource not found.", 9: "Insufficient staging space.",
                           24: "Authentication failed.", 29: "Remote server temporarily unavailable."}
                reason = reasons.get(process.returncode)
                raise AcquisitionError(f"Aria2 download did not complete (exit {process.returncode})"
                                       + (f". {reason}" if reason else ""))
            size = path.stat().st_size
            if size > limit:
                raise AcquisitionError("download exceeds byte limit")
            if progress:
                progress(size, size)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            worker.join()


def acquire_url(url: str, *, filename: str, workspace: str | Path, allow_network: bool = False,
                backend: URLBackend = "auto", limits: AcquisitionLimits | None = None,
                cancel: threading.Event | None = None, progress: TransferProgress | None = None) -> AcquisitionResult:
    if allow_network is not True:
        raise AcquisitionError("explicit network opt-in is required")
    _validate_url(url)
    if len(_safe_parts(filename)) != 1 or "/" in filename or "\\" in filename:
        raise AcquisitionError("filename must be a safe basename")
    limits = limits or AcquisitionLimits()
    deadline = time.monotonic() + limits.timeout
    if backend not in ("auto", "aria2", "http"):
        raise AcquisitionError("unsupported URL backend")
    executable = shutil.which("aria2c") if backend in ("auto", "aria2") else None
    if backend == "aria2" and not executable:
        raise AcquisitionError("aria2c not found on PATH")
    limit = min(limits.max_bytes, limits.max_file_bytes)
    try:
        _remaining(deadline, cancel)
        with _staging(workspace) as stage:
            path = stage / filename
            if executable:
                _aria_download(executable, url, path, limit=limit, deadline=deadline, cancel=cancel, progress=progress)
            else:
                _http_download(url, path, limit=limit, deadline=deadline, cancel=cancel, progress=progress)
            _remaining(deadline, cancel)
            return AcquisitionResult(method="aria2" if executable else "http", files=_snapshots([path]), staging_path=stage)
    except AcquisitionError:
        raise
    except (OSError, ValueError, urllib.error.URLError, http.client.HTTPException, RuntimeError) as exc:
        # Do not include potentially secret signed URLs in diagnostics.
        raise AcquisitionError(f"URL acquisition failed ({type(exc).__name__})") from exc
