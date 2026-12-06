import tkinter
from unittest.mock import Mock, patch

import pytest

from pysaic.ui.history.tests.conftest import TK_START_ATTEMPTS, start_tk


@patch("pysaic.ui.history.tests.conftest.time.sleep")
def test_start_tk_tries_again_after_a_failure(mock_sleep):
    window = Mock()
    with patch.object(
        tkinter, "Tk", side_effect=[tkinter.TclError("busy"), window]
    ):
        assert start_tk() is window
    mock_sleep.assert_called_once()


@patch("pysaic.ui.history.tests.conftest.time.sleep")
def test_start_tk_skips_with_the_error_when_it_never_starts(mock_sleep):
    with patch.object(tkinter, "Tk", side_effect=tkinter.TclError("broken")):
        with pytest.raises(pytest.skip.Exception, match="broken"):
            start_tk()
    assert mock_sleep.call_count == TK_START_ATTEMPTS
