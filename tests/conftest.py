import pytest


@pytest.fixture(autouse=True)
def no_real_media_control(monkeypatch):
    """Tests must never pause or resume the developer's actual media players."""
    from dictation import media
    monkeypatch.setattr(media, "bus", lambda *args: "")
    monkeypatch.setattr(media.MediaPauser, "supported", False)
