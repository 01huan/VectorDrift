"""tutorial.toml's [lesson], "What is a vector field?": its format."""

import copy

import pytest

from vector_drift.tutorial import TutorialFormatError, parse_tutorial

# --- format ---------------------------------------------------------------------------------
BASICS = {"step": [{"kind": "card", "title": "t", "text": "x", "button": "ok",
                    "map": {"start": [0, 0]}}]}
GUIDE = {"category": [{"name": "c", "item": [
    {"name": "i", "icon": "rock", "part": [{"text": "x", "force": ["1", "0"], "cap": 1.0,
                                            "start": [0, 0]}]}]}]}
LESSON = {"title": "Lesson", "page": [
    {"kind": "read", "title": "One", "text": "a\nb", "force": ["-x", "0"]},
    {"kind": "examples", "title": "Two", "text": "c", "example": [
        {"label": "F", "force": ["5", "0"], "start": [-7, 0], "cap": 3.0, "text": "why"}]},
    {"kind": "try", "title": "Three", "text": "d", "force": ["-x", "-y"],
     "map": {"start": [-7, 0], "time_limit": 20}},
]}
READ, EXAMPLES, TRY = 0, 1, 2


def _data():
    return {"basics": copy.deepcopy(BASICS), "guide": copy.deepcopy(GUIDE),
            "lesson": copy.deepcopy(LESSON)}


def test_every_field_is_read():
    lesson = parse_tutorial(_data()).lesson
    assert lesson.title == "Lesson"
    assert [p.kind for p in lesson.pages] == ["read", "examples", "try"]
    read, examples, page3 = lesson.pages
    assert (read.title, read.text, read.force) == ("One", "a\nb", ("-x", "0"))
    assert (examples.title, examples.text) == ("Two", "c")
    example, = examples.examples
    assert example.label == "F" and example.part.force == ("5", "0")
    assert example.part.cap == 3.0 and example.part.text == "why"
    assert example.part.map.start == (-7.0, 0.0) and not example.part.map.has_target
    assert (page3.title, page3.text, page3.force) == ("Three", "d", ("-x", "-y"))
    assert page3.map.start == (-7.0, 0.0) and page3.map.time_limit == 20.0
    assert not page3.map.has_target


def test_an_example_never_times_out_before_its_cap():
    data = _data()
    data["lesson"]["page"][EXAMPLES]["example"][0]["cap"] = 30.0
    part = parse_tutorial(data).lesson.pages[EXAMPLES].examples[0].part
    assert part.map.time_limit >= part.cap


@pytest.mark.parametrize("page, key", [
    (READ, "kind"), (READ, "title"), (READ, "text"), (READ, "force"),
    (EXAMPLES, "title"), (EXAMPLES, "text"), (EXAMPLES, "example"),
    (TRY, "title"), (TRY, "text"), (TRY, "force"), (TRY, "map"),
])
def test_a_missing_page_field_is_reported(page, key):
    data = _data()
    del data["lesson"]["page"][page][key]
    with pytest.raises(TutorialFormatError, match=f"lesson page {page + 1}"):
        parse_tutorial(data)


@pytest.mark.parametrize("key", ["label", "force", "start", "cap", "text"])
def test_a_missing_example_field_is_reported(key):
    data = _data()
    del data["lesson"]["page"][EXAMPLES]["example"][0][key]
    with pytest.raises(TutorialFormatError, match="lesson page 2 example 1"):
        parse_tutorial(data)


@pytest.mark.parametrize("key", ["start", "time_limit"])
def test_a_missing_try_map_field_is_reported(key):
    data = _data()
    del data["lesson"]["page"][TRY]["map"][key]
    with pytest.raises(TutorialFormatError, match="lesson page 3 map"):
        parse_tutorial(data)


@pytest.mark.parametrize("page, key, value", [
    (READ, "kind", "quiz"), (READ, "title", 1), (READ, "text", ["a"]), (READ, "force", "-x"),
    (READ, "force", ["1 +", "0"]), (READ, "extra", 1), (EXAMPLES, "example", "F"),
    (EXAMPLES, "example", [1]), (TRY, "map", [0, 0]), (TRY, "force", ["-x"]),
])
def test_a_wrong_page_field_is_reported(page, key, value):
    data = _data()
    data["lesson"]["page"][page][key] = value
    with pytest.raises(TutorialFormatError, match=f"lesson page {page + 1}"):
        parse_tutorial(data)


@pytest.mark.parametrize("key, value", [
    ("label", 5), ("force", ["5", 0]), ("start", [1]), ("cap", "3"), ("cap", -1.0), ("text", 2),
    ("target", [0, 0]),
])
def test_a_wrong_example_field_is_reported(key, value):
    data = _data()
    data["lesson"]["page"][EXAMPLES]["example"][0][key] = value
    with pytest.raises(TutorialFormatError, match="lesson page 2 example 1"):
        parse_tutorial(data)


@pytest.mark.parametrize("lesson, message", [
    ("text", "lesson"), ({"page": LESSON["page"]}, "'title'"), ({"title": "t"}, "at least one page"),
    ({"title": "t", "page": "x"}, "'page'"), ({"title": "t", "page": [3]}, "lesson page 1"),
    ({"title": "t", "page": LESSON["page"], "more": 1}, "unknown keys"),
])
def test_a_wrong_lesson_is_reported(lesson, message):
    with pytest.raises(TutorialFormatError, match=message):
        parse_tutorial({**_data(), "lesson": lesson})
