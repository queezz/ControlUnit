"""What every test here shares."""

import pytest


@pytest.fixture(autouse=True)
def no_current_box_on_the_lan(monkeypatch):
    """Every Start of acquisition looks for a LabKeeper current box with a
    UDP broadcast. A test never asks a real network: discovery answers that
    nobody is there, unless a test gives the recorder its own stand-in."""
    from controlunit.devices import currentbox

    monkeypatch.setattr(currentbox, "discover", lambda targets, timeout, port=None: {})
