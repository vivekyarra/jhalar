"""Verify portable public Jhalar receipts without the live network or private keys.

Usage: python -m jhalar.verify audit.json

The bundle authenticates included records and checks declared links. It is not
an externally signed completeness manifest: omitted receipts, fraudulent
owner provisioning, and incorrect but genuinely signed work are not detectable
by Ed25519 alone. An independent verifier should pin the original public keys.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .identity import IdentityError, Registry, digest

SCHEMA = "jhalar-audit-v1"


def _need(predicate: bool, message: str) -> None:
    if not predicate:
        raise IdentityError(message)


def _unique_pairs(pairs):
    result = {}
    for k, v in pairs:
        _need(k not in result, f"Duplicate JSON key: {k}")
        result[k] = v
    return result


def load_bundle(path: str | Path) -> dict:
    return json.loads(
        Path(path).read_text(encoding="utf-8-sig"),
        object_pairs_hook=_unique_pairs,
        parse_constant=lambda x: (_ for _ in ()).throw(IdentityError(f"Nonfinite JSON: {x}")),
    )


def make_bundle(cards, envelopes, *, chains=None, witness_links=None, repair_links=None) -> dict:
    """Create portable public audit evidence, without introducing private keys.

    cards may be a Registry.cards mapping or a list of signed cards.
    chains: list of {"job_id": "trip-id", "indices": [0, 1, ...]}.
    witness_links: list of {"worker": 0, "witnesses": [3,4,...]}.
    Repaired chains may reference a common signed prefix. All links are indices
    into the envelope array, which must contain each signed receipt only once.
    """
    result = {
        "schema": SCHEMA, "cards": list(cards.values()) if isinstance(cards, dict) else list(cards),
        "envelopes": list(envelopes),
    }
    if chains is not None:
        result["chains"] = list(chains)
    if witness_links is not None:
        result["witness_links"] = list(witness_links)
    if repair_links is not None:
        result["repair_links"] = list(repair_links)
    return result


def bundle_from_job(cards, job: dict) -> dict:
    """Export the network's actual signed original, witness and repair receipts."""
    envelopes = []
    chains = []
    witness_links = []
    repair_links = []
    originals = []
    by_role = {}
    for step in job["steps"]:
        index = len(envelopes)
        envelope = step["envelope"]
        originals.append(index)
        by_role[envelope["role"]] = index
        envelopes.append(envelope)
        witnesses = []
        for witness in step["witnesses"]:
            witnesses.append(len(envelopes))
            envelopes.append(witness["envelope"])
        if witnesses:
            witness_links.append({"worker": index, "witnesses": witnesses})
    chains.append({"job_id": job["job_id"], "indices": originals})
    repairs = []
    for step in job.get("repair_steps", []):
        repairs.append(len(envelopes))
        envelopes.append(step["envelope"])
    if repairs:
        first = envelopes[repairs[0]]
        chains.append({"job_id": first["job_id"], "indices": repairs})
        repair_links.append({"original": by_role[first["role"]], "repair": repairs[0]})
    return make_bundle(cards, envelopes, chains=chains, witness_links=witness_links, repair_links=repair_links)


