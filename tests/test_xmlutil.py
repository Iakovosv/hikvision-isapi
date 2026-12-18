"""Unit tests for the XML helpers."""

from __future__ import annotations

from custom_components.hikvision_isapi.xmlutil import (
    as_bool,
    as_int,
    as_list,
    dig,
    get_text,
    load,
    parse,
    serialize,
    set_text,
)

REPEATED = """<List><Item><id>1</id><name>a</name></Item><Item><id>2</id><name>b</name></Item></List>"""


def test_repeated_children_become_a_list():
    data = load(REPEATED)
    assert [item["id"] for item in data["List"]["Item"]] == ["1", "2"]


def test_dig_walks_through_lists():
    data = load(REPEATED)
    assert dig(data, "List.Item") == [{"id": "1", "name": "a"}, {"id": "2", "name": "b"}]
    assert dig(data, "List.Missing", "fallback") == "fallback"


def test_attributes_are_prefixed():
    data = load('<Root version="2.0"><enabled>true</enabled></Root>')
    assert data["Root"]["@version"] == "2.0"


def test_bool_and_int_parsing():
    assert as_bool("true") is True
    assert as_bool("false") is False
    assert as_bool(None, True) is True
    assert as_int("1010 ") == 1010
    assert as_int(None, 7) == 7
    assert as_list(None) == []
    assert as_list({"a": 1}) == [{"a": 1}]


def test_set_text_round_trip():
    element = parse("<FieldDetection><enabled>true</enabled><other>1</other></FieldDetection>")
    assert set_text(element, "enabled", "false") is True
    assert get_text(element, "enabled") == "false"
    assert "<enabled>false</enabled>" in serialize(element)


def test_serialize_leaves_the_declaration_out():
    """Firmware that counts the declaration as a tag refuses a write that has one."""
    document = serialize(parse("<Empty><a>1</a></Empty>"))
    assert document.startswith("<Empty>")
    assert "<?xml" not in document


def test_serialize_writes_the_documents_own_namespace_without_a_prefix():
    """A device whose parser is not namespace aware reads ns0: as an unknown tag."""
    document = (
        '<MotionDetection version="2.0" xmlns="http://www.isapi.org/ver20/XMLSchema">'
        "<enabled>true</enabled>"
        '<MotionDetectionLayout version="2.0"><sensitivityLevel>20</sensitivityLevel></MotionDetectionLayout>'
        "</MotionDetection>"
    )
    element = parse(document)
    set_text(element, "enabled", "false")

    written = serialize(element)

    assert written.startswith('<MotionDetection xmlns="http://www.isapi.org/ver20/XMLSchema"')
    assert "ns0" not in written
    assert "<enabled>false</enabled>" in written
    assert "<sensitivityLevel>20</sensitivityLevel>" in written


def test_serialize_keeps_a_document_without_a_namespace_plain():
    element = parse("<Empty><a>1</a></Empty>")

    assert serialize(element) == "<Empty><a>1</a></Empty>"


def test_set_text_reports_missing_flag():
    element = parse("<Empty><a>1</a></Empty>")
    assert set_text(element, "enabled", "true") is False
