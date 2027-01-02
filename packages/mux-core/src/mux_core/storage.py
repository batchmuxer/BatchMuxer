"""SQLite persistence and transactional job lifecycle."""
from __future__ import annotations

import os
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import BigInteger, Boolean, ForeignKey, Integer, String, Text, URL, create_engine, event, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from .acquisition import AcquisitionResult
from .acquisition_jobs import ACQUISITION_SPEC, AcquisitionJob, AcquisitionSpec, ArchiveJobSpec
from .drafts import DraftSettings, SessionDraft
from .errors import DraftConflict, StoreError
from .execution import JobResult, Progress
from .inspection import Inspection
from .models import Contract, MuxPlan, PlanApproval
from .planning import approve_plan, plan_digest, require_approved_plan
from .selection import SelectionTemplate

JobState = Literal["queued", "running", "succeeded", "failed", "cancelled"]
FINISHED_STATES = ("succeeded", "failed", "cancelled")


def _now() -> str:
    return datetime.now(UTC).isoformat()


class Base(DeclarativeBase):
    pass


class InspectionRow(Base):
    __tablename__ = "inspections"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    document: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String(40))


class TemplateRow(Base):
    __tablename__ = "templates"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    document: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String(40))


class PlanRow(Base):
    __tablename__ = "plans"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    session_id: Mapped[str] = mapped_column(String(36))
    digest: Mapped[str] = mapped_column(String(64))
    document: Mapped[str] = mapped_column(Text)
    approval: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String(40))


class DraftRow(Base):
    __tablename__ = "session_drafts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer)
    document: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[str] = mapped_column(String(40))


class DraftPlanRow(Base):
    __tablename__ = "draft_plans"
    plan_id: Mapped[str] = mapped_column(ForeignKey("plans.id"), primary_key=True)
    draft_id: Mapped[str] = mapped_column(ForeignKey("session_drafts.id"))
    revision: Mapped[int] = mapped_column(Integer)


class JobRow(Base):
    __tablename__ = "jobs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    plan_id: Mapped[str] = mapped_column(ForeignKey("plans.id"))
    output_job_id: Mapped[str] = mapped_column(String(36))
    output_path: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(String(20))
    stage: Mapped[str] = mapped_column(String(40))
    progress: Mapped[int] = mapped_column(Integer)
    message: Mapped[str] = mapped_column(Text)
    cancel_requested: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[str] = mapped_column(String(40))
    result: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    history_cleared: Mapped[bool] = mapped_column(Boolean, default=False)
    operation: Mapped[str] = mapped_column(String(20), default="mux")


class AcquisitionRow(Base):
    __tablename__ = "acquisition_jobs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    kind: Mapped[str] = mapped_column(String(10))
    label: Mapped[str] = mapped_column(Text)
    workspace: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(String(20))
    stage: Mapped[str] = mapped_column(String(20))
    completed_bytes: Mapped[int] = mapped_column(BigInteger)
    total_bytes: Mapped[int | None] = mapped_column(BigInteger)
    bytes_per_second: Mapped[int | None] = mapped_column(BigInteger)
    specification: Mapped[str | None] = mapped_column(Text)
    result: Mapped[str | None] = mapped_column(Text)
    download: Mapped[str | None] = mapped_column(Text)
    cancel_requested: Mapped[bool] = mapped_column(Boolean)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[str] = mapped_column(String(40))
    history_cleared: Mapped[bool] = mapped_column(Boolean, default=False)


class StoredTemplate(Contract):
    id: UUID
    template: SelectionTemplate
    created_at: datetime


class StoredPlan(Contract):
    plan: MuxPlan
    digest: str
    approval: PlanApproval | None = None
    created_at: datetime


class JobRecord(Contract):
    id: UUID
    plan_id: UUID
    output_job_id: UUID
    output_path: Path
    state: JobState
    stage: str
    progress: int
    message: str
    cancel_requested: bool
    created_at: datetime
    updated_at: datetime
    result: JobResult | None = None
    error: str | None = None
    operation: Literal["mux", "extract", "metadata"] = "mux"


