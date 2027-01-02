"""Authenticated local/headless BatchMuxer service."""
from __future__ import annotations

import hmac
import os
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID, uuid5

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field, SecretStr, ValidationError

from mux_core import __version__
from mux_core.acquisition import (AcquisitionLimits, ArchiveBackend, AriaOptions, DownloadSource, URLBackend,
                                  acquire_archive, acquire_local, acquire_url, validate_archive_volumes)
from mux_core.acquisition_jobs import AcquisitionJob, AcquisitionSpec, ArchiveJobSpec, URLJobSpec
from mux_core.backends import discover_tools
from mux_core.drafts import DraftAttachment, DraftSettings, SessionDraft, WorkspaceDocument, WorkspaceSettings, draft_inventory
from mux_core.errors import BatchMuxerError, DraftConflict, StoreError
from mux_core.inspection import Inspection, inspect_inventory, inspect_session
from mux_core.matching import EpisodeKey, MatchOptions
from mux_core.metadata import MetadataBundle, TVmazeImportOptions, apply_tvmaze_metadata, search_tvmaze, tvmaze_metadata
from mux_core.models import Contract, ExternalAttachment, SessionKind, SourceSnapshot, TrackChoice
from mux_core.output import OutputNaming, OutputPreview, materialize_plan, preview_outputs
from mux_core.scheduler import Scheduler
from mux_core.selection import EpisodeOverride, SeasonAmbiguityPolicy, SelectionPreview, SelectionTemplate, TrackRule, derive_template, preview_selection, resolve_choices
from mux_core.metadata_edit import FileMetadataChanges, MetadataInventory, inspect_metadata, prepare_metadata_plan
from mux_core.storage import FINISHED_STATES, JobRecord, Store, StoredPlan
from mux_core.track_options import OPTIONS
from .config import RootGuard, Settings
from .queue_events import QueueEvents


class QueueSnapshot(Contract):
    jobs: tuple[JobRecord, ...]
    acquisitions: tuple[AcquisitionJob, ...]


class Health(Contract):
    status: str
    version: str
    phase: str


class LocalRequest(Contract):
    paths: tuple[Path, ...] = Field(min_length=1)
    recursive: bool = True


class DesktopSelection(Contract):
    paths: tuple[Path, ...] = Field(min_length=1, max_length=4096)
    directories: bool = False


class MediaEntry(Contract):
    path: Path
    kind: Literal["directory", "file"]


class MediaListing(Contract):
    path: Path | None
    parent: Path | None
    entries: tuple[MediaEntry, ...]
    next_offset: int | None = None


class ArchiveRequest(Contract):
    path: Path
    volumes: tuple[Path, ...] = Field(default=(), max_length=99)
    password: SecretStr | None = None
    workspace: Path
    backend: ArchiveBackend = "auto"
    limits: AcquisitionLimits = Field(default_factory=AcquisitionLimits)


class URLRequest(Contract):
    url: str
    filename: str
    workspace: Path
    backend: URLBackend = "auto"
    allow_network: bool = False
    limits: AcquisitionLimits = Field(default_factory=AcquisitionLimits)
    options: AriaOptions | None = None


class BackgroundURLRequest(URLRequest):
    extract: bool = False
    parts: tuple[DownloadSource, ...] = Field(default=(), max_length=99)
    password: SecretStr | None = None


class BatchAcquisitionRequest(Contract):
    archives: tuple[ArchiveRequest, ...] = Field(default=(), max_length=30)
    downloads: tuple[BackgroundURLRequest, ...] = Field(default=(), max_length=30)


class SessionRequest(Contract):
    name: str
    kind: SessionKind
    paths: tuple[Path, ...] = Field(min_length=1)
    recursive: bool = True
    options: MatchOptions = Field(default_factory=MatchOptions)


class TemplateRequest(Contract):
    session_id: UUID
    name: str
    reference: EpisodeKey | None = None
    choices: tuple[TrackChoice, ...] = Field(min_length=1)


class PreviewRequest(Contract):
    session_id: UUID
    template_id: UUID
    overrides: tuple[EpisodeOverride, ...] = ()
    season_policies: tuple[SeasonAmbiguityPolicy, ...] = ()


