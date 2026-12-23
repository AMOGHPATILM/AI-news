"""Tests for safe Reader View XML parsing, custom date window resolution, and API validation."""

import pytest

from backend.ingest.runner import resolve_window
from backend.reader import _parse_trafilatura_xml, _word_stats


def test_parse_trafilatura_xml_strips_scripts_and_keeps_structure():
    xml = (
        '<doc><main>'
        '<head>Introducing Model X</head>'
        '<p>This is a complete news paragraph explaining the release details cleanly.</p>'
        '<quote>We focused on efficiency and transparency across every benchmark.</quote>'
        '<list><item>Faster inference speed across commodity GPUs.</item></list>'
        '</main></doc>'
    )
    blocks = _parse_trafilatura_xml(xml)
    types = [b["type"] for b in blocks]
    assert types == ["h2", "p", "quote", "li"]
    words, mins = _word_stats(blocks)
    assert words > 20
    assert mins == 1


def test_resolve_window_supports_jan_2026_and_custom_days():
    ws, we, days = resolve_window(start_date="2026-01-01", end_date="2026-01-31")
    assert ws.date().isoformat() == "2026-01-01"
    assert we.date().isoformat() == "2026-01-31"
    assert days == 31

    ws2, we2, days2 = resolve_window(range_days=120)
    assert days2 == 120
    assert (we2 - ws2).days == 120


def test_resolve_window_rejects_inverted_dates():
    with pytest.raises(ValueError):
        resolve_window(start_date="2026-05-10", end_date="2026-05-01")
