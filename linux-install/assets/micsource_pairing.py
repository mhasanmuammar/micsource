#!/usr/bin/env python3
"""Host-side helpers for MicSource's Android Wireless debugging QR pairing.

This module is the single, testable place that knows the *documented* ADB
Wi-Fi pairing contract. It is deliberately free of any ADB execution and of
any GTK/libadwaita imports so it can be unit-tested on a plain Python host.

Confirmed contract (see docs/superpowers/specs and AOSP ``adb_wifi.md``):

* Android 11+ "Pair device with QR code" scans a QR whose payload follows the
  WPA3-derived ``WIFI:`` syntax with an ADB-specific type::

      WIFI:T:ADB;S:<service-name>;P:<password>;;

  ``T:ADB`` marks the payload as an ADB pairing string. ``S:`` is repurposed as
  the mDNS service-instance name the phone should advertise on
  ``_adb-tls-pairing._tcp`` (conventionally ``studio-<random>``). ``P:`` is the
  shared secret the host later feeds to ``adb pair`` over stdin.
* The host never transmits the phone's address in the QR. After the phone scans
  it, the phone starts a Pairing Server advertising ``_adb-tls-pairing._tcp``
  under the requested instance name; the host discovers that endpoint over mDNS
  (``adb mdns services``) and runs ``adb pair <phone-ip:port>`` with the
  password, then connects to the separate ``_adb-tls-connect._tcp`` endpoint.

Security: pairing material is short-lived and memory-only. ``PairingMaterial``
redacts the password in ``repr`` so accidental logging cannot leak it, and the
CLI pipes the password to ``adb pair`` on stdin (never argv, config, or logs).
"""

from __future__ import annotations

import enum
import io
import secrets
import string
from dataclasses import dataclass

__all__ = [
    "PAIRING_SERVICE_PREFIX",
    "PairingState",
    "PairingMaterial",
    "ALLOWED_TRANSITIONS",
    "PAIRING_STATE_LABELS",
    "can_transition",
    "generate_service_name",
    "generate_password",
    "build_payload",
    "parse_payload",
    "make_pairing_material",
    "qr_matrix",
    "qr_ascii",
    "qr_png_bytes",
]

# The instance-name prefix Android Studio uses; the phone accepts any instance
# name, but keeping the convention lets the host recognise its own request.
PAIRING_SERVICE_PREFIX = "studio-"

# The QR password must survive the ``;``-separated WPA3 token format, so it is
# drawn from an alphabet that excludes the separators (``;`` and ``:``) and the
# backslash. This mirrors the printable-ASCII secrets Android Studio emits while
# staying unambiguous to parse.
_PASSWORD_ALPHABET = (
    string.ascii_letters + string.digits + "!@#$%^&*()-_=+[]{}<>?/.,~"
)
_PASSWORD_LENGTH = 10
_SERVICE_RANDOM_LENGTH = 10


class PairingState(enum.Enum):
    """Explicit connection states for the progressive-disclosure pairing flow."""

    IDLE = "idle"
    PAIRING = "pairing"            # QR shown, waiting for the phone to scan
    DISCOVERING = "discovering"    # scan seen, waiting for _adb-tls-pairing
    CONNECTING = "connecting"      # paired, connecting _adb-tls-connect
    CONNECTED = "connected"
    ERROR = "error"
    CANCELLED = "cancelled"


# Allowed state transitions. Anything not listed is rejected, which keeps the
# UI honest about what the "next action" can be in each state.
ALLOWED_TRANSITIONS = {
    PairingState.IDLE: {PairingState.PAIRING},
    PairingState.PAIRING: {
        PairingState.DISCOVERING,
        PairingState.CANCELLED,
        PairingState.ERROR,
    },
    PairingState.DISCOVERING: {
        PairingState.CONNECTING,
        PairingState.CANCELLED,
        PairingState.ERROR,
    },
    PairingState.CONNECTING: {
        PairingState.CONNECTED,
        PairingState.CANCELLED,
        PairingState.ERROR,
    },
    PairingState.CONNECTED: {PairingState.IDLE, PairingState.ERROR},
    PairingState.ERROR: {PairingState.IDLE, PairingState.PAIRING},
    PairingState.CANCELLED: {PairingState.IDLE, PairingState.PAIRING},
}


def can_transition(current: PairingState, target: PairingState) -> bool:
    """Return True when moving from ``current`` to ``target`` is permitted."""
    return target in ALLOWED_TRANSITIONS.get(current, set())


