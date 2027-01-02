"""Bounded local worker pool with persistent claims and cooperative cancellation."""
from __future__ import annotations

import logging
import os
import threading
import time
from pathlib import Path
from typing import Callable
from uuid import UUID

from .acquisition import acquire_archive, acquire_url
from .acquisition_jobs import AcquisitionJob, AcquisitionSpec, ArchiveJobSpec
from .errors import AcquisitionCancelled, BatchMuxerError, StoreError
from .execution import execute_job
from .models import SourceSnapshot
from .storage import JobRecord, Store

log = logging.getLogger(__name__)


class Scheduler:
    def __init__(self, store: Store, artifact_root: str | Path, *, workers: int = 1,
                 timeout: float = 7200, executor: Callable = execute_job,
                 guard: Callable | None = None, acquisition_guard: Callable[[AcquisitionSpec], None] | None = None,
                 allow_acquisition_network: bool = False):
        if not 1 <= workers <= 4:
            raise ValueError("workers must be 1–4")
        self.store, self.artifact_root, self.workers = store, Path(artifact_root), workers
        self.timeout, self.executor, self.guard = timeout, executor, guard
        self.acquisition_guard = acquisition_guard
        self.allow_acquisition_network = allow_acquisition_network
        self.stop_event = threading.Event()
        self.active: dict[UUID, threading.Event] = {}
        self.active_acquisitions: dict[UUID, threading.Event] = {}
        self.acquisition_passwords: dict[UUID, str] = {}
        self.lock = threading.Lock()
        self.threads: list[threading.Thread] = []
        self.service_lock = None

    def _acquire_service_lock(self) -> None:
        path = self.store.path.with_name(self.store.path.name + ".scheduler.lock")
        if path.is_symlink() or path.is_junction():
            raise StoreError("scheduler lock must not be a link")
        lock = path.open("a+b")
        try:
            if os.name == "nt":
                import msvcrt
                lock.seek(0, 2)
                if lock.tell() == 0:
                    lock.write(b"0")
                    lock.flush()
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            lock.close()
            raise StoreError("another scheduler already holds this database") from exc
        self.service_lock = lock

    def start(self) -> None:
        if self.threads:
            raise RuntimeError("scheduler already started")
        self.stop_event.clear()
        self._acquire_service_lock()
        try:
            self.store.recover_interrupted()
            self.store.recover_acquisitions()
        except Exception:
            self.service_lock.close()
            self.service_lock = None
            raise
        for index in range(self.workers):
            thread = threading.Thread(target=self._worker, name=f"batchmuxer-worker-{index}", daemon=True)
            self.threads.append(thread)
            thread.start()
        monitor = threading.Thread(target=self._monitor, name="batchmuxer-cancellation", daemon=True)
        self.threads.append(monitor)
        monitor.start()
        for index in range(max(2, self.workers)):
            acquisition = threading.Thread(target=self._acquisition_worker, name=f"batchmuxer-acquisition-{index}", daemon=True)
            self.threads.append(acquisition)
            acquisition.start()

    def _monitor(self) -> None:
        while not self.stop_event.wait(0.2):
            with self.lock:
                active = list(self.active.items())
            for identifier, event in active:
                try:
                    if self.store.get_job(identifier).cancel_requested:
                        event.set()
                except Exception:
                    log.exception("Failed to poll cancellation")

    def _worker(self) -> None:
        while not self.stop_event.is_set():
            try:
                job = self.store.claim()
            except Exception:
                log.exception("Failed to claim job")
                self.stop_event.wait(0.5)
                continue
            if job is None:
                self.stop_event.wait(0.2)
                continue
            event = threading.Event()
            with self.lock:
                self.active[job.id] = event
            try:
                if self.stop_event.is_set() or self.store.get_job(job.id).cancel_requested:
                    event.set()
                plan = self.store.get_plan(job.plan_id)
                if self.guard:
                    self.guard(plan.plan)
                result = self.executor(plan.plan, plan.approval, job.output_job_id, artifact_root=self.artifact_root,
                                       run_id=job.id, cancel=event, timeout=self.timeout,
                                       on_progress=lambda p: self.store.progress(job.id, p))
                self.store.finish(job.id, result)
            except Exception as exc:
                try:
                    self.store.finish(job.id, None, error=str(exc)[:2000])
                except Exception:
                    log.exception("Failed to record worker error")
            finally:
                with self.lock:
                    self.active.pop(job.id, None)

    def cancel(self, identifier: UUID) -> JobRecord:
        job = self.store.cancel(identifier)
        with self.lock:
            if identifier in self.active:
                self.active[identifier].set()
        return job

    def _acquisition_worker(self) -> None:
        while not self.stop_event.is_set():
            try:
                claimed = self.store.claim_acquisition()
            except Exception:
                log.exception("Failed to claim acquisition")
                self.stop_event.wait(0.5)
                continue
            if claimed is None:
                self.stop_event.wait(0.2)
                continue
            job, specification = claimed
            event = threading.Event()
            with self.lock:
                self.active_acquisitions[job.id] = event
                password = self.acquisition_passwords.pop(job.id, None)
            try:
                if self.stop_event.is_set() or self.store.get_acquisition(job.id).cancel_requested:
                    event.set()
                self._run_acquisition(job, specification, event, password=password)
            except Exception:
                log.exception("Failed to record acquisition result")
            finally:
                with self.lock:
                    self.active_acquisitions.pop(job.id, None)

    def enqueue_acquisitions(self, entries: tuple[tuple[AcquisitionSpec, str | None], ...]) -> tuple[AcquisitionJob, ...]:
        with self.lock:
            jobs = self.store.enqueue_acquisitions(tuple(specification for specification, _ in entries))
            self.acquisition_passwords.update({job.id: password for job, (_, password) in zip(jobs, entries, strict=True) if password})
        return jobs

    def _run_acquisition(self, job: AcquisitionJob, specification: AcquisitionSpec, event: threading.Event,
                         *, password: str | None = None) -> None:
        download = None
        stage = "starting"
        last_update = 0.0
        last_sample = time.monotonic()
        last_count = 0
        rate = None

        def start(next_stage: str) -> None:
            nonlocal stage, last_update, last_sample, last_count, rate
            stage = next_stage
            last_update = 0.0
            last_sample, last_count, rate = time.monotonic(), 0, None
            self.store.progress_acquisition(job.id, stage, 0, None)

        def progress(count: int, total: int | None) -> None:
            nonlocal last_update, last_sample, last_count, rate
            now = time.monotonic()
            if now - last_update >= 0.25:
                elapsed = now - last_sample
                if count < last_count or (count == last_count and elapsed >= 2.5):
                    last_count, last_sample, rate = count, now, None
                elif count > last_count and elapsed >= 0.25:
                    rate = round((count - last_count) / elapsed)
                    last_count, last_sample = count, now
                self.store.progress_acquisition(job.id, stage, count, total, rate)
                last_update = now

        try:
            if event.is_set():
                raise AcquisitionCancelled("acquisition cancelled")
            if specification.password_required and password is None:
                raise StoreError("Requeue this archive and re-enter its password after a service restart.")
            if self.acquisition_guard:
                self.acquisition_guard(specification)
            options = {"workspace": specification.workspace, "limits": specification.limits,
                       "cancel": event, "progress": progress}
            if isinstance(specification, ArchiveJobSpec):
                if any(SourceSnapshot.from_path(item.path) != item for item in (specification.archive, *specification.volumes)):
                    raise StoreError("archive changed while queued")
                start("extracting")
                result = acquire_archive(specification.archive.path, backend=specification.backend, password=password,
                                         volumes=tuple(item.path for item in specification.volumes), **options)
            else:
                start("downloading")
                result = acquire_url(specification.url, filename=specification.filename, backend=specification.backend,
                                     allow_network=self.allow_acquisition_network and specification.allow_network,
                                     parts=specification.parts, options=specification.options, **options)
                if specification.extract:
                    download = result
                    start("extracting")
                    paths = {item.path.name: item.path for item in download.files}
                    result = acquire_archive(paths[specification.filename], password=password,
                                             volumes=tuple(paths[part.filename] for part in specification.parts), **options)
        except AcquisitionCancelled as exc:
            self.store.finish_acquisition(job.id, "cancelled", download=download, error=str(exc))
        except Exception as exc:
            error = str(exc) if isinstance(exc, BatchMuxerError) else f"acquisition failed ({type(exc).__name__})"
            self.store.finish_acquisition(job.id, "failed", download=download, error=f"{stage.capitalize()}: {error}")
        else:
            self.store.finish_acquisition(job.id, "succeeded", result=result, download=download)

    def cancel_acquisition(self, identifier: UUID) -> AcquisitionJob:
        job = self.store.cancel_acquisition(identifier)
        with self.lock:
            if job.state == "cancelled":
                self.acquisition_passwords.pop(identifier, None)
            if identifier in self.active_acquisitions:
                self.active_acquisitions[identifier].set()
        return job

    def stop(self) -> None:
        self.stop_event.set()
        with self.lock:
            for event in (*self.active.values(), *self.active_acquisitions.values()):
                event.set()
        for thread in self.threads:
            thread.join(timeout=40)
        if any(thread.is_alive() for thread in self.threads):
            raise StoreError("worker shutdown timed out; keep scheduler lock until process exits")
        self.threads.clear()
        self.acquisition_passwords.clear()
        if self.service_lock:
            self.service_lock.close()
            self.service_lock = None
