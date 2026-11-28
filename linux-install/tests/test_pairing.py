#!/usr/bin/env python3
"""Tests for the MicSource host-side QR pairing contract helper.

These pin the documented ADB Wi-Fi QR payload format, its round-trip parsing,
the pairing state machine, and the secrecy guarantees (the password must never
appear in a repr/str or in the encoded payload's redacted form).
"""

import os
import sys
import unittest

ASSETS = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets")
sys.path.insert(0, ASSETS)

from micsource_pairing import (  # noqa: E402
    ALLOWED_TRANSITIONS,
    PAIRING_STATE_LABELS,
    PairingMaterial,
    PairingState,
    build_payload,
    can_transition,
    generate_password,
    generate_service_name,
    make_pairing_material,
    parse_payload,
)


class PayloadFormatTests(unittest.TestCase):
    def test_build_payload_matches_documented_syntax(self):
        payload = build_payload("studio-abc123", "secret9!")
        self.assertEqual(payload, "WIFI:T:ADB;S:studio-abc123;P:secret9!;;")

    def test_build_payload_rejects_separator_injection(self):
        with self.assertRaises(ValueError):
            build_payload("studio-a;b", "pw")
        with self.assertRaises(ValueError):
            build_payload("studio-a:b", "pw")
        with self.assertRaises(ValueError):
            build_payload("studio-a", "p;w")

    def test_round_trip(self):
        material = make_pairing_material()
        parsed = parse_payload(material.payload)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["service_name"], material.service_name)
        self.assertEqual(parsed["password"], material.password)

    def test_parse_rejects_non_adb_payloads(self):
        self.assertIsNone(parse_payload("WIFI:T:WPA;S:mynet;P:12345678;;"))
        self.assertIsNone(parse_payload("https://example.com"))
        self.assertIsNone(parse_payload(""))
        self.assertIsNone(parse_payload("WIFI:T:ADB;S:only-service;;"))

    def test_generated_fields_have_expected_shape(self):
        name = generate_service_name()
        self.assertTrue(name.startswith("studio-"))
        self.assertEqual(len(name), len("studio-") + 10)
        password = generate_password()
        self.assertEqual(len(password), 10)
        self.assertNotIn(";", password)
        self.assertNotIn(":", password)


class SecrecyTests(unittest.TestCase):
    def test_repr_and_str_redact_password(self):
        material = make_pairing_material()
        self.assertNotIn(material.password, repr(material))
        self.assertNotIn(material.password, str(material))
        self.assertIn("***", repr(material))
        # The service name is not secret and stays visible for correlation.
        self.assertIn(material.service_name, repr(material))

    def test_password_not_in_payload_repr(self):
        material = make_pairing_material()
        # The payload itself obviously contains the password, but the object's
        # textual form must not.
        self.assertNotIn(material.payload, repr(material))


class StateMachineTests(unittest.TestCase):
    def test_happy_path_transitions(self):
        self.assertTrue(can_transition(PairingState.IDLE, PairingState.PAIRING))
        self.assertTrue(can_transition(PairingState.PAIRING, PairingState.DISCOVERING))
        self.assertTrue(can_transition(PairingState.DISCOVERING, PairingState.CONNECTING))
        self.assertTrue(can_transition(PairingState.CONNECTING, PairingState.CONNECTED))

    def test_cannot_skip_states(self):
        self.assertFalse(can_transition(PairingState.IDLE, PairingState.CONNECTED))
        self.assertFalse(can_transition(PairingState.PAIRING, PairingState.CONNECTED))

    def test_error_and_cancel_are_reachable_from_active_states(self):
        for state in (
            PairingState.PAIRING,
            PairingState.DISCOVERING,
            PairingState.CONNECTING,
        ):
            with self.subTest(state=state):
                self.assertTrue(can_transition(state, PairingState.ERROR))
                self.assertTrue(can_transition(state, PairingState.CANCELLED))

    def test_terminal_states_can_restart(self):
        self.assertTrue(can_transition(PairingState.ERROR, PairingState.PAIRING))
        self.assertTrue(can_transition(PairingState.CANCELLED, PairingState.PAIRING))
        self.assertTrue(can_transition(PairingState.CONNECTED, PairingState.IDLE))

    def test_every_state_is_a_key(self):
        self.assertEqual(set(ALLOWED_TRANSITIONS), set(PairingState))

    def test_every_state_has_a_label(self):
        self.assertEqual(set(PAIRING_STATE_LABELS), set(PairingState))
        for state, label in PAIRING_STATE_LABELS.items():
            with self.subTest(state=state):
                self.assertTrue(label)


if __name__ == "__main__":
    unittest.main()