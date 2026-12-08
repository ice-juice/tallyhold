import pytest

from backend.app.services import card_vault as vault
from backend.app.services.notify_log import sanitize_text

VISA = "4111111111111111"


def test_roundtrip_and_clear():
    assert vault.set_number(7, "4111 1111-1111 1111") == "1111"
    assert vault.get_number(7) == VISA
    assert vault.has_number(7) is True
    assert vault.clear_number(7) is True
    assert vault.get_number(7) is None
    assert vault.clear_number(7) is False


def test_multiple_cards_are_independent():
    vault.set_number(1, VISA)
    vault.set_number(2, "5555555555554444")
    assert vault.get_number(1) == VISA
    assert vault.get_number(2) == "5555555555554444"
    vault.clear_number(1)
    assert vault.get_number(2) == "5555555555554444"


def test_ciphertext_does_not_contain_plain_number():
    vault.set_number(3, VISA)
    raw = vault.vault_path().read_text(encoding="utf-8")
    assert VISA not in raw
    assert "4111" not in raw


@pytest.mark.parametrize("bad", ["", "1234", "4111111111111112", "abcd efgh", "1" * 25])
def test_invalid_numbers_are_rejected(bad):
    with pytest.raises(ValueError):
        vault.validate_number(bad)


def test_luhn_accepts_known_test_numbers():
    for good in ("4111111111111111", "5555555555554444", "378282246310005"):
        assert vault.validate_number(good) == good


def test_mask_number():
    assert vault.mask_number("1234").endswith("1234")
    assert vault.mask_number("") is None
    assert vault.mask_number(None) is None


def test_notify_log_redacts_card_numbers():
    assert VISA not in sanitize_text(f"card {VISA} end")
    assert "4111 1111 1111 1111" not in sanitize_text("card 4111 1111 1111 1111 end")
    assert "15.49" in sanitize_text("USD 15.49")
    assert "2026-12-08" in sanitize_text("2026-12-08")
