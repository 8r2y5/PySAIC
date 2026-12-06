import time
import tkinter

import pytest

TK_START_ATTEMPTS = 3
TK_RETRY_DELAY_SECONDS = 0.2


def start_tk() -> tkinter.Tk:
    """
    A new Tk window. On Windows a Tk created right after another one was
    destroyed sometimes fails to start, so try again a few times before
    skipping, and say why when it still fails.
    """
    error = None
    for attempt in range(1, TK_START_ATTEMPTS + 1):
        try:
            return tkinter.Tk()
        except tkinter.TclError as tcl_error:
            error = tcl_error
            time.sleep(TK_RETRY_DELAY_SECONDS * attempt)
    pytest.skip(f"Tk did not start after {TK_START_ATTEMPTS} tries: {error}")


@pytest.fixture()
def root():
    window = start_tk()
    yield window
    window.destroy()
