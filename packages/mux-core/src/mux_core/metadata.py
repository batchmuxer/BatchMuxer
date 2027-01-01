"""Manual metadata and explicitly authorized TVmaze lookup."""
from __future__ import annotations

import html
import json
import re
import urllib.error
import urllib.request
from html.parser import HTMLParser
from typing import Annotated, Any, Literal
from urllib.parse import urlencode

from pydantic import Field, field_validator, model_validator

from .errors import MetadataError
from .matching import EpisodeKey
from .models import Contract, Tag
from .tag_xml import parse_tags


class EditableTags(Contract):
    container_title: str | None = Field(default=None, max_length=500)
    format_tokens: bool = False
    global_tags_xml: str | None = None
    extra_tags: tuple[Tag, ...] = ()
    remove_tags: tuple[Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9_]{0,79}$")], ...] = ()

    @field_validator("global_tags_xml")
    @classmethod
    def valid_xml(cls, value: str | None) -> str | None:
        if value:
            parse_tags(value)
        return value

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
    # Used for naming and opt-in formats. It is independent of the MKV container title.
    title: str | None = Field(default=None, max_length=500)
    synopsis: str | None = Field(default=None, max_length=16000)
    airdate: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    tvmaze_id: int | None = Field(default=None, gt=0)
    rating: float | None = Field(default=None, ge=0, le=10)


class MetadataBundle(Contract):
    title: TitleMetadata
    episodes: tuple[EpisodeMetadata, ...] = ()
    reference_title_format: str | None = Field(default=None, min_length=1, max_length=500)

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
        if not episodes:
            return MetadataBundle(title=show)
        data = _fetch(f"/shows/{show_id}/episodes?specials=1", allow_network=allow_network)
        if not isinstance(data, list):
            raise MetadataError("invalid TVmaze episode list")
        wanted = {key.sort_key: key for key in episodes}
        matched = {}
        for item in data:
            season, number = item.get("season"), item.get("number")
            if type(season) is not int or type(number) is not int or (season, number) not in wanted:
                continue
            key = wanted[season, number]
            if key.sort_key in matched:
                raise MetadataError(f"TVmaze returned multiple entries for {key.label}")
            matched[key.sort_key] = EpisodeMetadata(episode=key, title=item["name"],
                synopsis=_summary(item.get("summary")), airdate=item.get("airdate") or None, tvmaze_id=item.get("id"),
                rating=(item.get("rating") or {}).get("average"))
        return MetadataBundle(title=show, episodes=tuple(matched[key.sort_key] for key in episodes if key.sort_key in matched))
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise MetadataError("invalid TVmaze metadata response") from exc

TVmazeTag = Literal["EPISODE_TITLE", "PART_NUMBER", "SEASON_NUMBER", "SERIES_TITLE",
                    "DATE_RELEASED", "SUMMARY", "RATING", "TVMAZE_ID", "TVMAZE_SERIES_ID"]
ReferenceField = Literal["title", "synopsis", "rating", "airdate"]
_REFERENCE_FIELDS = ("title", "synopsis", "rating", "airdate")


class TVmazeImportOptions(Contract):
    episodes: tuple[EpisodeKey, ...] = ()
    reference_titles: bool = True
    reference_fields: tuple[ReferenceField, ...] | None = None
    series_title: bool = False
    tags: tuple[TVmazeTag, ...] = ()
    tag_names: dict[TVmazeTag, str] = Field(default_factory=dict)

    @field_validator("tag_names")
    @classmethod
    def normalize_tag_names(cls, values: dict[TVmazeTag, str]) -> dict[TVmazeTag, str]:
        names = {key: re.sub(r"\s+", "_", value.strip()).upper() for key, value in values.items()}
        if any(not re.fullmatch(r"[A-Z][A-Z0-9_]{0,79}", name) for name in names.values()):
            raise ValueError("tag names must start with a letter and contain up to 80 letters, numbers, or underscores")
        return names

    @model_validator(mode="after")
    def distinct_tag_names(self) -> TVmazeImportOptions:
        if self.tag_names.keys() - set(self.tags):
            raise ValueError("choose tag names only for selected TVmaze fields")
        names = [self.tag_names.get(tag, tag) for tag in self.tags]
        if len(names) != len(set(names)):
            raise ValueError("each selected TVmaze field needs a different tag name")
        return self


def apply_tvmaze_metadata(current: MetadataBundle, retrieved: MetadataBundle,
                          options: TVmazeImportOptions) -> MetadataBundle:
    selected = {key.sort_key for key in options.episodes}
    available = {entry.episode.sort_key for entry in retrieved.episodes}
    if selected - available:
        raise MetadataError("choose episodes present in the TVmaze preview")

    title = current.title
    if options.series_title:
        title = title.model_copy(update={"title": retrieved.title.title, "year": retrieved.title.year,
                                         "tvmaze_id": retrieved.title.tvmaze_id})
    episodes = {entry.episode.sort_key: entry for entry in current.episodes}
    for fetched in retrieved.episodes:
        key = fetched.episode.sort_key
        if key not in selected:
            continue
        values = {"EPISODE_TITLE": fetched.title, "PART_NUMBER": str(fetched.episode.episode),
                  "SEASON_NUMBER": str(fetched.episode.season), "SERIES_TITLE": retrieved.title.title,
                  "DATE_RELEASED": fetched.airdate, "SUMMARY": fetched.synopsis,
                  "RATING": f"{fetched.rating:g}" if fetched.rating is not None else None,
                  "TVMAZE_ID": str(fetched.tvmaze_id) if fetched.tvmaze_id else None,
                  "TVMAZE_SERIES_ID": str(retrieved.title.tvmaze_id) if retrieved.title.tvmaze_id else None}
        old = episodes.get(key, EpisodeMetadata(episode=fetched.episode))
        imported = {}
        for field in options.tags:
            value = values[field]
            if value:
                if old.format_tokens:
                    value = value.replace("{", "{{").replace("}", "}}")
                name = options.tag_names.get(field, field)
                imported[name] = Tag(name=name, value=value)
        existing = tuple(tag for tag in old.extra_tags if tag.name not in imported)
        updates = {"extra_tags": (*existing, *imported.values()),
                   "remove_tags": tuple(tag for tag in old.remove_tags if tag not in imported)}
        fields = options.reference_fields
        if fields is None:
            fields = _REFERENCE_FIELDS if options.reference_titles else ()
        updates.update({field: getattr(fetched, field) for field in fields if getattr(fetched, field) is not None})
        if fields and fetched.tvmaze_id is not None:
            updates["tvmaze_id"] = fetched.tvmaze_id
        episodes[key] = EpisodeMetadata.model_validate({**old.model_dump(), **updates})
    return MetadataBundle(title=title, episodes=tuple(episodes.values()), reference_title_format=current.reference_title_format)