# Human-facing label per state, kept here (not in the GTK layer) so the
# state-to-text mapping is unit-testable without a display.
PAIRING_STATE_LABELS = {
    PairingState.IDLE: "Not connected",
    PairingState.PAIRING: "Pairing — scan the QR code",
    PairingState.DISCOVERING: "Pairing — waiting for the phone",
    PairingState.CONNECTING: "Connecting…",
    PairingState.CONNECTED: "Connected",
    PairingState.ERROR: "Pairing failed",
    PairingState.CANCELLED: "Pairing cancelled",
}


def _random_chars(alphabet: str, length: int) -> str:
    return "".join(secrets.choice(alphabet) for _ in range(length))


def generate_service_name() -> str:
    """Return a fresh ``studio-<random>`` mDNS instance name."""
    return PAIRING_SERVICE_PREFIX + _random_chars(
        string.ascii_letters + string.digits, _SERVICE_RANDOM_LENGTH
    )


def generate_password() -> str:
    """Return a fresh pairing password safe for the WPA3 token format."""
    return _random_chars(_PASSWORD_ALPHABET, _PASSWORD_LENGTH)


def build_payload(service_name: str, password: str) -> str:
    """Build the ``WIFI:T:ADB;S:...;P:...;;`` QR payload string."""
    if not service_name:
        raise ValueError("service_name is required")
    if ";" in service_name or ":" in service_name:
        raise ValueError("service_name must not contain ';' or ':'")
    if password is None or ";" in password:
        raise ValueError("password must not be empty or contain ';'")
    return f"WIFI:T:ADB;S:{service_name};P:{password};;"


def parse_payload(text: str) -> dict | None:
    """Parse an ADB QR payload back into its fields, or ``None`` if invalid.

    Only the documented ``T:ADB`` form is accepted; a Wi-Fi network payload or
    malformed input returns ``None`` so callers can fall back to manual entry.
    """
    if not text:
        return None
    stripped = text.strip()
    if not stripped.upper().startswith("WIFI:"):
        return None
    # The first ``;``-token is ``WIFI:T:ADB`` — drop the ``WIFI:`` prefix so the
    # ``T:ADB`` marker is parsed like every other ``key:value`` token.
    tokens = stripped.split(";")
    tokens[0] = tokens[0][len("WIFI:"):]
    fields: dict[str, str] = {}
    for token in tokens:
        if not token or ":" not in token:
            continue
        key, value = token.split(":", 1)
        fields[key] = value
    if fields.get("T") != "ADB":
        return None
    service_name = fields.get("S")
    password = fields.get("P")
    if not service_name or password is None:
        return None
    return {
        "service_name": service_name,
        "password": password,
        "payload": stripped,
    }


@dataclass(frozen=True)
class PairingMaterial:
    """Short-lived pairing secret with a redacting ``repr``.

    The password is intentionally excluded from ``repr``/``str`` so logging the
    object (or an exception that embeds it) cannot leak the shared secret.
    """

    service_name: str
    password: str
    payload: str

    def __repr__(self) -> str:  # pragma: no cover - trivial
        return (
            f"PairingMaterial(service_name={self.service_name!r}, "
            f"password='***', payload='***')"
        )

    __str__ = __repr__


def make_pairing_material(
    service_name: str | None = None, password: str | None = None
) -> PairingMaterial:
    """Generate a fresh :class:`PairingMaterial` (service name + password).

    ``service_name``/``password`` may be supplied to make the flow deterministic
    in tests; production callers leave them unset so ``secrets`` decides.
    """
    service_name = service_name or generate_service_name()
    password = password if password is not None else generate_password()
    return PairingMaterial(
        service_name=service_name,
        password=password,
        payload=build_payload(service_name, password),
    )


def _require_segno():
    try:
        import segno  # vendored, pure-Python; optional at import time
    except Exception as exc:  # pragma: no cover - only if vendoring is broken
        raise RuntimeError(
            "QR rendering requires the vendored 'segno' package"
        ) from exc
    return segno


def qr_matrix(payload: str):
    """Return the QR module matrix (tuple of rows of bools) for ``payload``."""
    return _require_segno().make(payload).matrix


def qr_ascii(payload: str, compact: bool = True) -> str:
    """Render ``payload`` as an ASCII QR code suitable for a terminal."""
    buf = io.StringIO()
    _require_segno().make(payload).terminal(out=buf, compact=compact)
    return buf.getvalue()


def qr_png_bytes(payload: str, scale: int = 8) -> bytes:
    """Render ``payload`` as PNG bytes (in memory; never written to disk)."""
    buf = io.BytesIO()
    _require_segno().make(payload).save(buf, kind="png", scale=scale)
    return buf.getvalue()