def verify_bundle(bundle: dict, *, pinned_keys: dict[str, str] | None = None) -> dict:
    """Rebuild a fresh registry; verify authentic records and declared links.

    pinned_keys, if present, maps each accepted agent ID to its original trusted
    public-key hex. Without it, the registry is only internally authenticated.
    """
    required = {"schema", "cards", "envelopes"}
    allowed = required | {"chains", "witness_links", "repair_links", "metadata"}
    _need(isinstance(bundle, dict) and required <= set(bundle) <= allowed, "Invalid audit bundle schema")
    _need(bundle["schema"] == SCHEMA, "Invalid audit schema version")
    cards, envelopes = bundle["cards"], bundle["envelopes"]
    _need(isinstance(cards, list) and bool(cards), "Expected nonempty card list")
    _need(isinstance(envelopes, list) and bool(envelopes), "Expected nonempty receipt list")
    registry = Registry()
    for i, card in enumerate(cards):
        try:
            bound = registry.register(card)
            if pinned_keys is not None:
                _need(pinned_keys.get(bound["agent_id"]) == bound["public_key"], "Unpinned or changed public key")
        except IdentityError as e:
            raise IdentityError(f"Card {i}: {e}") from e
    for i, envelope in enumerate(envelopes):
        try:
            registry.verify(envelope)
        except IdentityError as e:
            raise IdentityError(f"Envelope {i}: {e}") from e

    def receipt(index: Any) -> dict:
        _need(type(index) is int and 0 <= index < len(envelopes), "Bad receipt index")
        return envelopes[index]

    chains = bundle.get("chains", [])
    witness_links = bundle.get("witness_links", [])
    repair_links = bundle.get("repair_links", [])
    _need(all(isinstance(x,list) for x in (chains, witness_links, repair_links)), "Invalid link arrays")
    chain_links = 0
    seen_chain = set()
    covered_work = set()
    covered_witnesses = set()
    for chain in chains:
        _need(isinstance(chain, dict) and set(chain) == {"job_id", "indices"}, "Invalid chain record")
        indices = chain["indices"]
        _need(isinstance(indices, list) and bool(indices), "Empty or invalid chain")
        members = [receipt(index) for index in indices]
        _need(len(set(indices)) == len(indices), "Duplicate index inside chain")
        _need(tuple(indices) not in seen_chain, "Duplicate chain")
        seen_chain.add(tuple(indices))
        covered_work.update(indices)
        for member in members:
            _need(member["job_id"] == chain["job_id"], "Chain job mismatch")
            _need(member["kind"] == "work", "Non-work receipt in work chain")
        # A full explicit chain can start at arbitrary step if it is a partial
        # export. Numeric steps must be contiguous; string steps unique.
        steps = [m["step"] for m in members]
        _need(len({digest(s) for s in steps}) == len(steps), "Duplicate chain step")
        if all(type(s) is int for s in steps):
            _need(all(b == a + 1 for a,b in zip(steps,steps[1:])), "Noncontiguous chain steps")
        known_roles=("reader","calculator","settler")
        named_role_chain = all(s in known_roles for s in steps)
        if named_role_chain:
            _need(all(s == m["role"] for s,m in zip(steps,members)), "Role/step mismatch")
            _need(all(known_roles.index(b) == known_roles.index(a)+1 for a,b in zip(steps,steps[1:])), "Noncontiguous role chain")
        for previous, current in zip(members,members[1:]):
            _need(previous["output_hash"] == current["input_hash"], "Chain handoff hash mismatch")
            # A named agent/role recipient must match; empty recipient is
            # intentionally unaddressed, so no claim about routing can be made.
            recipient = previous["recipient"]
            _need(recipient == current["agent_id"] if named_role_chain else
                  (not recipient or recipient in (current["agent_id"], current["role"])), "Chain recipient mismatch")
            chain_links += 1
        if named_role_chain and steps[-1] == "settler":
            _need(members[-1]["recipient"] == "requester", "Final recipient mismatch")

    witness_count = 0
    for group in witness_links:
        _need(isinstance(group, dict) and set(group) == {"worker", "witnesses"}, "Invalid witness group")
        worker_index = group["worker"]
        worker = receipt(worker_index)
        _need(worker["kind"] == "work", "Invalid witness target kind")
        indices = group["witnesses"]
        _need(isinstance(indices,list) and bool(indices), "Missing witnesses")
        owners = {worker["owner"]}
        for index in indices:
            witness = receipt(index)
            _need(index not in covered_witnesses, "Duplicate witness link")
            _need(witness["kind"] == "witness", "Invalid witness kind")
            for key in ("job_id","step","role","input_hash"):
                _need(witness[key] == worker[key], f"Witness {key} mismatch")
            _need(witness["owner"] not in owners, "Witness owner not independent")
            _need(witness["recipient"] == worker["agent_id"] if worker["step"] in ("reader","calculator","settler") else
                  (not witness["recipient"] or witness["recipient"] == worker["agent_id"]), "Witness recipient mismatch")
            owners.add(witness["owner"])
            covered_witnesses.add(index)
            witness_count += 1

    repair_count = 0
    seen_repairs = set()
    for link in repair_links:
        _need(isinstance(link,dict) and set(link)=={"original","repair"}, "Invalid repair link")
        original, repaired = receipt(link["original"]), receipt(link["repair"])
        _need(link["repair"] not in seen_repairs, "Duplicate repair link")
        seen_repairs.add(link["repair"])
        _need(original["kind"]==repaired["kind"]=="work", "Repair link must join work receipts")
        _need(repaired["job_id"]==original["job_id"]+"-repair", "Repair job mismatch")
        for key in ("step","role","input_hash"):
            _need(original[key]==repaired[key], f"Repair {key} mismatch")
        repair_count += 1

    # Independently authenticate any unlinked receipts but do not claim a
    # complete chain or adjudication for those records.
    work_count = sum(e["kind"] == "work" for e in envelopes)
    all_witness_count = len(envelopes) - work_count
    return {
        "valid": True, "cards": len(cards), "receipts": len(envelopes),
        "work_receipts": work_count, "witness_receipts": all_witness_count,
        "checked_chains": len(chains), "checked_chain_links": chain_links,
        "checked_witness_links": witness_count, "checked_repair_links": repair_count,
        "unlinked_work": work_count-len(covered_work),
        "unlinked_witnesses": all_witness_count-len(covered_witnesses),
        "keys_pinned": pinned_keys is not None,
        "claim": "Authenticity and declared links only; not completeness or correctness.",
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", help="Public JSON audit bundle")
    parser.add_argument("--keys", help="Optional trusted JSON map of agent IDs to public keys")
    args = parser.parse_args(argv)
    try:
        pins = load_bundle(args.keys) if args.keys else None
        if pins is not None:
            _need(isinstance(pins, dict), "Expected trusted key map")
        report = verify_bundle(load_bundle(args.artifact), pinned_keys=pins)
    except (IdentityError, ValueError, OSError, TypeError) as exc:
        print(json.dumps({"valid": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

