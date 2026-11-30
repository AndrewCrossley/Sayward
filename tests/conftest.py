import pytest


@pytest.fixture(autouse=True)
def no_real_media_control(monkeypatch, tmp_path):
    """Tests must never pause or resume real media players or touch the real hold state."""
    from dictation import media
    monkeypatch.setattr(media, "bus", lambda *args: "")
    monkeypatch.setattr(media, "hold_dir", lambda: tmp_path / "media-hold")
    monkeypatch.setattr(media.MediaPauser, "supported", False)
