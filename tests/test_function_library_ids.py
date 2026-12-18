"""function_ids_in: the saved functions a blocks list uses, however deep it nests."""

from vector_drift.function_library import function_ids_in


def test_ids_are_collected_through_thousands_of_nested_entries():
    data = {"function": {"id": "leaf", "entries": []}}
    for k in range(2000):
        data = {"function": {"id": f"f{k}", "entries": [data]}}
    ids = function_ids_in([data])
    assert "leaf" in ids and "f1999" in ids


def test_only_function_ids_are_collected():
    assert function_ids_in(None) == set()
    assert function_ids_in([{"function": "junk"}, {"function": {"id": 3}}, 7]) == set()
    assert function_ids_in(
        [{"function": {"id": "a", "entries": [{"function": {"id": "b"}}]}}]) == {"a", "b"}