class AttachmentRequest(Contract):
    path: Path
    name: str
    mime_type: str
    description: str | None = None


class OutputRequest(Contract):
    output_dir: Path
    metadata: MetadataBundle | None = None
    pattern: str | None = None
    naming: OutputNaming | None = None
    attachments: tuple[AttachmentRequest, ...] = ()


class PlanRequest(PreviewRequest, OutputRequest):
    pass


class WorkspaceSelectionRequest(Contract):
    inspection_id: UUID
    reference: EpisodeKey | None = None
    single: bool = False
    choices: tuple[TrackChoice, ...] = Field(min_length=1)
    overrides: tuple[EpisodeOverride, ...] = ()
    season_policies: tuple[SeasonAmbiguityPolicy, ...] = ()


class WorkspaceSelection(Contract):
    preview: SelectionPreview
    rules: tuple[TrackRule, ...]


class WorkspaceOutputRequest(WorkspaceSelectionRequest, OutputRequest):
    pass


class ApprovalRequest(Contract):
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    approved_by: str = Field(min_length=1, max_length=250)
    confirm: bool = False


class MetadataRequest(Contract):
    session_id: UUID
    show_id: int = Field(gt=0)
    allow_network: bool = False


class MetadataFileLookup(Contract):
    show_id: int = Field(gt=0)
    episodes: tuple[EpisodeKey, ...] = Field(min_length=1, max_length=2000)
    allow_network: bool = False


class MetadataInspectionRequest(Contract):
    paths: tuple[Path, ...] = Field(min_length=1)
    recursive: bool = True


class MetadataPlanRequest(Contract):
    destination: Path
    changes: tuple[FileMetadataChanges, ...] = Field(min_length=1)


class TVmazeApplyRequest(Contract):
    current: MetadataBundle
    retrieved: MetadataBundle
    options: TVmazeImportOptions


class DraftRevision(Contract):
    revision: int = Field(ge=1)


class DraftUpdate(DraftRevision):
    settings: DraftSettings


class DraftInspection(Contract):
    draft: SessionDraft
    inspection: Inspection


class ImportedWorkspace(Contract):
    draft: SessionDraft
    inspection: Inspection | None = None


