from hashlib import md5
from unittest.mock import patch

import pytest

from pysaic.use_cases import get_user_for_irc as module


@pytest.fixture(autouse=True)
def machine_id_path(tmp_path):
    path = tmp_path / "machine-id"
    with patch.object(module, "LINUX_MACHINE_ID_PATH", path):
        yield path


@pytest.fixture(autouse=True)
def saved_user_id_path(tmp_path):
    path = tmp_path / "irc_user_id.txt"
    with patch.object(module, "SAVED_USER_ID_PATH", path):
        yield path


def _user_with_product_id(value):
    with (
        patch.object(module.winreg, "OpenKey"),
        patch.object(module.winreg, "QueryValueEx", return_value=(value, 0)),
    ):
        return module.get_user_for_irc()


def test_windows_product_id_keeps_the_same_user(saved_user_id_path):
    product_id = b"\xa4\x00\x00\x0055041-00168"
    expected = md5(product_id.decode("utf-8", errors="ignore").encode())

    assert _user_with_product_id(product_id) == expected.hexdigest()[:8]
    assert not saved_user_id_path.exists()


@pytest.mark.parametrize("value", [bytes(164), "00"], ids=["wine", "proton"])
def test_linux_user_comes_from_the_machine(
    machine_id_path, saved_user_id_path, value
):
    machine_id_path.write_text("0123456789abcdef\n", encoding="utf-8")
    first_machine = _user_with_product_id(value)
    assert _user_with_product_id(value) == first_machine
    assert not saved_user_id_path.exists()

    machine_id_path.write_text("fedcba9876543210\n", encoding="utf-8")
    assert _user_with_product_id(value) != first_machine


@pytest.mark.parametrize("content", [None, b"", b"\xff\xfe"])
def test_unusable_machine_id_falls_back_to_the_saved_user(
    machine_id_path, saved_user_id_path, content
):
    if content is not None:
        machine_id_path.write_bytes(content)
    first_player = _user_with_product_id("00")
    assert _user_with_product_id("00") == first_player

    saved_user_id_path.unlink()
    assert _user_with_product_id("00") != first_player


def test_missing_product_id_uses_the_saved_user():
    with patch.object(module.winreg, "OpenKey", side_effect=FileNotFoundError):
        assert module.get_user_for_irc() == module.get_user_for_irc()
