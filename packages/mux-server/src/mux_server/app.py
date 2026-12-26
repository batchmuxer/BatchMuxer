"""Foundation API. Filesystem access and mutating routes intentionally absent."""

from fastapi import FastAPI
from pydantic import BaseModel

from mux_core import __version__

app = FastAPI(title="BatchMuxer", version=__version__)


class Health(BaseModel):
    status: str
    version: str
    phase: str


@app.get("/health", response_model=Health, tags=["system"])
def health() -> Health:
    return Health(status="ok", version=__version__, phase="foundation")
