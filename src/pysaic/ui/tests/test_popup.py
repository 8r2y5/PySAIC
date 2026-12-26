import subprocess
from unittest.mock import Mock, patch

import pytest
import winotify

from pysaic.ui.app import App


def _popup_script(title: str, message: str) -> str:
    with patch.object(winotify, "_run_ps") as run_powershell:
        App.show_popup(Mock(), title, message)
    return run_powershell.call_args.kwargs["command"]


def _powershell_output(script: str) -> str:
    return subprocess.run(
        ["powershell.exe", "-NoProfile", "-Command", script],
        capture_output=True,
        text=True,
        timeout=60,
    ).stdout


@pytest.mark.parametrize(
    "text",
    [
        "$(40+2)",
        "`$(40+2)",
        "$HOME ${HOME}",
        'x"; 40+2; "',
        '\n"@\n40+2\n@"\n',
    ],
)
def test_powershell_does_not_run_chat_text(text):
    script = _popup_script(text, text)
    template = script[
        script.index("$Template = @") : script.index("$SerializedXml = ")
    ]
    tag_line = next(
        line for line in script.split("$Toast.")[1:] if line[:3] == "Tag"
    )
    tag = tag_line.replace("Tag = ", "$tag = ", 1)

    output = _powershell_output(f"{template}\n$Template\n{tag}\n$tag")

    assert output.replace("\r\n", "\n").count(text) == 3


def test_chat_text_cannot_add_popup_buttons():
    script = _popup_script("Ping", "]]></text><action/><![CDATA[")
    assert "]]></text><action/>" not in script


def test_curly_quotes_are_escaped():
    assert "`\u201d; calc" in _popup_script("Ping from \u201d; calc", "hi")
