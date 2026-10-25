import pytest

from companion.citations import check_answer, parse_citations
from companion.config import Settings
from companion.tools import Snapshot, ToolError, list_files, read_lines, search


@pytest.fixture(scope="module")
def snap():
    return Snapshot.load("requests")


@pytest.fixture
def settings():
    return Settings()


def test_read_lines_numbers_and_evidence(snap, settings):
    obs, ev = read_lines(snap, settings, "src/requests/hooks.py", 12, 13)
    assert "   12| HOOKS = [\"response\"]" in obs
    assert ev == [("src/requests/hooks.py", 12, 13)]


def test_read_lines_is_capped(snap, settings):
    obs, ev = read_lines(snap, settings, "src/requests/models.py", 1, 500)
    assert ev == [("src/requests/models.py", 1, settings.max_read_lines)]
    assert "truncated" in obs


def test_read_past_end_is_a_tool_error(snap, settings):
    with pytest.raises(ToolError) as e:
        read_lines(snap, settings, "src/requests/hooks.py", 500, 510)
    assert e.value.kind == "bad_range"


@pytest.mark.parametrize("path", ["../../README.md", "/etc/passwd", "src/../../flask/README.md"])
def test_paths_outside_snapshot_are_rejected(snap, settings, path):
    with pytest.raises(ToolError):
        read_lines(snap, settings, path, 1, 5)


def test_missing_file(snap, settings):
    with pytest.raises(ToolError) as e:
        read_lines(snap, settings, "src/requests/nope.py", 1, 5)
    assert e.value.kind == "not_found"


def test_search_empty_result_gives_hint(snap, settings):
    obs, ev = search(snap, settings, "this_string_does_not_exist_anywhere")
    assert obs.startswith("No matches") and ev == []


def test_search_finds_definition(snap, settings):
    obs, ev = search(snap, settings, "def rebuild_method", "src/*")
    assert "src/requests/sessions.py:333" in obs
    assert ev == [("src/requests/sessions.py", 333, 333)]


def test_search_timeout(snap):
    s = Settings(search_timeout_s=0.0)
    with pytest.raises(ToolError) as e:
        search(snap, s, "def ")
    assert e.value.kind == "timeout"


def test_list_files(snap, settings):
    obs, _ = list_files(snap, settings, "src/requests/*.py")
    assert "src/requests/sessions.py" in obs


def test_parse_citations():
    text = "see `src/a.py:10-20`, sessions.py:L5-L7 and app.py:42"
    assert [str(c) for c in parse_citations(text)] == ["src/a.py:10-20", "sessions.py:5-7", "app.py:42-42"]


def test_check_answer_flags_invalid_and_unobserved(snap):
    answer = "x `src/requests/hooks.py:12-16` y `src/requests/hooks.py:900-910` z `src/requests/api.py:1-5`"
    gate = check_answer(snap, answer, [("src/requests/hooks.py", 1, 33)])
    assert gate["valid"] == ["src/requests/hooks.py:12-16", "src/requests/api.py:1-5"]
    assert gate["invalid"][0]["citation"] == "src/requests/hooks.py:900-910"
    assert gate["unobserved"] == ["src/requests/api.py:1-5"]
