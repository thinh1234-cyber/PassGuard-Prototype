"""Encrypted 6-digit Quick PIN store for PassGuard Prototype.

Mode A1: The vault itself remains encrypted with the user's strong master
password. `pin.passguard` stores only an Argon2id + AES-256-GCM wrapped copy
of that master password protected by a 6-digit PIN, with a strict failed-attempt
counter that deletes the PIN file after 5 consecutive wrong guesses.
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path

from src.crypto import VaultCrypto


PIN_LENGTH = 6
MAX_PIN_ATTEMPTS = 5
PIN_FILENAME = "pin.passguard"
_PIN_ENVELOPE_VERSION = 1


class PinLockedOutError(ValueError):
    """Raised when too many incorrect PIN attempts remove the Quick PIN file."""


def is_valid_pin(pin: str) -> bool:
    return isinstance(pin, str) and len(pin) == PIN_LENGTH and pin.isdigit()


def default_pin_path(vault_filepath: str | os.PathLike[str]) -> Path:
    return Path(vault_filepath).with_name(PIN_FILENAME)


class PinStore:
    def __init__(
        self,
        vault_filepath: str | os.PathLike[str],
        max_attempts: int = MAX_PIN_ATTEMPTS,
    ):
        self.filepath = default_pin_path(vault_filepath)
        self.max_attempts = max_attempts
        self.crypto = VaultCrypto()

    def exists(self) -> bool:
        return self.filepath.exists()

    def _atomic_write_json(self, payload: dict) -> None:
        self.filepath.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.filepath.with_name(f"{self.filepath.name}.tmp")
        tmp_path.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(tmp_path, self.filepath)

    def _read_envelope(self) -> dict:
        data = json.loads(self.filepath.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("version") != _PIN_ENVELOPE_VERSION:
            raise ValueError("Invalid PIN envelope format.")
        if not isinstance(data.get("wrapped_master_password"), str):
            raise ValueError("Missing wrapped master password.")
        return data

    def attempts_remaining(self) -> int:
        if not self.exists():
            return 0
        try:
            data = self._read_envelope()
            failed = max(0, int(data.get("failed_attempts", 0)))
            limit = min(max(1, int(data.get("max_attempts", self.max_attempts))), self.max_attempts)
            return max(0, limit - failed)
        except Exception:
            return 0

    def save_pin(self, pin: str, master_password: str) -> None:
        if not is_valid_pin(pin):
            raise ValueError(f"PIN must be exactly {PIN_LENGTH} digits.")
        if not master_password:
            raise ValueError("Master password cannot be empty.")

        encrypted = self.crypto.encrypt(master_password.encode("utf-8"), pin)
        envelope = {
            "version": _PIN_ENVELOPE_VERSION,
            "failed_attempts": 0,
            "max_attempts": self.max_attempts,
            "wrapped_master_password": base64.b64encode(encrypted).decode("ascii"),
        }
        self._atomic_write_json(envelope)

    def unlock_with_pin(self, pin: str) -> str:
        if not is_valid_pin(pin):
            raise ValueError(f"PIN must be exactly {PIN_LENGTH} digits.")
        if not self.exists():
            raise ValueError("Quick PIN is not configured.")

        try:
            envelope = self._read_envelope()
            wrapped = base64.b64decode(envelope["wrapped_master_password"].encode("ascii"))
            failed = max(0, int(envelope.get("failed_attempts", 0)))
            limit = min(max(1, int(envelope.get("max_attempts", self.max_attempts))), self.max_attempts)
        except Exception as ex:
            self.clear()
            raise ValueError("Quick PIN file was corrupted and removed. Please use your master password.") from ex

        try:
            master_password = self.crypto.decrypt(wrapped, pin).decode("utf-8")
        except Exception as ex:
            failed += 1
            if failed >= limit:
                self.clear()
                raise PinLockedOutError(
                    "Too many incorrect PIN attempts. Quick PIN was removed; please enter your master password."
                ) from ex

            envelope["failed_attempts"] = failed
            envelope["max_attempts"] = limit
            self._atomic_write_json(envelope)
            remaining = max(0, limit - failed)
            raise ValueError(f"Incorrect PIN. {remaining} attempt(s) left.") from ex

        if failed > 0:
            envelope["failed_attempts"] = 0
            self._atomic_write_json(envelope)
        return master_password

    def clear(self) -> None:
        for path in (self.filepath, self.filepath.with_name(f"{self.filepath.name}.tmp")):
            try:
                if path.exists():
                    path.unlink()
            except OSError:
                pass
