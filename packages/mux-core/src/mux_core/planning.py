"""Draft integrity and explicit approval. Does not execute or mutate media."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from datetime import UTC, datetime
from uuid import UUID

from pydantic import ValidationError

from .errors import PlanSafetyError
from .models import MuxPlan, PlanApproval, SourceSnapshot


def plan_digest(plan: MuxPlan) -> str:
    # Stable for equivalent plan JSON regardless of object key order.
    canonical = json.dumps(
        plan.model_dump(mode="json"), ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _validated(plan: MuxPlan) -> MuxPlan:
    # Pydantic's model_construct/model_copy(update=...) can bypass ordinary validation.
    # Rebuild from JSON at the approval boundary rather than trust a supplied instance.
    try:
        return MuxPlan.model_validate_json(plan.model_dump_json())
    except (ValidationError, ValueError, TypeError) as exc:
        raise PlanSafetyError(f"invalid plan: {exc}") from exc


def validate_plan_files(plan: MuxPlan, *, job_id: UUID | None = None) -> None:
    """Fail closed for stale inputs, aliases and existing output destinations."""
    snapshots = [a.source for a in plan.assets] + [a.source for j in plan.jobs for a in j.attachments]
    if job_id is not None and not any(j.id == job_id for j in plan.jobs):
        raise PlanSafetyError("unknown job ID")
    for source in snapshots:
        try:
            current = SourceSnapshot.from_path(source.path)
        except (OSError, ValueError) as exc:
            raise PlanSafetyError(f"source unavailable: {source.path}") from exc
        if current != source:
            raise PlanSafetyError(f"source changed: {source.path}")

    seen = set()
    output_keys = {os.path.normcase(str(j.output_path)) for j in plan.jobs}
    source_keys = {os.path.normcase(str(s.path)) for s in snapshots}
    for job in plan.jobs:
        path = job.output_path
        try:
            resolved = path.resolve(strict=False)
            key = os.path.normcase(str(resolved))
            if resolved != path:
                raise PlanSafetyError(f"output path must be canonical, without symlink aliases: {path}")
            if key in source_keys or key in seen:
                raise PlanSafetyError(f"output path collision: {path}")
            if (job_id is None or job.id == job_id) and os.path.lexists(path):
                raise PlanSafetyError(f"output already exists: {path}")
            for parent in path.parents:
                if os.path.normcase(str(parent)) in output_keys:
                    raise PlanSafetyError(f"an output is also another output's parent: {parent}")
                if parent.exists() and not parent.is_dir():
                    raise PlanSafetyError(f"output parent is not a directory: {parent}")
            seen.add(key)
        except (OSError, RuntimeError) as exc:
            raise PlanSafetyError(f"cannot validate output path: {path}") from exc


def approve_plan(plan: MuxPlan, *, approved_by: str, confirm: bool = False) -> PlanApproval:
    if confirm is not True:
        raise PlanSafetyError("explicit confirmation is required")
    plan = _validated(plan)
    validate_plan_files(plan)
    return PlanApproval(
        plan_id=plan.id, digest=plan_digest(plan), approved_by=approved_by,
        approved_at=datetime.now(UTC),
    )


def require_approved_plan(plan: MuxPlan, approval: PlanApproval | None, *, job_id: UUID | None = None) -> None:
    if approval is None:
        raise PlanSafetyError("plan has not been approved")
    plan = _validated(plan)
    if approval.plan_id != plan.id or not hmac.compare_digest(approval.digest, plan_digest(plan)):
        raise PlanSafetyError("plan differs from approved plan; review and approve again")
    validate_plan_files(plan, job_id=job_id)
