import json

from pysaic.settings import PLAYER_RES_FILES, RES_HASHES_FILE, update_res_files


def _make_dirs(tmp_path):
    shipped_res = tmp_path / "shipped"
    app_data_res = tmp_path / "appdata"
    shipped_res.mkdir()
    return shipped_res, app_data_res


def test_copies_missing_files(tmp_path):
    shipped_res, app_data_res = _make_dirs(tmp_path)
    (shipped_res / "death_regions.xml").write_text("v1")

    update_res_files(shipped_res, app_data_res)

    assert (app_data_res / "death_regions.xml").read_text() == "v1"


def test_replaces_untouched_file_after_update(tmp_path):
    shipped_res, app_data_res = _make_dirs(tmp_path)
    (shipped_res / "death_regions.xml").write_text("v1")
    update_res_files(shipped_res, app_data_res)

    (shipped_res / "death_regions.xml").write_text("v2")
    update_res_files(shipped_res, app_data_res)

    assert (app_data_res / "death_regions.xml").read_text() == "v2"


def test_keeps_file_the_player_edited(tmp_path):
    shipped_res, app_data_res = _make_dirs(tmp_path)
    (shipped_res / "death_remarks.xml").write_text("v1")
    update_res_files(shipped_res, app_data_res)
    (app_data_res / "death_remarks.xml").write_text("my own remarks")

    (shipped_res / "death_remarks.xml").write_text("v2")
    update_res_files(shipped_res, app_data_res)
    update_res_files(shipped_res, app_data_res)

    assert (app_data_res / "death_remarks.xml").read_text() == "my own remarks"


def test_first_start_replaces_old_copy_once(tmp_path):
    shipped_res, app_data_res = _make_dirs(tmp_path)
    app_data_res.mkdir()
    (app_data_res / "death_regions.xml").write_text("old beta copy")
    (shipped_res / "death_regions.xml").write_text("v1")

    update_res_files(shipped_res, app_data_res)

    assert (app_data_res / "death_regions.xml").read_text() == "v1"
    hashes = json.loads((app_data_res / RES_HASHES_FILE).read_text())
    assert "death_regions.xml" in hashes


def test_never_replaces_player_files(tmp_path):
    shipped_res, app_data_res = _make_dirs(tmp_path)
    app_data_res.mkdir()
    for file_name in PLAYER_RES_FILES:
        (shipped_res / file_name).write_text("shipped")
        (app_data_res / file_name).write_text("player")

    update_res_files(shipped_res, app_data_res)

    for file_name in PLAYER_RES_FILES:
        assert (app_data_res / file_name).read_text() == "player"


def test_broken_hashes_file_is_ignored(tmp_path):
    shipped_res, app_data_res = _make_dirs(tmp_path)
    app_data_res.mkdir()
    (app_data_res / RES_HASHES_FILE).write_text("not json")
    (shipped_res / "death_regions.xml").write_text("v1")

    update_res_files(shipped_res, app_data_res)

    assert (app_data_res / "death_regions.xml").read_text() == "v1"


def test_hashes_file_stays_the_same_between_starts(tmp_path):
    shipped_res, app_data_res = _make_dirs(tmp_path)
    (shipped_res / "death_regions.xml").write_text("v1")
    update_res_files(shipped_res, app_data_res)
    hashes_after_first_start = (app_data_res / RES_HASHES_FILE).read_bytes()

    update_res_files(shipped_res, app_data_res)

    assert (app_data_res / RES_HASHES_FILE).read_bytes() == (
        hashes_after_first_start
    )


def test_hashes_file_stays_the_same_when_both_folders_are_one(tmp_path):
    shipped_res, _ = _make_dirs(tmp_path)
    (shipped_res / "death_regions.xml").write_text("v1")
    update_res_files(shipped_res, shipped_res)
    hashes_after_first_start = (shipped_res / RES_HASHES_FILE).read_bytes()

    update_res_files(shipped_res, shipped_res)

    assert (shipped_res / RES_HASHES_FILE).read_bytes() == (
        hashes_after_first_start
    )
    hashes = json.loads(hashes_after_first_start)
    assert RES_HASHES_FILE not in hashes
