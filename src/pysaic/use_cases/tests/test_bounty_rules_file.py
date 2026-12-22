import yaml

from pysaic.config import BountyRulesField

PROFILE = {
    "rules": [],
    "otherwise": "accept",
    "settings": {},
    "blocked": {"Wolf": ["h:1.2.3.4"]},
    "allowed": {},
}


class Holder:
    bounty_rule_profiles = BountyRulesField()


def _field(tmp_path):
    field = BountyRulesField(tmp_path / "bounty_rules.yml")
    field.name = "bounty_rule_profiles"
    return field


def _holder(profiles):
    holder = Holder()
    holder.bounty_rule_profiles = profiles
    return holder


def test_profiles_go_to_their_own_file_without_player_lists(tmp_path):
    field = _field(tmp_path)
    holder = _holder({"Mine": PROFILE})
    field.save_value(holder)
    shared = yaml.safe_load(field.path.read_text(encoding="utf-8"))
    assert shared == {
        "profiles": {
            "Mine": {"rules": [], "otherwise": "accept", "settings": {}}
        }
    }
    assert "1.2.3.4" not in field.path.read_text(encoding="utf-8")
    private = field.config_data(holder)
    assert private == {
        "bounty_players": {
            "Mine": {"blocked": {"Wolf": ["h:1.2.3.4"]}, "allowed": {}}
        }
    }
    assert field.load_value(private) == {"Mine": PROFILE}


def test_old_profiles_in_config_are_read_until_the_file_exists(tmp_path):
    field = _field(tmp_path)
    assert field.load_value({"bounty_rule_profiles": {"Mine": PROFILE}}) == {
        "Mine": PROFILE
    }
    assert field.load_value({}) == {}


def test_shared_file_gets_my_own_lists(tmp_path):
    field = _field(tmp_path)
    field.path.write_text(
        yaml.dump(
            {
                "profiles": {
                    "Pack": {"rules": [], "blocked": {"Fox": ["u:fox"]}},
                    "Broken": "nope",
                }
            }
        ),
        encoding="utf-8",
    )
    loaded = field.load_value(
        {"bounty_players": {"Pack": {"blocked": {}, "allowed": {}}}}
    )
    assert loaded == {"Pack": {"rules": [], "blocked": {}, "allowed": {}}}


def test_broken_or_huge_file_gives_no_profiles(tmp_path):
    field = _field(tmp_path)
    field.path.write_text("profiles: [", encoding="utf-8")
    assert field.load_value({"bounty_rule_profiles": {"Old": PROFILE}}) == {}
    field.path.write_text("x" * 300_000, encoding="utf-8")
    assert field.load_value({}) == {}


def test_read_only_place_does_not_break_saving(tmp_path):
    field = _field(tmp_path)
    field.path = tmp_path / "file.txt" / "bounty_rules.yml"
    (tmp_path / "file.txt").write_text("not a folder", encoding="utf-8")
    field.save_value(_holder({"Mine": PROFILE}))  # logged, not raised
