import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "check_lua.py"
spec = importlib.util.spec_from_file_location("check_lua", SCRIPT)
check_lua = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_lua)


@pytest.fixture(scope="module")
def compile_lua():
    return check_lua.make_compiler()


def write_script(tmp_path, text):
    path = tmp_path / "sample.script"
    path.write_text(text, encoding="latin-1")
    return path


def test_clean_script_passes(tmp_path, compile_lua):
    path = write_script(
        tmp_path,
        'function on_game_start()\n  printf("x=%s (%s)", 1, ")")\nend\n',
    )

    assert check_lua.check_file(path, compile_lua) == []


def test_syntax_error_is_reported(tmp_path, compile_lua):
    path = write_script(tmp_path, "function broken(\nend\n")

    problems = check_lua.check_file(path, compile_lua)

    assert len(problems) == 1
    assert "syntax error" in problems[0]


def test_multiline_printf_is_reported_with_line(tmp_path, compile_lua):
    path = write_script(
        tmp_path,
        'local a = 1\nprintf("a=%s",\n  a)\n',
    )

    problems = check_lua.check_file(path, compile_lua)

    assert problems == [
        f"{path}:2: printf call must fit on one line "
        "(build2.py strips printf line by line)"
    ]


def test_commented_out_printf_is_ignored(tmp_path, compile_lua):
    path = write_script(tmp_path, '-- printf("a=%s",\nlocal a = 1\n')

    assert check_lua.check_file(path, compile_lua) == []


def test_paren_in_comment_after_printf_is_ignored():
    assert check_lua.find_multiline_printf('printf("x") -- (note\n') == []


def test_main_returns_one_on_problems(tmp_path, capsys):
    path = write_script(tmp_path, "if then\n")

    assert check_lua.main([str(path)]) == 1
    assert "syntax error" in capsys.readouterr().out
