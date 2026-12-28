"""Manual metadata and explicitly authorized TVmaze lookup."""
from __future__ import annotations

import html
import json
import re
import urllib.error
import urllib.request
from html.parser import HTMLParser
from typing import Annotated, Any
from urllib.parse import urlencode

from pydantic import Field, model_validator

from .errors import MetadataError
from .matching import EpisodeKey
from .models import Contract, Tag


class EditableTags(Contract):
    container_title: str | None = Field(default=None, max_length=500)
    extra_tags: tuple[Tag, ...] = ()
    remove_tags: tuple[Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9_]{0,79}$")], ...] = ()

    @model_validator(mode="after")
    def unique_tags(self) -> EditableTags:
        if len({t.name for t in self.extra_tags}) != len(self.extra_tags):
            raise ValueError("duplicate extra metadata tag")
        if len(set(self.remove_tags)) != len(self.remove_tags):
            raise ValueError("duplicate removed metadata tag")
        return self


class TitleMetadata(EditableTags):
    title: str = Field(min_length=1, max_length=500)
    year: int | None = Field(default=None, ge=1800, le=9999)
    synopsis: str | None = Field(default=None, max_length=16000)
    tvmaze_id: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def valid(self) -> TitleMetadata:
        if not self.title.strip():
            raise ValueError("title cannot be blank")
        return self


class EpisodeMetadata(EditableTags):
    episode: EpisodeKey
    title: str = Field(min_length=1, max_length=500)
    synopsis: str | None = Field(default=None, max_length=16000)
    airdate: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class MetadataBundle(Contract):
    title: TitleMetadata
    episodes: tuple[EpisodeMetadata, ...] = ()

    @model_validator(mode="after")
    def unique(self) -> MetadataBundle:
        if len({e.episode.sort_key for e in self.episodes}) != len(self.episodes):
            raise ValueError("duplicate episode metadata")
        return self


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
    def handle_data(self, data):
        self.parts.append(data)


def _summary(raw: Any) -> str | None:
    if not isinstance(raw, str):
        return None
    parser = _Text()
    parser.feed(raw)
    return " ".join(html.unescape(" ".join(parser.parts)).split())[:16000] or None


class _TVmazeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.startswith("https://api.tvmaze.com/"):
            raise MetadataError("unexpected TVmaze redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _fetch(endpoint: str, *, allow_network: bool, timeout: float = 20) -> Any:
    if not allow_network:
        raise MetadataError("explicit network opt-in is required for TVmaze")
    if not endpoint.startswith("/"):
        raise MetadataError("invalid TVmaze endpoint")
    request = urllib.request.Request("https://api.tvmaze.com" + endpoint,
                                     headers={"User-Agent": "BatchMuxer/0.1", "Accept": "application/json"})
    try:
        with urllib.request.build_opener(_TVmazeRedirect()).open(request, timeout=timeout) as response:
            if not response.geturl().startswith("https://api.tvmaze.com/"):
                raise MetadataError("unexpected TVmaze redirect")
            payload = response.read(2 * 1024 * 1024 + 1)
            if len(payload) > 2 * 1024 * 1024:
                raise MetadataError("TVmaze response too large")
            return json.loads(payload)
    except (OSError, ValueError, urllib.error.URLError) as exc:
        raise MetadataError(f"TVmaze request failed ({type(exc).__name__})") from exc


def search_tvmaze(query: str, *, allow_network: bool = False) -> tuple[TitleMetadata, ...]:
    if not query.strip() or len(query) > 250:
        raise MetadataError("provide a nonblank search query")
    data = _fetch("/search/shows?" + urlencode({"q": query}), allow_network=allow_network)
    if not isinstance(data, list):
        raise MetadataError("invalid TVmaze search response")
    try:
        return tuple(_show(item["show"]) for item in data[:20])
    except (KeyError, TypeError, ValueError) as exc:
        raise MetadataError("invalid TVmaze show data") from exc


def _show(data: dict) -> TitleMetadata:
    premiered = data.get("premiered")
    match = re.match(r"^(\d{4})-", premiered) if isinstance(premiered, str) else None
    return TitleMetadata(title=data["name"], year=int(match[1]) if match else None,
                         synopsis=_summary(data.get("summary")), tvmaze_id=data["id"])


def tvmaze_metadata(show_id: int, episodes: tuple[EpisodeKey, ...] = (), *, allow_network: bool = False) -> MetadataBundle:
    if type(show_id) is not int or show_id <= 0:
        raise MetadataError("TVmaze show ID must be a positive integer")
    try:
        show = _show(_fetch(f"/shows/{show_id}", allow_network=allow_network))
        if show.tvmaze_id != show_id:
            raise MetadataError("TVmaze show ID mismatch")
        result = []
        for key in episodes:
            data = _fetch(f"/shows/{show_id}/episodebynumber?" + urlencode({"season": key.season, "number": key.episode}),
                          allow_network=allow_network)
            if data["season"] != key.season or data["number"] != key.episode:
                raise MetadataError("TVmaze episode identity mismatch")
            result.append(EpisodeMetadata(episode=key, title=data["name"], synopsis=_summary(data.get("summary")),
                                          airdate=data.get("airdate") or None))
        return MetadataBundle(title=show, episodes=tuple(result))
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise MetadataError("invalid TVmaze metadata response") from exc
