"""Every translation must carry the same strings as English, placeholders included."""

from __future__ import annotations

import json
from pathlib import Path

TRANSLATIONS = Path(__file__).parent.parent / "custom_components/hikvision_isapi/translations"
PLACEHOLDERS = ("{suffix}", "{host}")


def _flatten(obj: object, prefix: str = "") -> dict[str, str]:
    if isinstance(obj, dict):
        flat: dict[str, str] = {}
        for key, value in obj.items():
            flat.update(_flatten(value, f"{prefix}.{key}" if prefix else key))
        return flat
    return {prefix: str(obj)}


def test_every_translation_matches_english():
    english = _flatten(json.loads((TRANSLATIONS / "en.json").read_text()))

    for path in sorted(TRANSLATIONS.glob("*.json")):
        if path.stem == "en":
            continue
        translated = _flatten(json.loads(path.read_text()))

        assert translated.keys() == english.keys(), f"{path.name} has a different set of strings"
        for key, text in english.items():
            for token in PLACEHOLDERS:
                if token in text:
                    assert token in translated[key], f"{path.name}: {key} lost {token}"
