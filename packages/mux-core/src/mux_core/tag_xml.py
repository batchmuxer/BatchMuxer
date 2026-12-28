"""Validate self-contained MKVToolNix tag documents before approving media work."""
from __future__ import annotations

import base64
import binascii
import re
import xml.etree.ElementTree as ET

_MAX_DOCUMENT = 262_144
_TEXT_FIELDS = {"Name", "String", "TagLanguage", "TagLanguageIETF", "DefaultLanguage", "Binary"}
_TARGET_FIELDS = {"TargetType", "TargetTypeValue"}
_UID_FIELDS = {"TrackUID", "EditionUID", "ChapterUID", "AttachmentUID"}


def parse_tags(text: str, *, for_track: bool = False) -> ET.Element:
    if len(text) > _MAX_DOCUMENT:
        raise ValueError("tag XML exceeds 256 KiB")
    document = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)", document, re.I):
        raise ValueError("tag XML must contain self-contained values")
    try:
        root = ET.fromstring(document)
    except ET.ParseError as exc:
        raise ValueError(f"invalid tag XML: {exc}") from exc
    if root.tag != "Tags" or not all(child.tag == "Tag" for child in root) or not len(root):
        raise ValueError("tag XML requires a Tags root with one or more Tag elements")
    for group in root:
        if not any(node.tag == "Simple" for node in group) or any(node.tag not in ("Simple", "Targets") for node in group):
            raise ValueError("Tag groups require Simple entries and may have Targets")
        if sum(node.tag == "Targets" for node in group) > 1:
            raise ValueError("each Tag group allows one Targets element")
    for node in root.iter():
        if node.attrib:
            raise ValueError("tag XML attributes are unsupported")
        if node.tag == "Targets":
            for field in node:
                if field.tag in _UID_FIELDS:
                    raise ValueError("track and other UID targets must be selected in BatchMuxer")
                if field.tag not in _TARGET_FIELDS:
                    raise ValueError(f"unsupported target element {field.tag}")
                if field.tag == "TargetTypeValue" and not re.fullmatch(r"[0-9]{1,8}", field.text or ""):
                    raise ValueError("TargetTypeValue must be an unsigned integer")
        if node.tag == "Simple":
            if not (node.findtext("Name") or "").strip() or any(field.tag not in _TEXT_FIELDS | {"Simple"} for field in node):
                raise ValueError("Simple tags need a Name and recognized fields")
            for field in _TEXT_FIELDS:
                if len(node.findall(field)) > 1:
                    raise ValueError(f"a Simple tag allows only one {field}")
            if node.find("String") is not None and node.find("Binary") is not None:
                raise ValueError("a Simple tag cannot contain both text and binary data")
        if node.tag in _TEXT_FIELDS | _TARGET_FIELDS and len(node):
            raise ValueError("tag field values cannot contain XML elements")
        if node.tag == "DefaultLanguage" and (node.text or "").strip() not in ("0", "1"):
            raise ValueError("DefaultLanguage must be 0 or 1")
        if node.tag == "Binary":
            try:
                decoded = base64.b64decode("".join((node.text or "").split()), validate=True)
            except (ValueError, binascii.Error) as exc:
                raise ValueError("binary tags must use inline base64") from exc
            node.text = base64.b64encode(decoded).decode("ascii")
    if for_track:
        for group in root:
            targets = group.find("Targets")
            if targets is not None and len(targets):
                raise ValueError("assign track XML to a track in the reference editor")
    return root