def _plan(row: PlanRow) -> StoredPlan:
    plan = MuxPlan.model_validate_json(row.document)
    if plan_digest(plan) != row.digest:
        raise StoreError("stored plan integrity mismatch")
    approval = PlanApproval.model_validate_json(row.approval) if row.approval else None
    if approval and (approval.plan_id != plan.id or approval.digest != row.digest):
        raise StoreError("stored approval does not match plan")
    return StoredPlan(plan=plan, digest=row.digest, approval=approval, created_at=row.created_at)


def _draft_row(db: Session, identifier: UUID | str, revision: int | None = None) -> DraftRow:
    row = db.get(DraftRow, str(identifier))
    if row is None:
        raise StoreError("session draft not found")
    if revision is not None and revision != row.revision:
        raise DraftConflict("session draft changed; reload the current revision")
    return row


def _draft(row: DraftRow) -> SessionDraft:
    return SessionDraft(id=row.id, revision=row.revision, settings=DraftSettings.model_validate_json(row.document),
                        updated_at=row.updated_at)


def _check_plan_revision(db: Session, plan_id: UUID) -> None:
    bound = db.get(DraftPlanRow, str(plan_id))
    if bound:
        _draft_row(db, bound.draft_id, bound.revision)


def _job(row: JobRow) -> JobRecord:
    return JobRecord(id=row.id, plan_id=row.plan_id, output_job_id=row.output_job_id, output_path=row.output_path,
                     state=row.state, stage=row.stage, progress=row.progress, message=row.message,
                     cancel_requested=row.cancel_requested, created_at=row.created_at, updated_at=row.updated_at,
                     result=JobResult.model_validate_json(row.result) if row.result else None, error=row.error,
                     operation=row.operation)


def _acquisition(row: AcquisitionRow | None) -> AcquisitionJob:
    if row is None:
        raise StoreError("acquisition job not found")
    return AcquisitionJob(id=row.id, kind=row.kind, label=row.label, workspace=row.workspace, state=row.state,
                          stage=row.stage, completed_bytes=row.completed_bytes, total_bytes=row.total_bytes,
                          bytes_per_second=row.bytes_per_second,
                          created_at=row.created_at, updated_at=row.updated_at, cancel_requested=row.cancel_requested,
                          error=row.error, result=AcquisitionResult.model_validate_json(row.result) if row.result else None,
                          download=AcquisitionResult.model_validate_json(row.download) if row.download else None)


