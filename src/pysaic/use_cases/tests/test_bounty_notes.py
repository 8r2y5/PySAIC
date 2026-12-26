from unittest.mock import patch

import pytest

from pysaic.crc_strings.use_case import XMLFileController
from pysaic.use_cases import bounty_notes
from pysaic.use_cases.bounty import FACTION_NAMES, TIERS
from pysaic.use_cases.bounty_notes import (
    BountyNoteUseCase,
    BountyPayoutUseCase,
    Order,
)


def order(**changes):
    values = dict(
        attacker="wolf",  # nicks keep their case
        target="Fox",
        faction="dolg",
        target_faction="stalker",
        relation="neutral",
        tier="veteran",
        mode="current",
        follow=False,
        map_id="l08_yantar",
        size=8,
        price=120000,
    )
    values.update(changes)
    return Order(**values)


def test_the_bundled_files_name_both_players_in_every_note():
    for faction in [*FACTION_NAMES, "a_modded_faction"]:
        for mode in ("current", "next", "map"):
            for follow in (False, True):
                for relation in ("own", "friendly", "neutral", "hostile"):
                    use_case = BountyNoteUseCase(
                        order(
                            faction=faction,
                            mode=mode,
                            follow=follow,
                            relation=relation,
                            tier=TIERS[len(faction) % 4],
                        ),
                        FACTION_NAMES,
                    )
                    notes = use_case.notes()
                    assert len(notes) == bounty_notes.NOTES_PER_CONTRACT
                    for note in notes:
                        assert "wolf" in note and "Fox" in note, note
                        assert "$" not in note, note
                        assert not note[0].islower() or note.startswith("wolf")


@pytest.mark.parametrize("with_money", [True, False])
def test_the_bundled_payout_messages_name_who_paid(with_money):
    messages = BountyPayoutUseCase(
        order(), FACTION_NAMES, with_money=with_money
    ).notes(count=100)
    assert len(messages) == 100
    for message in messages:
        assert "wolf" in message and "$" not in message, message
        if not with_money:
            assert "RU" not in message and "yours" not in message, message


@pytest.fixture
def res(tmp_path):
    """Notes files written by the test instead of the bundled ones."""

    class TestFiles(XMLFileController):
        def __init__(self, file_path, flat=False):
            self.flat = flat
            self.file_path = tmp_path / file_path

    def write(filename, body):
        (tmp_path / filename).write_text(
            f"<root><eng>{body}</eng></root>", encoding="utf-8"
        )

    with patch.object(bounty_notes, "XMLFileController", TestFiles):
        yield write


def test_lines_for_the_order_and_the_hired_faction(res):
    res(
        "bounty_formats.xml",
        "<string>$source $attacker: $target $order.</string>",
    )
    res(
        "bounty_sources.xml",
        "<any><string>tip from</string></any>"
        "<dolg><string>intel from</string></dolg>"
        "<army><string>report from</string></army>",
    )
    res(
        "bounty_orders.xml",
        "<current_stay><string>stays</string></current_stay>"
        "<current_follow><string>chase</string></current_follow>"
        "<dolg_current_stay><string>held</string></dolg_current_stay>",
    )
    notes = BountyNoteUseCase(order(), FACTION_NAMES).notes(count=20)
    assert sorted(notes) == sorted(
        f"{source} wolf: Fox {action}."
        for source in ("Tip from", "Intel from")
        for action in ("stays", "held")
    )


def test_formats_without_both_nicks_or_lines_are_skipped(res):
    res(
        "bounty_formats.xml",
        "<string>Only $target.</string>"
        "<string>Only $attacker.</string>"
        "<string>$attacker and $target $crew.</string>"
        "<string>$attacker wants $target $crime $in_map. $remark</string>",
    )
    res("bounty_crimes.xml", "<string>dead</string>")
    res(
        "bounty_remarks.xml",
        "<any><string>No selfies.</string></any>"
        "<stalker><string>Loners only.</string></stalker>",
    )
    with patch.object(
        bounty_notes, "load_by_key", return_value=["around Yantar"]
    ):
        notes = BountyNoteUseCase(order(), FACTION_NAMES).notes()
    assert notes == ["wolf wants Fox dead around Yantar. No selfies."]


def test_a_man_who_comes_alone_has_no_crew_to_talk_to(res):
    res(
        "bounty_formats.xml",
        "<string>$attacker wants $target. $crew.</string>"
        "<string>$attacker paid for $target.</string>",
    )
    res(
        "bounty_crews.xml",
        "<veteran><string>stay in pairs</string></veteran>",
    )
    notes = BountyNoteUseCase(order(size=1), FACTION_NAMES).notes()
    assert notes == ["wolf paid for Fox."]
    notes = BountyNoteUseCase(order(size=2), FACTION_NAMES).notes()
    assert "wolf wants Fox. Stay in pairs." in notes


def test_payout_formats_must_name_who_paid(res):
    res(
        "bounty_payouts.xml",
        "<format><string>$gift, $target.</string>"
        "<string>$attacker lost $price. $gift.</string></format>"
        "<gift><string>yours now</string></gift>",
    )
    messages = BountyPayoutUseCase(order(), FACTION_NAMES).notes()
    assert messages == ["wolf lost 120,000 RU. Yours now."]


def test_no_files_no_notes(res):
    assert BountyPayoutUseCase(order(), FACTION_NAMES).execute() is None
    assert BountyNoteUseCase(order(), FACTION_NAMES).notes() == []


def test_a_broken_file_is_skipped(res, tmp_path):
    (tmp_path / "bounty_formats.xml").write_text("<root><eng>", "utf-8")
    assert BountyNoteUseCase(order(), FACTION_NAMES).notes() == []