def create_app(settings: Settings | None = None, *, worker_executor=None) -> FastAPI:
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app):
        scheduler = store = None
        try:
            if settings.token and settings.roots:
                if len(settings.token) < 16:
                    raise StoreError("BATCHMUXER_TOKEN must be at least 16 characters")
                guard = RootGuard(settings)
                guard.data.mkdir(parents=True, exist_ok=True, mode=0o700)
                app.state.queue_events = QueueEvents()
                store = Store(guard.data / "batchmuxer.sqlite", on_queue_change=app.state.queue_events.notify)
                kwargs = {"executor": worker_executor} if worker_executor is not None else {}

                def acquisition_paths(specification: AcquisitionSpec) -> None:
                    guard.path(specification.workspace)
                    if isinstance(specification, ArchiveJobSpec):
                        for source in (specification.archive, *specification.volumes):
                            guard.path(source.path)

                scheduler = Scheduler(store, guard.data / "artifacts", workers=settings.workers, guard=guard.plan,
                                      acquisition_guard=acquisition_paths, allow_acquisition_network=settings.allow_network, **kwargs)
                app.state.store, app.state.guard, app.state.scheduler = store, guard, scheduler
                scheduler.start()
            yield
        finally:
            if scheduler:
                scheduler.stop()
            if store:
                store.close()

    app = FastAPI(title="BatchMuxer", version=__version__, lifespan=lifespan)

    def authorized(authorization: Annotated[str | None, Header()] = None) -> None:
        if not settings.token or not settings.roots or not hasattr(app.state, "store"):
            raise HTTPException(503, "Configure token, authorized media roots and service data directory")
        if not authorization or not hmac.compare_digest(authorization.encode(), ("Bearer " + settings.token).encode()):
            raise HTTPException(401, "Authentication required", headers={"WWW-Authenticate": "Bearer"})

    auth = [Depends(authorized)]

    if settings.desktop_key:
        app.add_middleware(CORSMiddleware, allow_origins=["tauri://localhost", "http://tauri.localhost", "https://tauri.localhost"],
                           allow_methods=["GET", "POST"], allow_headers=["Authorization", "Content-Type"])

        @app.post("/api/desktop/selection", dependencies=auth, include_in_schema=False)
        def desktop_selection(selection: DesktopSelection, x_batchmuxer_desktop_key: Annotated[str, Header()] = ""):
            if not hmac.compare_digest(x_batchmuxer_desktop_key.encode(), settings.desktop_key.encode()):
                raise HTTPException(403, "Native file selection is required")
            return guard().add_desktop_paths(selection.paths, directories=selection.directories)

    @app.middleware("http")
    async def response_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        elif request.url.path == "/":
            response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
        return response

    @app.exception_handler(BatchMuxerError)
    def expected(_request: Request, exc: BatchMuxerError):
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @app.exception_handler(DraftConflict)
    def revision_conflict(_request: Request, exc: DraftConflict):
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.exception_handler(ValidationError)
    def invalid(_request: Request, exc: ValidationError):
        return JSONResponse(status_code=422, content={"detail": str(exc)[:2000]})

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError):
        if request.url.path.startswith("/api/acqui"):
            return JSONResponse(status_code=422, content={"detail": [
                {"loc": error["loc"], "msg": error["msg"], "type": error["type"]} for error in exc.errors()
            ]})
        return await request_validation_exception_handler(request, exc)

    @app.exception_handler(OSError)
    def filesystem(_request: Request, exc: OSError):
        return JSONResponse(status_code=400, content={"detail": "Filesystem operation failed: " + str(exc)[:1000]})

    def store() -> Store:
        return app.state.store

    def guard() -> RootGuard:
        return app.state.guard

    def check_inspection(inspection):
        for source in inspection.session.sources:
            guard().path(source.path)
        return inspection

    def check_draft(settings: DraftSettings) -> DraftSettings:
        root_guard = guard()
        for group in settings.sources:
            for path in (*group.paths, *group.excluded):
                root_guard.path(path)
        for option in (*settings.match_options.assignments, *settings.match_options.primaries):
            root_guard.path(option.source_path)
        for choice in settings.choices:
            root_guard.path(choice.source_path)
        for override in settings.overrides:
            for choice in (*override.additional_tracks, *(rule.replacement for rule in override.rules if rule.replacement)):
                root_guard.path(choice.source_path)
        for policy in settings.season_policies:
            for path in (*policy.preferred_paths, *policy.excluded_paths):
                root_guard.path(path)
        if settings.destination is not None:
            root_guard.path(settings.destination)
        for attachment in settings.attachments:
            root_guard.path(attachment.path)
        return settings

    def attachment_snapshot(attachment: AttachmentRequest | DraftAttachment) -> ExternalAttachment:
        return ExternalAttachment(source=SourceSnapshot.from_path(guard().path(attachment.path)), name=attachment.name,
                                  mime_type=attachment.mime_type, description=attachment.description)

    def visible(value, check):
        try:
            check(value)
            return True
        except StoreError:
            return False

    def check_template(template: SelectionTemplate) -> SelectionTemplate:
        for entry in template.reference_tracks:
            guard().path(entry.choice.source_path)
        return template

    def selection(request: PreviewRequest):
        inspection = check_inspection(store().get_inspection(request.session_id))
        template = check_template(store().get_template(request.template_id).template)
        for policy in request.season_policies:
            for path in (*policy.preferred_paths, *policy.excluded_paths):
                guard().path(path)
        selected = preview_selection(inspection.matches, template, request.overrides,
                                     inspection_warnings=inspection.warnings, season_policies=request.season_policies)
        return inspection, selected

    def current_selection(report: Inspection, *, reference: EpisodeKey | None, choices: tuple[TrackChoice, ...],
                          overrides: tuple[EpisodeOverride, ...],
                          season_policies: tuple[SeasonAmbiguityPolicy, ...]) -> WorkspaceSelection:
        for policy in season_policies:
            for path in (*policy.preferred_paths, *policy.excluded_paths):
                guard().path(path)
        selected, rules = resolve_choices(report.matches, name=report.session.name, reference=reference, choices=choices,
                                          overrides=overrides, inspection_warnings=report.warnings, season_policies=season_policies)
        return WorkspaceSelection(preview=selected, rules=rules)

    def scoped_inspection(report: Inspection, *, single: bool, reference: EpisodeKey | None) -> Inspection:
        if not single or report.session.kind != SessionKind.SERIES:
            return report
        if reference is None:
            raise StoreError("choose an episode for Single Mux")
        group = report.matches.group(reference)
        retained_issues = tuple(issue for issue in report.matches.issues if issue.episode == reference)
        paths = {asset.source.path for asset in group.assets}
        paths.update(issue.source_path for issue in retained_issues if issue.source_path is not None)
        sources = tuple(source for source in report.session.sources if source.path in paths)
        return Inspection(session=report.session.model_copy(update={"sources": sources}),
                          matches=report.matches.model_copy(update={"groups": (group,), "issues": retained_issues}),
                          warnings=tuple(warning for warning in report.warnings if warning.path in paths))

    def workspace_selection(request: WorkspaceSelectionRequest) -> tuple[Inspection, WorkspaceSelection]:
        report = check_inspection(store().get_inspection(request.inspection_id))
        report = scoped_inspection(report, single=request.single, reference=request.reference)
        result = current_selection(report, reference=request.reference, choices=request.choices,
                                   overrides=request.overrides, season_policies=request.season_policies)
        return report, result

    def output_attachments(request: OutputRequest | WorkspaceSettings) -> tuple[ExternalAttachment, ...]:
        if request.naming and request.naming.mode == "standalone":
            return ()
        return tuple(attachment_snapshot(attachment) for attachment in request.attachments)

    def output_rows(request: OutputRequest, report: Inspection, selected: SelectionPreview) -> tuple[OutputPreview, ...]:
        return preview_outputs(report, selected, output_dir=guard().path(request.output_dir), metadata=request.metadata,
                               pattern=request.pattern, naming=request.naming, attachments=output_attachments(request))

    @app.get("/health", response_model=Health, tags=["system"])
    def health() -> Health:
        return Health(status="ok", version=__version__, phase="mvp")

    @app.get("/api/config", dependencies=auth)
    def configuration():
        return {"roots": [str(p) for p in guard().roots], "workers": settings.workers, "allow_network": settings.allow_network,
                "allow_tvmaze": settings.allow_tvmaze, "version": __version__}

    @app.get("/api/tools", dependencies=auth)
    def tools():
        return discover_tools()

    @app.get("/api/files", dependencies=auth)
    def files(path: Path | None = None, directories_only: bool = False,
              offset: Annotated[int, Query(ge=0)] = 0,
              limit: Annotated[int, Query(ge=1, le=250)] = 100) -> MediaListing:
        root_guard = guard()
        parent = None
        if path is None:
            entries = [MediaEntry(path=p, kind="directory") for p in set(root_guard.roots)]
        else:
            path = root_guard.path(path)
            if not path.is_dir():
                raise StoreError("select an existing media directory")
            if path not in root_guard.roots:
                parent = root_guard.path(path.parent)
            entries = []
            with os.scandir(path) as children:
                for entry in children:
                    child = Path(entry.path)
                    if entry.is_symlink() or child.is_junction():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        entries.append(MediaEntry(path=child, kind="directory"))
                    elif not directories_only and entry.is_file(follow_symlinks=False):
                        entries.append(MediaEntry(path=child, kind="file"))
        entries.sort(key=lambda entry: (entry.kind, str(entry.path).casefold(), str(entry.path)))
        end = offset + limit
        return MediaListing(path=path, parent=parent, entries=tuple(entries[offset:end]),
                            next_offset=end if end < len(entries) else None)

    @app.post("/api/acquire/local", dependencies=auth)
    def local(request: LocalRequest):
        return acquire_local([guard().path(p) for p in request.paths], recursive=request.recursive)

    def acquisition_workspace(path: Path) -> Path:
        workspace = guard().path(path)
        if not workspace.is_dir():
            raise StoreError("Choose an existing directory for acquisition staging.")
        return workspace

    def archive_password(value: SecretStr | None) -> str | None:
        password = value.get_secret_value() if value is not None else None
        if password is not None and (not password or len(password) > 256 or any(c in password for c in "\x00\r\n")):
            raise StoreError("Archive passwords must be one line, up to 256 characters.")
        return password

    def archive_spec(request: ArchiveRequest) -> tuple[ArchiveJobSpec, str | None]:
        paths = tuple(guard().path(path) for path in (request.path, *request.volumes))
        validate_archive_volumes(paths)
        if any(not path.is_file() for path in paths):
            raise StoreError("Choose existing archive files.")
        password = archive_password(request.password)
        primary, *volumes = [SourceSnapshot.from_path(path) for path in paths]
        return (ArchiveJobSpec(kind="archive", workspace=acquisition_workspace(request.workspace),
                archive=primary, volumes=tuple(volumes), password_required=password is not None,
                backend=request.backend, limits=request.limits), password)

    def url_spec(request: BackgroundURLRequest) -> tuple[URLJobSpec, str | None]:
        if not settings.allow_network or not request.allow_network:
            raise StoreError("network acquisition disabled or not explicitly authorized")
        password = archive_password(request.password)
        if request.extract:
            validate_archive_volumes(tuple(Path(name) for name in (request.filename, *(part.filename for part in request.parts))))
        elif password is not None:
            raise StoreError("Select extraction before supplying an archive password.")
        spec = URLJobSpec(kind="url", **request.model_dump(exclude={"workspace", "password"}),
                          workspace=acquisition_workspace(request.workspace), password_required=password is not None)
        return spec, password

    @app.post("/api/acquire/archive", dependencies=auth)
    def archive(request: ArchiveRequest):
        spec, password = archive_spec(request)
        return acquire_archive(spec.archive.path, workspace=spec.workspace, backend=spec.backend, limits=spec.limits,
                               volumes=tuple(item.path for item in spec.volumes), password=password)

    @app.post("/api/acquire/url", dependencies=auth)
    def download(request: URLRequest):
        if not settings.allow_network or not request.allow_network:
            raise StoreError("network acquisition disabled or not explicitly authorized")
        return acquire_url(request.url, filename=request.filename, workspace=acquisition_workspace(request.workspace),
                           backend=request.backend, limits=request.limits, allow_network=True, options=request.options)

    @app.post("/api/acquisition-jobs/archive", dependencies=auth, status_code=202)
    def enqueue_archive(request: ArchiveRequest) -> AcquisitionJob:
        return app.state.scheduler.enqueue_acquisitions((archive_spec(request),))[0]

    @app.post("/api/acquisition-jobs/url", dependencies=auth, status_code=202)
    def enqueue_url(request: BackgroundURLRequest) -> AcquisitionJob:
        return app.state.scheduler.enqueue_acquisitions((url_spec(request),))[0]

    @app.post("/api/acquisition-jobs/batch", dependencies=auth, status_code=202)
    def enqueue_acquisition_batch(request: BatchAcquisitionRequest) -> tuple[AcquisitionJob, ...]:
        if not 1 <= len(request.archives) + len(request.downloads) <= 30:
            raise StoreError("Choose between one and 30 acquisition jobs.")
        entries = tuple(archive_spec(item) for item in request.archives) + tuple(url_spec(item) for item in request.downloads)
        return app.state.scheduler.enqueue_acquisitions(entries)

    @app.get("/api/acquisition-jobs", dependencies=auth)
    def acquisition_jobs() -> tuple[AcquisitionJob, ...]:
        return tuple(job for job in store().acquisitions() if visible(job.workspace, guard().path))

    @app.get("/api/acquisition-jobs/{identifier}", dependencies=auth)
    def acquisition_job(identifier: UUID) -> AcquisitionJob:
        job = store().get_acquisition(identifier)
        guard().path(job.workspace)
        return job

    @app.post("/api/acquisition-jobs/{identifier}/cancel", dependencies=auth)
    def cancel_acquisition(identifier: UUID) -> AcquisitionJob:
        acquisition_job(identifier)
        return app.state.scheduler.cancel_acquisition(identifier)

    @app.post("/api/acquisition-jobs/{identifier}/remove", dependencies=auth)
    def remove_acquisition(identifier: UUID):
        job = acquisition_job(identifier)
        if job.state not in FINISHED_STATES:
            raise StoreError("Cancel the acquisition before removing it.")
        return {"removed": bool(store().clear_history((), (identifier,)))}

    @app.get("/api/sessions", dependencies=auth)
    def sessions():
        return tuple(i for i in store().inspections() if visible(i, check_inspection))

    @app.post("/api/sessions", dependencies=auth)
    def new_session(request: SessionRequest):
        for option in (*request.options.assignments, *request.options.primaries):
            guard().path(option.source_path)
        report = inspect_session([guard().path(p) for p in request.paths], name=request.name,
                                 kind=request.kind, options=request.options, recursive=request.recursive)
        return store().save_inspection(check_inspection(report))

    @app.get("/api/sessions/{identifier}", dependencies=auth)
    def session(identifier: UUID):
        return check_inspection(store().get_inspection(identifier))

    @app.get("/api/drafts", dependencies=auth)
    def drafts() -> tuple[SessionDraft, ...]:
        return tuple(draft for draft in store().drafts() if visible(draft.settings, check_draft))

    @app.post("/api/drafts", dependencies=auth)
    def new_draft(settings: DraftSettings) -> SessionDraft:
        return store().create_draft(check_draft(settings))

    @app.get("/api/drafts/{identifier}", dependencies=auth)
    def draft(identifier: UUID) -> SessionDraft:
        value = store().get_draft(identifier)
        check_draft(value.settings)
        return value

    @app.post("/api/drafts/{identifier}/revise", dependencies=auth)
    def revise_draft(identifier: UUID, request: DraftUpdate) -> SessionDraft:
        check_draft(store().get_draft(identifier, request.revision).settings)
        return store().update_draft(identifier, request.revision, check_draft(request.settings))

    @app.post("/api/drafts/{identifier}/inspect", dependencies=auth)
    def inspect_draft(identifier: UUID, request: DraftRevision) -> DraftInspection:
        current = store().get_draft(identifier, request.revision)
        settings = check_draft(current.settings)
        inventory = draft_inventory(settings)
        if not inventory.files:
            detail = inventory.warnings[0].message if inventory.warnings else "Stage archives first and select playable media."
            raise StoreError(f"No supported media files were found. {detail}")
        report = inspect_inventory(inventory, name=settings.name, kind=settings.kind,
                                   options=settings.match_options)
        store().save_inspection(check_inspection(report))
        fresh_settings = settings.model_copy(update={"inspection_id": report.session.id, "template_id": None,
            "reference": None, "choices": (), "overrides": ()})
        updated = store().update_draft(identifier, request.revision, fresh_settings)
        return DraftInspection(draft=updated, inspection=report)

    @app.post("/api/drafts/{identifier}/plan", dependencies=auth)
    def draft_plan(identifier: UUID, request: DraftRevision) -> StoredPlan:
        current = store().get_draft(identifier, request.revision)
        settings = check_draft(current.settings)
        if not settings.inspection_id or not (settings.choices or settings.template_id) or settings.destination is None:
            raise StoreError("inspect source groups, select tracks and choose a destination before reviewing outputs")
        report = check_inspection(store().get_inspection(settings.inspection_id))
        inventory = draft_inventory(settings)
        if inventory.files != report.session.sources or inventory.warnings or report.session.kind != settings.kind:
            raise StoreError("draft source inventory changed; inspect sources again")
        if settings.template_id is not None:
            template = check_template(store().get_template(settings.template_id).template)
            report = scoped_inspection(report, single=settings.single, reference=template.reference_episode)
            selected = preview_selection(report.matches, template, settings.overrides, inspection_warnings=report.warnings,
                                         season_policies=settings.season_policies)
        else:
            report = scoped_inspection(report, single=settings.single, reference=settings.reference)
            selected = current_selection(report, reference=settings.reference, choices=settings.choices,
                                         overrides=settings.overrides, season_policies=settings.season_policies).preview
        plan = materialize_plan(report, selected, output_dir=settings.destination, metadata=settings.metadata,
                                pattern=settings.pattern, naming=settings.naming, attachments=output_attachments(settings))
        plan = plan.model_copy(update={"id": uuid5(current.id, f"{current.revision}:{plan.id}")})
        guard().plan(plan)
        return store().save_plan(plan, draft=current)

    @app.post("/api/workspace/import", dependencies=auth)
    def import_workspace(document: WorkspaceDocument) -> ImportedWorkspace:
        imported = check_draft(DraftSettings.model_validate(document.settings.model_dump()))
        report = None
        if imported.sources:
            inventory = draft_inventory(imported)
            if inventory.files or imported.match_options.expected_episodes:
                report = check_inspection(inspect_inventory(inventory, name=imported.name,
                                                            kind=imported.kind, options=imported.match_options))
                store().save_inspection(report)
                imported = imported.model_copy(update={"inspection_id": report.session.id})
        elif imported.choices or imported.overrides:
            raise StoreError("settings with track selections need their source paths")
        return ImportedWorkspace(draft=store().create_draft(imported), inspection=report)

    @app.post("/api/workspace/selection", dependencies=auth)
    def select_workspace(request: WorkspaceSelectionRequest) -> WorkspaceSelection:
        return workspace_selection(request)[1]

    @app.post("/api/workspace/output-preview", dependencies=auth)
    def preview_workspace_output(request: WorkspaceOutputRequest) -> tuple[OutputPreview, ...]:
        report, selected = workspace_selection(request)
        return output_rows(request, report, selected.preview)

    @app.get("/api/track-options", dependencies=auth)
    def track_options():
        return {name: asdict(option) for name, option in OPTIONS.items()}

    @app.get("/api/templates", dependencies=auth)
    def templates():
        return tuple(item for item in store().templates() if visible(item.template, check_template))

    @app.post("/api/templates", dependencies=auth)
    def new_template(request: TemplateRequest):
        report = check_inspection(store().get_inspection(request.session_id))
        value = derive_template(report.matches, name=request.name, reference=request.reference, choices=request.choices)
        return store().save_template(value)

    @app.post("/api/templates/import", dependencies=auth)
    def import_template(template: SelectionTemplate):
        return store().save_template(check_template(template))

    @app.post("/api/preview", dependencies=auth)
    def preview(request: PreviewRequest):
        return selection(request)[1]

    @app.get("/api/metadata/search", dependencies=auth)
    def metadata_search(q: str, allow_network: bool = False):
        if not settings.allow_tvmaze or not allow_network:
            raise StoreError("TVmaze is disabled or the request lacks lookup consent")
        return search_tvmaze(q, allow_network=True)

    @app.post("/api/metadata/resolve", dependencies=auth)
    def metadata_resolve(request: MetadataRequest):
        if not settings.allow_tvmaze or not request.allow_network:
            raise StoreError("TVmaze is disabled or the request lacks lookup consent")
        report = check_inspection(store().get_inspection(request.session_id))
        return tvmaze_metadata(request.show_id, tuple(g.episode for g in report.matches.groups if g.episode), allow_network=True)

    @app.post("/api/metadata/resolve-files", dependencies=auth)
    def metadata_resolve_files(request: MetadataFileLookup):
        if not settings.allow_tvmaze or not request.allow_network:
            raise StoreError("TVmaze is disabled or the request lacks lookup consent")
        episodes = {episode.sort_key: episode for episode in request.episodes}
        return tvmaze_metadata(request.show_id, tuple(episodes.values()), allow_network=True)

    @app.post("/api/metadata/apply-tvmaze", dependencies=auth)
    def apply_tvmaze(request: TVmazeApplyRequest) -> MetadataBundle:
        return apply_tvmaze_metadata(request.current, request.retrieved, request.options)

    @app.post("/api/metadata/inspect-files", dependencies=auth)
    def inspect_metadata_files(request: MetadataInspectionRequest) -> MetadataInventory:
        return inspect_metadata(tuple(guard().path(path) for path in request.paths), recursive=request.recursive)

    @app.post("/api/metadata/edit-plan", dependencies=auth)
    def metadata_plan(request: MetadataPlanRequest) -> StoredPlan:
        root_guard = guard()
        destination = root_guard.path(request.destination)
        for change in request.changes:
            root_guard.path(change.source.path)
        plan = prepare_metadata_plan(request.changes, destination)
        root_guard.plan(plan)
        return store().save_plan(plan)

    @app.get("/api/plans", dependencies=auth)
    def plans():
        return tuple(p for p in store().plans() if visible(p.plan, guard().plan))

    @app.post("/api/output-preview", dependencies=auth)
    def output_preview(request: PlanRequest) -> tuple[OutputPreview, ...]:
        report, selected = selection(request)
        return output_rows(request, report, selected)

    @app.post("/api/plans", dependencies=auth)
    def new_plan(request: PlanRequest):
        report, selected = selection(request)
        plan = materialize_plan(report, selected, output_dir=guard().path(request.output_dir), metadata=request.metadata,
                                pattern=request.pattern, naming=request.naming, attachments=output_attachments(request))
        guard().plan(plan)
        return store().save_plan(plan)

    @app.get("/api/plans/{identifier}", dependencies=auth)
    def plan(identifier: UUID):
        value = store().get_plan(identifier)
        guard().plan(value.plan)
        return value

    @app.post("/api/plans/{identifier}/approve", dependencies=auth)
    def approve(identifier: UUID, request: ApprovalRequest):
        guard().plan(store().get_plan(identifier).plan)
        return store().approve(identifier, digest=request.digest, approved_by=request.approved_by, confirm=request.confirm)

    @app.post("/api/plans/{identifier}/enqueue", dependencies=auth)
    def enqueue(identifier: UUID):
        guard().plan(store().get_plan(identifier).plan)
        return store().enqueue(identifier)

    @app.get("/api/jobs", dependencies=auth)
    def jobs():
        return tuple(j for j in store().jobs() if visible(j.output_path, guard().path))

    @app.post("/api/history/clear", dependencies=auth)
    def clear_history():
        return {"cleared": store().clear_history(
            tuple(item.id for item in jobs() if item.state in FINISHED_STATES),
            tuple(item.id for item in acquisition_jobs() if item.state in FINISHED_STATES),
        )}

    @app.get("/api/queue/events", dependencies=auth)
    async def queue_events():
        def snapshot() -> str:
            return QueueSnapshot(jobs=jobs(), acquisitions=acquisition_jobs()).model_dump_json()

        return StreamingResponse(app.state.queue_events.stream(snapshot), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/api/jobs/{identifier}", dependencies=auth)
    def job(identifier: UUID):
        value = store().get_job(identifier)
        guard().path(value.output_path)
        return value

    @app.post("/api/jobs/{identifier}/cancel", dependencies=auth)
    def cancel(identifier: UUID):
        guard().path(store().get_job(identifier).output_path)
        return app.state.scheduler.cancel(identifier)

    @app.get("/api/jobs/{identifier}/log", dependencies=auth)
    def job_log(identifier: UUID):
        guard().path(store().get_job(identifier).output_path)
        path = guard().data / "artifacts" / str(identifier) / "execution.log"
        if not path.is_file():
            return {"text": ""}
        if path.resolve() != path:
            raise StoreError("invalid artifact path")
        with path.open("rb") as f:
            f.seek(max(0, path.stat().st_size - 65536))
            return {"text": f.read(65536).decode("utf-8", errors="replace")}

    if settings.frontend and (settings.frontend / "index.html").is_file():
        app.mount("/", StaticFiles(directory=settings.frontend, html=True), name="frontend")
    return app


app = create_app()
