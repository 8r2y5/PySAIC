from unittest.mock import patch

import pytest

from pysaic.use_cases import bounty_notes
from pysaic.use_cases.bounty_notes import Note, Order, write_notes

TAGS = {"$target": "Fox", "$attacker": "Wolf", "$map": "Yantar"}
# every tag the app fills in (target.py), so the bundled file uses no other
ALL_TAGS = TAGS | {
    "$faction": "Duty",
    "$target_faction": "Loners",
    "$size": "8",
    "$price": "1,000 RU",
}


def order(**changes):
    values = dict(
        faction="dolg",
        relation="neutral",
        tier="veteran",
        mode="current",
        follow=False,
        tags=TAGS,
    )
    values.update(changes)
    return Order(**values)


def with_notes(*notes, crimes=("stole a stash",)):
    return patch.object(
        bounty_notes, "load_notes", return_value=(list(notes), list(crimes))
    )


def test_the_bundled_notes_cover_every_order():
    notes, crimes = bounty_notes.load_notes()
    assert crimes
    for faction in ("dolg", "isg", "unknown_mod_faction"):
        for mode in ("current", "next", "map"):
            hunters, last = write_notes(
                order(faction=faction, mode=mode, tags=ALL_TAGS)
            )
            assert len(hunters) == bounty_notes.HUNTER_NOTES
            assert "Wolf" in last
            assert not any("Wolf" in note for note in hunters)
            assert "$" not in " ".join(hunters) + last


def test_only_notes_for_this_order_are_used():
    notes = (
        Note("Duty gets $target.", {"faction": {"dolg"}}),
        Note("Freedom gets $target.", {"faction": {"freedom"}}),
        Note("Chase $target.", {"follow": {"yes"}}),
        Note("Kill one of our own.", {"relation": {"own"}}),
        Note("Wait in $map.", {"mode": {"map", "next"}}),
    )
    with with_notes(*notes):
        hunters, last = write_notes(order())
    assert hunters == ["Duty gets Fox."]
    assert last is None


def test_who_paid_is_only_on_the_last_note():
    notes = (
        Note("$attacker paid for $target.", {}),
        Note("Get $target.", {}),
    )
    with with_notes(*notes):
        hunters, last = write_notes(order())
    assert hunters == ["Get Fox."]
    assert last == "Wolf paid for Fox."


def test_crime_and_unknown_tags():
    with with_notes(Note("$target $crime, says $nobody.", {})):
        hunters, _ = write_notes(order())
    assert hunters == ["Fox stole a stash, says $nobody."]


@pytest.fixture
def notes_dir(tmp_path):
    def file_path(filename):
        return type("Files", (), {"file_path": tmp_path / filename})()

    with patch.object(
        bounty_notes, "XMLFileController", side_effect=file_path
    ):
        yield tmp_path


def test_custom_notes_are_added_and_bad_ones_skipped(notes_dir):
    (notes_dir / "bounty_notes.xml").write_text(
        "<root><eng><note>One</note>"
        f"<note>{'x' * 500}</note><note> </note></eng></root>",
        encoding="utf-8",
    )
    (notes_dir / "bounty_notes_custom.xml").write_text(
        '<root><eng><note faction="Dolg, army">Two\n  lines</note>'
        "<crime>did it</crime></eng></root>",
        encoding="utf-8",
    )
    notes, crimes = bounty_notes.load_notes()
    assert notes == [
        Note("One", {}),
        Note("Two lines", {"faction": {"dolg", "army"}}),
    ]
    assert crimes == ["did it"]


def test_a_broken_notes_file_is_skipped(notes_dir):
    (notes_dir / "bounty_notes.xml").write_text("<root><eng>", "utf-8")
    assert bounty_notes.load_notes() == ([], [])
