import json

import pytest

from src.pin_store import MAX_PIN_ATTEMPTS, PinLockedOutError, PinStore, is_valid_pin


@pytest.mark.parametrize(
    ("pin", "expected"),
    [
        ("123456", True),
        ("000000", True),
        ("12345", False),
        ("1234567", False),
        ("12ab56", False),
        ("", False),
    ],
)
def test_is_valid_pin(pin, expected):
    assert is_valid_pin(pin) is expected


def test_save_and_unlock_with_pin_encrypts_master_password(tmp_path):
    store = PinStore(tmp_path / "vault.passguard")
    master = "Correct-Horse-Battery-Staple!"

    store.save_pin("246810", master)
    assert store.exists() is True
    assert store.attempts_remaining() == MAX_PIN_ATTEMPTS

    raw_text = store.filepath.read_text(encoding="utf-8")
    assert master not in raw_text
    assert "246810" not in raw_text

    assert store.unlock_with_pin("246810") == master


def test_wrong_pin_decrements_attempts_and_resets_on_success(tmp_path):
    store = PinStore(tmp_path / "vault.passguard")
    master = "MyStrongMasterPass123"
    store.save_pin("135790", master)

    with pytest.raises(ValueError, match="4 attempt"):
        store.unlock_with_pin("000000")
    assert store.attempts_remaining() == 4

    assert store.unlock_with_pin("135790") == master
    assert store.attempts_remaining() == MAX_PIN_ATTEMPTS


def test_five_wrong_attempts_lock_out_and_delete_pin_file(tmp_path):
    store = PinStore(tmp_path / "vault.passguard", max_attempts=5)
    store.save_pin("654321", "SuperSecretMaster!")

    for expected_left in (4, 3, 2, 1):
        with pytest.raises(ValueError, match=f"{expected_left} attempt"):
            store.unlock_with_pin("111111")

    with pytest.raises(PinLockedOutError, match="removed"):
        store.unlock_with_pin("111111")

    assert store.exists() is False
    assert store.attempts_remaining() == 0


def test_corrupt_pin_file_is_removed_and_raises(tmp_path):
    store = PinStore(tmp_path / "vault.passguard")
    store.filepath.write_text("not-valid-json", encoding="utf-8")

    with pytest.raises(ValueError, match="corrupted"):
        store.unlock_with_pin("123456")

    assert store.exists() is False


def test_clear_removes_pin_and_temp_file(tmp_path):
    store = PinStore(tmp_path / "vault.passguard")
    store.save_pin("112233", "AnotherStrongPass!")
    tmp_file = store.filepath.with_name(f"{store.filepath.name}.tmp")
    tmp_file.write_text("temp", encoding="utf-8")

    store.clear()

    assert store.exists() is False
    assert not tmp_file.exists()


def test_corrupt_non_numeric_failed_attempts_clears_pin_file(tmp_path):
    store = PinStore(tmp_path / "vault.passguard")
    store.save_pin("123456", "MyStrongMasterPass!")
    envelope = json.loads(store.filepath.read_text(encoding="utf-8"))
    envelope["failed_attempts"] = "not-a-number"
    store.filepath.write_text(json.dumps(envelope), encoding="utf-8")

    assert store.attempts_remaining() == 0
    with pytest.raises(ValueError, match="corrupted"):
        store.unlock_with_pin("123456")
    assert store.exists() is False


def test_negative_failed_attempts_clamped_to_zero(tmp_path):
    store = PinStore(tmp_path / "vault.passguard", max_attempts=5)
    store.save_pin("123456", "MyStrongMasterPass!")
    envelope = json.loads(store.filepath.read_text(encoding="utf-8"))
    envelope["failed_attempts"] = -10
    store.filepath.write_text(json.dumps(envelope), encoding="utf-8")

    assert store.attempts_remaining() == 5
    with pytest.raises(ValueError, match="4 attempt"):
        store.unlock_with_pin("000000")
    assert store.attempts_remaining() == 4


def test_inflated_max_attempts_clamped_to_store_limit(tmp_path):
    store = PinStore(tmp_path / "vault.passguard", max_attempts=5)
    store.save_pin("123456", "MyStrongMasterPass!")
    envelope = json.loads(store.filepath.read_text(encoding="utf-8"))
    envelope["max_attempts"] = 999
    store.filepath.write_text(json.dumps(envelope), encoding="utf-8")

    assert store.attempts_remaining() == 5
    with pytest.raises(ValueError, match="4 attempt"):
        store.unlock_with_pin("000000")
    assert store.attempts_remaining() == 4
