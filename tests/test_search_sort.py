from peekmemo.models import Note
from peekmemo.repositories import filter_and_sort_notes


def note(title, body="", pinned=False, created="2024-01-01", updated="2024-01-01"):
    return Note(title=title, body=body, pinned=pinned, created_at=created, updated_at=updated)


def test_unicode_casefold_search_and_empty():
    notes = [note("Straße"), note("다른 메모", "본문 검색")]
    assert [n.title for n in filter_and_sort_notes(notes, "STRASSE", "modified", False)] == ["Straße"]
    assert filter_and_sort_notes(notes, "없음", "modified", False) == []


def test_sort_modes_and_independent_pin_first():
    notes = [note("B", pinned=False, created="2", updated="3"), note("A", pinned=True, created="1", updated="1")]
    assert [n.title for n in filter_and_sort_notes(notes, "", "title", False)] == ["A", "B"]
    assert [n.title for n in filter_and_sort_notes(notes, "", "modified", False)] == ["B", "A"]
    assert [n.title for n in filter_and_sort_notes(notes, "", "modified", True)] == ["A", "B"]

