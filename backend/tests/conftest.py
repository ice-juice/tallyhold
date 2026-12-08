import pytest

from backend.app.services.local_secrets import reset_cache


@pytest.fixture(autouse=True)
def isolate_local_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("ASSET_SECRETS_PATH", str(tmp_path / "secrets.enc"))
    reset_cache()
    yield
    reset_cache()


@pytest.fixture(autouse=True)
def isolate_card_vault(tmp_path, monkeypatch):
    monkeypatch.setenv("ASSET_CARDS_PATH", str(tmp_path / "cards.enc"))
    yield
