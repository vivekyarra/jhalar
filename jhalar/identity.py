"""Ed25519 identities and replay-safe task receipts.

The registry is the local network's identity directory, not an answer oracle.
A card binds a stable agent ID to one public key, owner and permission set.
Self-signed cards establish key possession at issuance, not real-world ownership:
the trusted deployment must provision owner IDs. Signatures authenticate the
message, not its factual correctness.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import secrets
from collections.abc import Mapping
from threading import RLock
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)


class IdentityError(ValueError):
    """Identity, signature, permission or replay verification failed."""


_UNSET = object()
_CARD_FIELDS = {"schema", "agent_id", "owner", "role", "permissions", "public_key", "signature"}
_ENVELOPE_FIELDS = {
    "schema", "agent_id", "owner", "role", "job_id", "step", "kind",
    "recipient", "nonce", "input", "output", "input_hash", "output_hash",
    "signature",
}
_ALLOWED_PERMISSIONS = frozenset(("work", "witness"))
_CARD_SCHEMA = "jhalar-agent-card-v1"
_ENVELOPE_SCHEMA = "jhalar-envelope-v1"


def _json_value(value: Any) -> Any:
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise IdentityError("Nonfinite numbers cannot be signed")
        return value
    if isinstance(value, (tuple, list)):
        return [_json_value(v) for v in value]
    if isinstance(value, Mapping):
        if any(not isinstance(k, str) for k in value):
            raise IdentityError("JSON keys must be strings")
        return {k: _json_value(v) for k, v in value.items()}
    raise IdentityError(f"Not a supported JSON value: {type(value).__name__}")


def canonical_json(value: Any) -> bytes:
    """Stable UTF-8 canonical bytes for the restricted built-in JSON model."""
    try:
        return json.dumps(
            _json_value(value), sort_keys=True, separators=(",", ":"),
            ensure_ascii=False, allow_nan=False,
        ).encode("utf-8")
    except (TypeError, UnicodeError, RecursionError, ValueError) as exc:
        raise IdentityError(f"Cannot canonicalize JSON: {exc}") from exc


def digest(value: Any) -> str:
    return hashlib.sha256(canonical_json(value)).hexdigest()


def _text(value: Any, name: str, *, empty: bool = False) -> str:
    if not isinstance(value, str) or (not empty and not value.strip()):
        raise IdentityError(f"Invalid {name}")
    if len(value) > 512:
        raise IdentityError(f"{name} exceeds length limit")
    return value


def _key(public_key: str) -> Ed25519PublicKey:
    try:
        raw = bytes.fromhex(public_key)
        if len(raw) != 32 or raw.hex() != public_key:
            raise ValueError("Non-canonical public key")
        return Ed25519PublicKey.from_public_bytes(raw)
    except (ValueError, TypeError, AttributeError) as exc:
        raise IdentityError("Invalid Ed25519 public key") from exc


def _verify_signature(record: Mapping, public_key: str) -> None:
    try:
        sig = bytes.fromhex(record["signature"])
        if len(sig) != 64 or sig.hex() != record["signature"]:
            raise ValueError("Non-canonical signature")
        payload = {k: v for k, v in record.items() if k != "signature"}
        _key(public_key).verify(sig, canonical_json(payload))
    except (InvalidSignature, ValueError, TypeError, KeyError, AttributeError) as exc:
        raise IdentityError("Invalid Ed25519 signature") from exc


class Agent:
    """Local signing identity. Never export the private key."""

    def __init__(
        self, agent_id: str, owner: str, role: str,
        permissions=("work", "witness"),
        private_key: Ed25519PrivateKey | None = None,
    ):
        self.agent_id = _text(agent_id, "agent_id")
        self.owner = _text(owner, "owner")
        self.role = _text(role, "role")
        try:
            self.permissions = tuple(sorted(set(permissions)))
        except TypeError as exc:
            raise IdentityError("Invalid permissions") from exc
        if not self.permissions or not set(self.permissions) <= _ALLOWED_PERMISSIONS:
            raise IdentityError("Unknown or empty permissions")
        if private_key is not None and not isinstance(private_key, Ed25519PrivateKey):
            raise IdentityError("Invalid Ed25519 private key")
        self._private_key = private_key or Ed25519PrivateKey.generate()
        self.public_key = self._private_key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        ).hex()

    @property
    def id(self):
        return self.agent_id

    def _signed(self, payload: dict) -> dict:
        payload = _json_value(payload)
        payload["signature"] = self._private_key.sign(canonical_json(payload)).hex()
        return payload

    def card(self) -> dict:
        return self._signed({
            "schema": _CARD_SCHEMA, "agent_id": self.agent_id,
            "owner": self.owner, "role": self.role,
            "permissions": list(self.permissions), "public_key": self.public_key,
        })

    def sign(
        self, job_id: str, step: int | str, input_data: Any, output_data: Any,
        kind: str = "work", recipient: str = "", nonce: str | None = None,
    ) -> dict:
        _text(job_id, "job_id")
        if not isinstance(step, (int, str)) or isinstance(step, bool) or step == "":
            raise IdentityError("Invalid step")
        if kind not in self.permissions:
            raise IdentityError("Missing permission: " + str(kind))
        _text(recipient, "recipient", empty=True)
        nonce = secrets.token_hex(16) if nonce is None else _text(nonce, "nonce")
        return self._signed({
            "schema": _ENVELOPE_SCHEMA, "agent_id": self.agent_id,
            "owner": self.owner, "role": self.role,
            "job_id": job_id, "step": step, "kind": kind,
            "recipient": recipient, "nonce": nonce,
            "input": input_data, "output": output_data,
            "input_hash": digest(input_data), "output_hash": digest(output_data),
        })


class Registry:
    """Bind cards exactly once; verify and consume signed envelopes atomically.

    consume=False is intended for reading previously accepted historical receipts,
    NOT acceptance of new work. The in-memory journal lasts for this registry's
    lifetime. Production deployments must persist it.
    """

    def __init__(self):
        self._cards: dict[str, dict] = {}
        self._keys: set[str] = set()
        self._seen: set[tuple[str, str]] = set()
        self._lock = RLock()

    def register(self, card: dict | Agent) -> dict:
        if isinstance(card, Agent):
            card = card.card()
        if not isinstance(card, dict) or set(card) != _CARD_FIELDS:
            raise IdentityError("Invalid agent card schema")
        card = copy.deepcopy(card)
        if card["schema"] != _CARD_SCHEMA:
            raise IdentityError("Invalid agent card schema")
        for key in ("agent_id", "owner", "role"):
            _text(card[key], key)
        p = card["permissions"]
        if not isinstance(p, list) or not p or any(not isinstance(i, str) for i in p):
            raise IdentityError("Invalid permissions")
        if p != sorted(set(p)) or not set(p) <= _ALLOWED_PERMISSIONS:
            raise IdentityError("Invalid permissions")
        _verify_signature(card, card["public_key"])
        with self._lock:
            if card["agent_id"] in self._cards:
                raise IdentityError("Agent ID already registered; copied or forged card")
            if card["public_key"] in self._keys:
                raise IdentityError("Public key already assigned to another agent")
            self._cards[card["agent_id"]] = card
            self._keys.add(card["public_key"])
        return copy.deepcopy(card)

    def get(self, agent_id: str) -> dict:
        with self._lock:
            try:
                return copy.deepcopy(self._cards[agent_id])
            except (KeyError, TypeError) as exc:
                raise IdentityError("Unregistered agent") from exc

    @property
    def cards(self) -> dict[str, dict]:
        with self._lock:
            return copy.deepcopy(self._cards)

    def verify(
        self, envelope: dict, *, job_id=None, step=None, input_data=_UNSET,
        kind=None, recipient=None, role=None, agent_id=None, consume=True,
    ) -> bool:
        if not isinstance(envelope, dict) or set(envelope) != _ENVELOPE_FIELDS:
            raise IdentityError("Invalid envelope schema")
        env = copy.deepcopy(envelope)
        if env["schema"] != _ENVELOPE_SCHEMA:
            raise IdentityError("Invalid envelope schema")
        for key in ("agent_id", "owner", "role", "job_id", "nonce", "kind"):
            _text(env[key], key)
        _text(env["recipient"], "recipient", empty=True)
        if (not isinstance(env["step"], (int, str))
                or isinstance(env["step"], bool) or env["step"] == ""):
            raise IdentityError("Invalid step")
        card = self.get(env["agent_id"])
        if (env["owner"], env["role"]) != (card["owner"], card["role"]):
            raise IdentityError("Agent owner/role mismatch")
        if env["kind"] not in card["permissions"]:
            raise IdentityError("Agent permission denied")
        _verify_signature(env, card["public_key"])
        if env["input_hash"] != digest(env["input"]) or env["output_hash"] != digest(env["output"]):
            raise IdentityError("Input/output hash mismatch")
        for name, expected in (
            ("job_id", job_id), ("step", step), ("kind", kind),
            ("recipient", recipient), ("role", role), ("agent_id", agent_id),
        ):
            if expected is not None and env[name] != expected:
                raise IdentityError(f"Unexpected {name}")
        if input_data is not _UNSET and env["input_hash"] != digest(input_data):
            raise IdentityError("Signed input mismatch")
        if consume:
            replay_key = (env["agent_id"], env["nonce"])
            with self._lock:
                if replay_key in self._seen:
                    raise IdentityError("Replay: signed nonce already consumed")
                self._seen.add(replay_key)
        return True


Envelope = dict

