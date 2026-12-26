"""Illustrate authoring and reviewing a plan; never muxes or creates media."""
import argparse
from pathlib import Path

from mux_core.models import MuxPlan, OutputJob, Session, StreamKind, TrackChoice
from mux_core.planning import approve_plan, require_approved_plan
from mux_core.probing import probe

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("source", type=Path)
parser.add_argument("output", type=Path)
args = parser.parse_args()

asset = probe(args.source)
session = Session(name=args.source.stem, kind="movie", sources=(asset.source,))
choices = tuple(
    TrackChoice(source_path=asset.source.path, stream_index=stream.index, kind=stream.kind)
    for stream in asset.streams
    if stream.kind in (StreamKind.VIDEO, StreamKind.AUDIO, StreamKind.SUBTITLE)
    and not stream.disposition.attached_pic
)
job = OutputJob(output_path=args.output.resolve(), tracks=choices)
plan = MuxPlan(session_id=session.id, assets=(asset,), jobs=(job,))
print(plan.model_dump_json(indent=2))
answer = input("Approve this exact plan? Type APPROVE to confirm: ")
if answer == "APPROVE":
    approval = approve_plan(plan, approved_by="local reviewer", confirm=True)
    require_approved_plan(plan, approval)
    print(approval.model_dump_json(indent=2))
    print("Plan approved; execution is not part of the foundation.")
else:
    print("Not approved; nothing executed.")
