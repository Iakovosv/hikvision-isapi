"""Namespace-agnostic helpers for Hikvision ISAPI XML documents."""

from __future__ import annotations

from typing import Any
from xml.etree import ElementTree as ET

ISAPI_NS = "http://www.hikvision.com/ver20/XMLSchema"

ET.register_namespace("", ISAPI_NS)

TRUE_VALUES = {"true", "1", "yes", "on"}


def tag_name(tag: str) -> str:
    """Return the local part of a possibly namespaced tag."""
    return tag.rsplit("}", 1)[-1]


def parse(document: str | bytes) -> ET.Element:
    """Parse an XML document, tolerating unescaped ampersands."""
    if isinstance(document, bytes):
        document = document.decode("utf-8", errors="replace")
    try:
        return ET.fromstring(document)
    except ET.ParseError:
        return ET.fromstring(document.replace("&", "&amp;"))


def to_mapping(element: ET.Element) -> Any:
    """Convert an element into plain dicts, lists and strings."""
    attributes = {f"@{tag_name(key)}": value for key, value in element.attrib.items()}
    children = list(element)

    if not children:
        text = (element.text or "").strip()
        if attributes:
            if text:
                attributes["#text"] = text
            return attributes
        return text

    mapping: dict[str, Any] = dict(attributes)
    for child in children:
        name = tag_name(child.tag)
        value = to_mapping(child)
        if name not in mapping:
            mapping[name] = value
        elif isinstance(mapping[name], list):
            mapping[name].append(value)
        else:
            mapping[name] = [mapping[name], value]

    text = (element.text or "").strip()
    if text:
        mapping["#text"] = text
    return mapping


def load(document: str | bytes) -> dict[str, Any]:
    """Parse a document into plain data keyed by the root tag name."""
    root = parse(document)
    return {tag_name(root.tag): to_mapping(root)}


def dig(data: Any, path: str, default: Any = None) -> Any:
    """Follow a dotted path, unwrapping one-element lists on the way."""
    current = data
    for part in path.split("."):
        if isinstance(current, list):
            current = current[0] if current else None
        if not isinstance(current, dict):
            return default
        current = current.get(part)
        if current is None:
            return default
    return current if current is not None else default


def as_list(value: Any) -> list[Any]:
    """Normalise a value that may be a single item into a list."""
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def as_bool(value: Any, default: bool = False) -> bool:
    """Interpret the string spellings Hikvision uses for booleans."""
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, dict):
        value = value.get("#text", default)
    return str(value).strip().lower() in TRUE_VALUES


def as_int(value: Any, default: int = 0) -> int:
    """Coerce a value to int, ignoring trailing junk such as '101 '."""
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, dict):
        value = value.get("#text", default)
    if value is None:
        return default
    digits = "".join(char for char in str(value).strip() if char.isdigit() or char == "-")
    try:
        return int(digits)
    except (TypeError, ValueError):
        return default


def as_float(value: Any, default: float | None = 0.0) -> float | None:
    """Coerce a value to float, or give the default when it is not a number."""
    try:
        if isinstance(value, dict):
            value = value.get("#text", default)
        return float(value)
    except (TypeError, ValueError):
        return default


def set_text(element: ET.Element, name: str, text: str) -> bool:
    """Set the text of the first descendant with the given local tag name."""
    for child in element.iter():
        if tag_name(child.tag) == name:
            child.text = text
            return True
    return False


def get_text(element: ET.Element, name: str) -> str | None:
    """Return the text of the first descendant with the given local tag name."""
    for child in element.iter():
        if tag_name(child.tag) == name:
            return (child.text or "").strip()
    return None


def namespace_of(element: ET.Element) -> str:
    """The namespace the document itself declares, or an empty string."""
    tag = element.tag
    if isinstance(tag, str) and tag.startswith("{"):
        return tag[1:].split("}", 1)[0]
    return ""


def serialize(element: ET.Element) -> str:
    """Serialise back to an ISAPI-acceptable document.

    No XML declaration: some firmware counts it as a tag and answers a write with
    "Tag 1 is invalid (two root tags)", and no device needs it.

    The document's own namespace is written as the default one. A device that
    answers with `xmlns="http://www.isapi.org/ver20/XMLSchema"` writes it without a
    prefix, and a parser that is not namespace aware reads `ns0:MotionDetection` as
    a tag it does not know: that write came back as badXmlContent.
    """
    if namespace := namespace_of(element):
        ET.register_namespace("", namespace)
    return ET.tostring(element, encoding="unicode")