class Store:
    def __init__(self, path: str | Path, *, on_queue_change: Callable[[], None] | None = None):
        self.path = Path(path).expanduser().absolute()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.resolve() != self.path:
            raise StoreError("database path must not be a symlink alias")
        try:
            descriptor = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(descriptor)
        self.engine = create_engine(URL.create("sqlite", database=str(self.path)),
                                    connect_args={"timeout": 15, "check_same_thread": False})

        @event.listens_for(self.engine, "connect")
        def configure(connection, _):
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=15000")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()

        config = Config()
        config.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
        with self.engine.begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)

        if on_queue_change is not None:
            queue_models = (JobRow, AcquisitionRow)

            @event.listens_for(self.sessions, "before_flush")
            def queue_flush(session, _context, _instances):
                if any(isinstance(row, queue_models) for row in (*session.new, *session.dirty, *session.deleted)):
                    session.info["queue_changed"] = True

            @event.listens_for(self.sessions, "do_orm_execute")
            def queue_update(execution):
                if execution.is_update and execution.bind_mapper is not None and execution.bind_mapper.class_ in queue_models:
                    execution.session.info["queue_changed"] = True

            @event.listens_for(self.sessions, "after_commit")
            def queue_commit(session):
                if session.info.pop("queue_changed", False):
                    on_queue_change()

    def close(self) -> None:
        self.engine.dispose()

    def save_inspection(self, inspection: Inspection) -> Inspection:
        inspection = Inspection.model_validate_json(inspection.model_dump_json())
        with self.sessions.begin() as db:
            current = db.get(InspectionRow, str(inspection.session.id))
            if current:
                if current.document != inspection.model_dump_json():
                    raise StoreError("inspection ID already exists with different contents")
            else:
                db.add(InspectionRow(id=str(inspection.session.id), document=inspection.model_dump_json(), created_at=_now()))
        return inspection

    def get_inspection(self, identifier: UUID) -> Inspection:
        with self.sessions() as db:
            row = db.get(InspectionRow, str(identifier))
            if not row:
                raise StoreError("session not found")
            return Inspection.model_validate_json(row.document)

    def inspections(self) -> tuple[Inspection, ...]:
        with self.sessions() as db:
            rows = db.scalars(select(InspectionRow).order_by(InspectionRow.created_at.desc())).all()
            return tuple(Inspection.model_validate_json(r.document) for r in rows)

    def create_draft(self, settings: DraftSettings) -> SessionDraft:
        settings = DraftSettings.model_validate_json(settings.model_dump_json())
        with self.sessions.begin() as db:
            row = DraftRow(id=str(uuid4()), revision=1, document=settings.model_dump_json(), updated_at=_now())
            db.add(row)
            return _draft(row)

    def get_draft(self, identifier: UUID, revision: int | None = None) -> SessionDraft:
        with self.sessions() as db:
            return _draft(_draft_row(db, identifier, revision))

    def drafts(self) -> tuple[SessionDraft, ...]:
        with self.sessions() as db:
            rows = db.scalars(select(DraftRow).order_by(DraftRow.updated_at.desc(), DraftRow.id)).all()
            return tuple(_draft(row) for row in rows)

    def update_draft(self, identifier: UUID, revision: int, settings: DraftSettings) -> SessionDraft:
        settings = DraftSettings.model_validate_json(settings.model_dump_json())
        with self.sessions.begin() as db:
            db.connection().exec_driver_sql("BEGIN IMMEDIATE")
            row = _draft_row(db, identifier, revision)
            previous = _draft(row).settings
            source_changed = (settings.name, settings.kind, settings.sources, settings.match_options) != (
                previous.name, previous.kind, previous.sources, previous.match_options)
            if source_changed and settings.inspection_id == previous.inspection_id:
                settings = settings.model_copy(update={"inspection_id": None, "template_id": None,
                    "reference": None, "choices": (), "overrides": ()})
            if settings != previous:
                row.revision += 1
                row.document = settings.model_dump_json()
                row.updated_at = _now()
            return _draft(row)

    def save_template(self, template: SelectionTemplate) -> StoredTemplate:
        template = SelectionTemplate.model_validate_json(template.model_dump_json())
        identifier, timestamp = uuid4(), _now()
        with self.sessions.begin() as db:
            db.add(TemplateRow(id=str(identifier), document=template.model_dump_json(), created_at=timestamp))
        return StoredTemplate(id=identifier, template=template, created_at=timestamp)

    def get_template(self, identifier: UUID) -> StoredTemplate:
        with self.sessions() as db:
            row = db.get(TemplateRow, str(identifier))
            if row is None:
                raise StoreError("template not found")
            return StoredTemplate(id=row.id, template=SelectionTemplate.model_validate_json(row.document), created_at=row.created_at)

    def templates(self) -> tuple[StoredTemplate, ...]:
        with self.sessions() as db:
            rows = db.scalars(select(TemplateRow).order_by(TemplateRow.created_at.desc())).all()
            return tuple(StoredTemplate(id=r.id, template=SelectionTemplate.model_validate_json(r.document), created_at=r.created_at) for r in rows)

    def save_plan(self, plan: MuxPlan, *, draft: SessionDraft | None = None) -> StoredPlan:
        plan = MuxPlan.model_validate_json(plan.model_dump_json())
        digest = plan_digest(plan)
        with self.sessions.begin() as db:
            db.connection().exec_driver_sql("BEGIN IMMEDIATE")
            if draft:
                _draft_row(db, draft.id, draft.revision)
            row = db.get(PlanRow, str(plan.id))
            if row:
                if row.digest != digest:
                    raise StoreError("immutable plan ID is already bound to different content")
                if draft:
                    binding = db.get(DraftPlanRow, str(plan.id))
                    if not binding or (binding.draft_id, binding.revision) != (str(draft.id), draft.revision):
                        raise StoreError("plan ID is already bound outside this draft revision")
            else:
                row = PlanRow(id=str(plan.id), session_id=str(plan.session_id), digest=digest,
                              document=plan.model_dump_json(), approval=None, created_at=_now())
                db.add(row)
                if draft:
                    db.flush()
                    db.add(DraftPlanRow(plan_id=row.id, draft_id=str(draft.id), revision=draft.revision))
            return _plan(row)

    def get_plan(self, identifier: UUID) -> StoredPlan:
        with self.sessions() as db:
            row = db.get(PlanRow, str(identifier))
            if row is None:
                raise StoreError("plan not found")
            return _plan(row)

    def plans(self) -> tuple[StoredPlan, ...]:
        with self.sessions() as db:
            return tuple(_plan(r) for r in db.scalars(select(PlanRow).order_by(PlanRow.created_at.desc())))

    def approve(self, identifier: UUID, *, digest: str, approved_by: str, confirm: bool) -> StoredPlan:
        with self.sessions.begin() as db:
            db.connection().exec_driver_sql("BEGIN IMMEDIATE")
            row = db.get(PlanRow, str(identifier))
            if not row:
                raise StoreError("plan not found")
            stored = _plan(row)
            if digest != stored.digest or confirm is not True:
                raise StoreError("review and confirm the exact plan digest")
            _check_plan_revision(db, identifier)
            if stored.approval:
                return stored
            approval = approve_plan(stored.plan, approved_by=approved_by, confirm=True)
            row.approval = approval.model_dump_json()
            return _plan(row)

    def enqueue(self, identifier: UUID) -> tuple[JobRecord, ...]:
        with self.sessions.begin() as db:
            db.connection().exec_driver_sql("BEGIN IMMEDIATE")
            row = db.get(PlanRow, str(identifier))
            if not row:
                raise StoreError("plan not found")
            stored = _plan(row)
            if not stored.approval:
                raise StoreError("plan must be explicitly approved before enqueue")
            existing = db.scalars(select(JobRow).where(JobRow.plan_id == str(identifier))).all()
            if existing:
                return tuple(_job(r) for r in existing)
            _check_plan_revision(db, identifier)
            require_approved_plan(stored.plan, stored.approval)
            timestamp = _now()
            records = []
            for job in stored.plan.jobs:
                operation = "metadata" if job.metadata_edit else "extract" if job.extract else "mux"
                r = JobRow(id=str(uuid4()), plan_id=str(identifier), output_job_id=str(job.id), output_path=str(job.output_path),
                           state="queued", stage="queued", progress=0, message="Waiting for worker",
                           cancel_requested=False, created_at=timestamp, updated_at=timestamp, result=None, error=None,
                           operation=operation)
                db.add(r)
                records.append(_job(r))
            try:
                db.flush()
            except IntegrityError as exc:
                raise StoreError("plan already enqueued or output destination reserved by another job") from exc
            return tuple(records)

    def jobs(self) -> tuple[JobRecord, ...]:
        with self.sessions() as db:
            rows = select(JobRow).where(JobRow.history_cleared.is_(False)).order_by(JobRow.created_at.desc(), JobRow.id)
            return tuple(_job(r) for r in db.scalars(rows))

    def clear_history(self, jobs: tuple[UUID, ...], acquisitions: tuple[UUID, ...]) -> int:
        cleared = 0
        with self.sessions.begin() as db:
            for model, identifiers in ((JobRow, jobs), (AcquisitionRow, acquisitions)):
                for start in range(0, len(identifiers), 500):
                    batch = [str(identifier) for identifier in identifiers[start:start + 500]]
                    result = db.execute(update(model).where(model.id.in_(batch), model.history_cleared.is_(False),
                                       model.state.in_(FINISHED_STATES)).values(history_cleared=True))
                    cleared += result.rowcount
        return cleared

    def get_job(self, identifier: UUID) -> JobRecord:
        with self.sessions() as db:
            row = db.get(JobRow, str(identifier))
            if row is None:
                raise StoreError("job not found")
            return _job(row)

    def claim(self) -> JobRecord | None:
        with self.sessions.begin() as db:
            identifier = db.scalar(select(JobRow.id).where(JobRow.state == "queued").order_by(JobRow.created_at, JobRow.id).limit(1))
            if identifier is None:
                return None
            result = db.execute(update(JobRow).where(JobRow.id == identifier, JobRow.state == "queued")
                                .values(state="running", stage="starting", message="Worker claimed job", updated_at=_now()))
            if result.rowcount != 1:
                return None
            return _job(db.get(JobRow, identifier))

    def progress(self, identifier: UUID, progress: Progress) -> None:
        with self.sessions.begin() as db:
            db.execute(update(JobRow).where(JobRow.id == str(identifier), JobRow.state == "running")
                       .values(stage=progress.stage, progress=min(progress.percent, 99), message=progress.message, updated_at=_now()))

    def finish(self, identifier: UUID, result: JobResult | None, *, error: str | None = None) -> None:
        with self.sessions.begin() as db:
            row = db.get(JobRow, str(identifier))
            if row is None or row.state != "running":
                raise StoreError("job is not running")
            if result and (str(result.run_id) != row.id or str(result.plan_id) != row.plan_id or
                           str(result.job_id) != row.output_job_id or str(result.output_path) != row.output_path):
                raise StoreError("worker result does not belong to claimed job")
            row.state = result.state if result else "failed"
            row.stage = row.state
            row.progress = 100 if row.state == "succeeded" else row.progress
            row.error = result.error if result else error or "interrupted"
            row.message = row.error or "Output published"
            row.result = result.model_dump_json() if result else None
            row.updated_at = _now()

    def cancel(self, identifier: UUID) -> JobRecord:
        with self.sessions.begin() as db:
            row = db.get(JobRow, str(identifier))
            if row is None:
                raise StoreError("job not found")
            if row.state == "queued":
                # Conditional update prevents racing a claim.
                db.execute(update(JobRow).where(JobRow.id == str(identifier), JobRow.state == "queued")
                           .values(state="cancelled", stage="cancelled", cancel_requested=True,
                                   message="Cancelled before start", updated_at=_now()))
                db.refresh(row)
            if row.state == "running":
                db.execute(update(JobRow).where(JobRow.id == str(identifier), JobRow.state == "running")
                           .values(cancel_requested=True, message="Cancellation requested", updated_at=_now()))
                db.refresh(row)
            return _job(row)

    def recover_interrupted(self) -> int:
        with self.sessions.begin() as db:
            result = db.execute(update(JobRow).where(JobRow.state == "running")
                                .values(state="failed", stage="failed", message="Interrupted by service restart",
                                        error="Worker interrupted; inspect destination before replanning", updated_at=_now()))
            return result.rowcount

    def enqueue_acquisition(self, specification: AcquisitionSpec) -> AcquisitionJob:
        job, = self.enqueue_acquisitions((specification,))
        return job

    def enqueue_acquisitions(self, specifications: tuple[AcquisitionSpec, ...]) -> tuple[AcquisitionJob, ...]:
        jobs = []
        with self.sessions.begin() as db:
            for item in specifications:
                specification = ACQUISITION_SPEC.validate_json(ACQUISITION_SPEC.dump_json(item))
                label = specification.archive.path.name if isinstance(specification, ArchiveJobSpec) else specification.filename
                timestamp = _now()
                row = AcquisitionRow(id=str(uuid4()), kind=specification.kind, label=label, workspace=str(specification.workspace),
                                     state="queued", stage="queued", completed_bytes=0, total_bytes=None,
                                     specification=specification.model_dump_json(), cancel_requested=False,
                                     created_at=timestamp, updated_at=timestamp, result=None, download=None, error=None)
                db.add(row)
                jobs.append(_acquisition(row))
        return tuple(jobs)

    def acquisitions(self) -> tuple[AcquisitionJob, ...]:
        with self.sessions() as db:
            rows = db.scalars(select(AcquisitionRow).where(AcquisitionRow.history_cleared.is_(False))
                              .order_by(AcquisitionRow.created_at.desc(), AcquisitionRow.id)).all()
            return tuple(_acquisition(row) for row in rows)

    def get_acquisition(self, identifier: UUID) -> AcquisitionJob:
        with self.sessions() as db:
            return _acquisition(db.get(AcquisitionRow, str(identifier)))

    def claim_acquisition(self) -> tuple[AcquisitionJob, AcquisitionSpec] | None:
        with self.sessions.begin() as db:
            db.connection().exec_driver_sql("BEGIN IMMEDIATE")
            row = db.scalar(select(AcquisitionRow).where(AcquisitionRow.state == "queued")
                            .order_by(AcquisitionRow.created_at, AcquisitionRow.id).limit(1))
            if row is None:
                return None
            if row.specification is None:
                raise StoreError("queued acquisition is missing its request")
            row.state, row.stage, row.updated_at = "running", "starting", _now()
            return _acquisition(row), ACQUISITION_SPEC.validate_json(row.specification)

    def progress_acquisition(self, identifier: UUID, stage: str, count: int, total: int | None,
                             speed: int | None = None) -> None:
        with self.sessions.begin() as db:
            db.execute(update(AcquisitionRow).where(AcquisitionRow.id == str(identifier), AcquisitionRow.state == "running")
                       .values(stage=stage, completed_bytes=count, total_bytes=total, bytes_per_second=speed, updated_at=_now()))

    def finish_acquisition(self, identifier: UUID, state: Literal["succeeded", "failed", "cancelled"], *,
                           result: AcquisitionResult | None = None, download: AcquisitionResult | None = None,
                           error: str | None = None) -> None:
        with self.sessions.begin() as db:
            row = db.get(AcquisitionRow, str(identifier))
            if row is None or row.state != "running":
                raise StoreError("acquisition job is not running")
            row.state, row.stage, row.updated_at = state, state, _now()
            row.bytes_per_second = None
            row.specification = None
            row.result = result.model_dump_json() if result else None
            row.download = download.model_dump_json() if download else None
            row.error = error
            if result:
                row.completed_bytes = sum(source.size for source in result.files)
                row.total_bytes = row.completed_bytes

    def cancel_acquisition(self, identifier: UUID) -> AcquisitionJob:
        with self.sessions.begin() as db:
            db.connection().exec_driver_sql("BEGIN IMMEDIATE")
            row = db.get(AcquisitionRow, str(identifier))
            if row is None:
                raise StoreError("acquisition job not found")
            if row.state in ("queued", "running"):
                row.cancel_requested, row.updated_at = True, _now()
                if row.state == "queued":
                    row.state, row.stage, row.specification = "cancelled", "cancelled", None
            return _acquisition(row)

    def recover_acquisitions(self) -> None:
        with self.sessions.begin() as db:
            db.execute(update(AcquisitionRow).where(AcquisitionRow.state == "running")
                       .values(state="failed", stage="failed", specification=None, bytes_per_second=None, updated_at=_now(),
                               error="Acquisition interrupted by service restart; inspect staging separately"))
