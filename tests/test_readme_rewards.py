"""The README's check-in and chest tables match the reward tables in config."""

import re
from pathlib import Path

from vector_drift import config
from vector_drift.rewards import ability_pool

README = Path(__file__).resolve().parent.parent / "README.md"
NAMES = {"coins": "coins", "shards": "chest shards", "xp": "XP"}


def _section():
    text = README.read_text(encoding="utf-8").replace("\r\n", "\n")
    return text.split("\n## Daily Check-in and Chests\n", 1)[1].split("\n## ", 1)[0]


def _table(section, header):
    block = section.split(f"| {header} |", 1)[1].split("\n\n", 1)[0]
    rows = []
    for line in block.splitlines()[2:]:
        reward, weight = [cell.strip() for cell in line.strip("|").split("|")]
        rows.append((reward, int(weight)))
    return rows


def _name(kind, amount):
    if kind == "abilities":
        return f"{amount} ability charge" + ("" if amount == 1 else "s")
    if kind == "coins":
        return f"+{amount} coin" + ("" if amount == 1 else "s")
    return f"+{amount} {NAMES[kind]}"


def _expected(table):
    return [(_name(kind, amount), weight) for kind, amount, weight in table]


def _plain(rows):
    """The check-in table writes "+1 ability charge"; compare without the plus."""
    return [(re.sub(r"^\+(?=\d+ ability)", "", reward), weight) for reward, weight in rows]


def test_the_check_in_table_matches_config():
    assert _plain(_table(_section(), "Check-in reward")) == _expected(config.CHECKIN_REWARDS)


def test_the_chest_table_matches_config():
    assert _plain(_table(_section(), "Chest reward")) == _expected(config.CHEST_REWARDS)


def test_the_shard_numbers_and_ability_count_match_config():
    section = _section()
    assert f"`SHARDS_PER_CHEST` = {config.SHARDS_PER_CHEST}" in section
    assert f"`SHARDS_DAILY_FIRST_CLEAR` = {config.SHARDS_DAILY_FIRST_CLEAR}" in section
    assert f"`SHARDS_PER_LEVEL_UP` = {config.SHARDS_PER_LEVEL_UP}" in section
    assert f"`7 / {config.SHARDS_PER_CHEST}`" in section
    assert len(ability_pool()) == 7 and "all seven consumable abilities" in section
