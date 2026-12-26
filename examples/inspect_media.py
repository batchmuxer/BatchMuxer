"""Read-only shared core usage: python examples/inspect_media.py /path/to/media."""
import sys
from mux_core.discovery import scan
from mux_core.probing import probe
from mux_core.errors import BatchMuxerError

for snapshot in scan(sys.argv[1:]).files:
    try:
        print(probe(snapshot.path).model_dump_json())
    except BatchMuxerError as exc:
        print(f"Skipped {snapshot.path}: {exc}", file=sys.stderr)
