#!/usr/bin/env python3
"""Generate the signature, key-set, bundle and feed test vectors, or check they are up to date.

    python scripts/make_vectors.py           write them under vectors/
    python scripts/make_vectors.py --check   regenerate in memory; fail if a committed file differs

Ed25519 is deterministic. ML-DSA signing as `cryptography` does it is randomized, so
every ML-DSA signature the vectors use is kept in scripts/ml-dsa-signatures.json, by
public key and message: a signature is made only when none is kept for that pair, and
the file is rewritten with exactly the signatures the vectors use. So the output is the
same on every run, and --check fails if a signature is missing from the file.

TEST_SEEDS are TEST-ONLY private keys: they are published in this repository so
that every implementation can reproduce the vectors. Never use one to sign
anything real.

Each vector file is built by a function that returns its JSON value, and listed
in VECTOR_FILES, so a later part of the spec adds a file by adding a function
and an entry.

Needs: pip install cryptography
"""

import base64
import hashlib
import io
import json
import sys
import warnings
import zipfile
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey

ROOT = Path(__file__).resolve().parent.parent

# Test-only seeds, by "<publisher>/<key id>".
TEST_SEEDS = {
    "acme.example/2026-11": bytes(range(32)),
    "acme.example/2025-06": bytes(range(32, 64)),
    "acme.example/2024-01": bytes(range(64, 96)),
    "other.example/1": bytes(range(96, 128)),
    "acme.example/2027-03": bytes(range(128, 160)),
    # Ed25519 keys, for what Ed25519 still does (records.md § Algorithms).
    "acme.example/2025-01": bytes(range(160, 192)),
    "acme.example/2024-07": bytes(range(192, 224)),
}
# Every test key is ML-DSA-65, made from its 32-byte seed (FIPS 204's ξ), except these.
ED25519_KEYS = {"acme.example/2025-01", "acme.example/2024-07"}
ED = "acme.example/2025-01"
ED_OLD = "acme.example/2024-07"


def alg_of(name):
    return "ed25519" if name in ED25519_KEYS else "ml-dsa-65"


SIGNATURE_CACHE_PATH = ROOT / "scripts" / "ml-dsa-signatures.json"
try:
    SIGNATURE_CACHE = json.loads(SIGNATURE_CACHE_PATH.read_text())
except FileNotFoundError:
    SIGNATURE_CACHE = {}
USED_SIGNATURES = {}

CONTEXTS = {
    "manifest": b"legible-records/v1 manifest\n",
    "feed": b"legible-records/v1 feed\n",
    "keys": b"legible-records/v1 keys\n",
    "intent": b"legible-records/v1 intent\n",
    "record": b"legible-records/v1 record\n",
}


def b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def non_canonical(text):
    """The same bytes as the canonical base64url `text`, spelled with a nonzero unused bit."""
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
    unused = {2: 4, 3: 2}[len(text) % 4]  # 43 chars (32 bytes): 2 unused bits; 86 (64 bytes): 4
    last = alphabet.index(text[-1])
    assert last % (1 << unused) == 0
    return text[:-1] + alphabet[last | 1]


def private_key(name):
    if alg_of(name) == "ed25519":
        return Ed25519PrivateKey.from_private_bytes(TEST_SEEDS[name])
    return MLDSA65PrivateKey.from_seed_bytes(TEST_SEEDS[name])


def public_key(name):
    raw = private_key(name).public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    return b64url(raw)


def raw_sign(name, data, fips_context=None):
    """Sign `data` with the test key `name`; base64url. An ML-DSA signature comes from
    SIGNATURE_CACHE when one is kept for this key and data, so the output is stable."""
    key = private_key(name)
    if alg_of(name) == "ed25519":
        return b64url(key.sign(data))
    ctx = fips_context or b""
    ref = hashlib.sha256(public_key(name).encode() + b"\n" + ctx + b"\n" + data).hexdigest()
    signature = SIGNATURE_CACHE.get(ref)
    if signature is None:
        signature = b64url(key.sign(data, fips_context) if fips_context else key.sign(data))
        SIGNATURE_CACHE[ref] = signature  # one signature per key and data, even within a run
    USED_SIGNATURES[ref] = signature
    return signature


def sign(name, context, message):
    """Sign CONTEXTS[context] + message with the test key `name`; base64url."""
    return raw_sign(name, CONTEXTS[context] + message)


def stored_json(value):
    """JSON as a writer stores a record: sorted keys, 2-space indent, one trailing newline."""
    return (json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")


def signature_file(name, signature, alg=None):
    publisher, key = name.split("/", 1)
    return {"alg": alg or alg_of(name), "publisher": publisher, "key": key, "signature": signature}


def sig_case(case_name, context, message, signature_file_, expect, key="acme.example/2026-11"):
    return {
        "name": case_name,
        "context": context,
        "alg": alg_of(key),
        "public_key": public_key(key),
        "message_b64": b64url(message),
        "signature_file": signature_file_,
        "expect": expect,
    }


MANIFEST = stored_json({
    "$type": "org.legiblerecords.bundle",
    "version": 1,
    "files": [],
    "published_at": "2026-11-24T10:00:00Z",
    "feed": {"id": "acme.example/track", "stream": "policy-acknowledgments"},
})
FEED = stored_json({
    "$type": "org.legiblerecords.feed",
    "version": 1,
    "id": "acme.example/track",
    "updated_at": "2026-11-24T10:00:00Z",
})
KEYS = stored_json({
    "$type": "org.legiblerecords.keys",
    "version": 1,
    "publisher": "acme.example",
    "keys": [{
        "id": "2026-11",
        "alg": "ml-dsa-65",
        "public_key": public_key("acme.example/2026-11"),
        "created_at": "2026-11-24T00:00:00Z",
    }],
})

KEY = "acme.example/2026-11"
MESSAGES = {"manifest": MANIFEST, "feed": FEED, "keys": KEYS}


def signatures():
    cases = [
        sig_case(f"{ctx}-valid", ctx, MESSAGES[ctx],
                 signature_file(KEY, sign(KEY, ctx, MESSAGES[ctx])), "valid")
        for ctx in ("manifest", "feed", "keys")
    ]
    good = sign(KEY, "manifest", MANIFEST)
    # Signed over the bare bytes, with no context string in front.
    bare = raw_sign(KEY, MANIFEST)
    cases.append(sig_case("no-context-prefix", "manifest", MANIFEST,
                          signature_file(KEY, bare), "bad_signature"))
    # Signed as a feed, checked as a manifest.
    cases.append(sig_case("wrong-context", "manifest", MANIFEST,
                          signature_file(KEY, sign(KEY, "feed", MANIFEST)), "bad_signature"))
    changed = bytearray(MANIFEST)
    changed[-2] ^= 0x01
    cases.append(sig_case("one-byte-changed", "manifest", bytes(changed),
                          signature_file(KEY, good), "bad_signature"))
    # ML-DSA's own FIPS 204 context holding Legible Records' context string, instead of the
    # string in front of the message: the FIPS 204 context must be empty.
    in_ctx = raw_sign(KEY, MANIFEST, fips_context=CONTEXTS["manifest"])
    cases.append(sig_case("ml-dsa-fips-context", "manifest", MANIFEST,
                          signature_file(KEY, in_ctx), "bad_signature"))
    # Ed25519 still verifies.
    ed_good = sign(ED, "manifest", MANIFEST)
    cases.append(sig_case("ed25519-valid", "manifest", MANIFEST,
                          signature_file(ED, ed_good), "valid", key=ED))
    # A signature of one alg against a key of the other: the signature can't be the key's.
    cases.append(sig_case("ed25519-signature-ml-dsa-key", "manifest", MANIFEST,
                          signature_file(KEY, ed_good, alg="ed25519"), "bad_signature"))
    cases.append(sig_case("ml-dsa-signature-ed25519-key", "manifest", MANIFEST,
                          signature_file(ED, good, alg="ml-dsa-65"), "bad_signature", key=ED))
    # The length is the signature file's alg's: an Ed25519-sized signature named ml-dsa-65,
    # and an ML-DSA one named ed25519.
    cases.append(sig_case("ml-dsa-signature-ed25519-length", "manifest", MANIFEST,
                          signature_file(KEY, ed_good), "bad_signature_file"))
    cases.append(sig_case("ed25519-signature-ml-dsa-length", "manifest", MANIFEST,
                          signature_file(ED, good, alg="ed25519"), "bad_signature_file", key=ED))
    cases.append(sig_case("unknown-alg", "manifest", MANIFEST,
                          signature_file(KEY, good, alg="rsa"), "unknown_alg"))
    cases.append(sig_case("bad-base64", "manifest", MANIFEST,
                          signature_file(KEY, "not base64!"), "bad_signature_file"))
    # alg is checked before signature is decoded: another algorithm's signature has another length.
    cases.append(sig_case("unknown-alg-other-length", "manifest", MANIFEST,
                          signature_file(KEY, b64url(bytes(256)), alg="rsa"), "unknown_alg"))
    # The right 64 bytes, spelled with a nonzero unused bit: one value, one spelling. (An
    # ML-DSA-65 signature, 3,309 bytes, has no unused bits to set.)
    cases.append(sig_case("non-canonical-signature", "manifest", MANIFEST,
                          signature_file(ED, non_canonical(ed_good)), "bad_signature_file", key=ED))
    return {"cases": cases}


def key_entry(name, created_at, **ends):
    """A key set entry for the test key `name`; `ends` is retired_at and/or revoked_at, or
    overrides any other member (id, alg, public_key)."""
    entry = {
        "id": name.split("/", 1)[1],
        "alg": alg_of(name),
        "public_key": public_key(name),
        "created_at": created_at,
    }
    entry.update(ends)
    return entry


HELD_AT = "2026-06-02T00:00:00Z"  # updated_at of a previous key set
NEW_AT = "2026-11-24T00:00:00Z"  # updated_at of the key set a case is about


def key_set(*entries, publisher="acme.example", updated_at=NEW_AT, recipients=None):
    value = {
        "$type": "org.legiblerecords.keys",
        "version": 1,
        "publisher": publisher,
        "updated_at": updated_at,
        "keys": list(entries),
    }
    if recipients is not None:
        value["recipients"] = list(recipients)
    return value


# Invented age recipients (records.md § Recipient keys): of the form, not real keys.
R1 = "age1pq1testrecipientoneqqqqqqqqqqqqqqqqqqqqqqqqqqqq"
R2 = "age1pq1testrecipienttwoqqqqqqqqqqqqqqqqqqqqqqqqqqqq"
R3 = "age1pq1testrecipientthreeqqqqqqqqqqqqqqqqqqqqqqqqqq"
R_X25519 = "age1testxtwofivefiveonenineqqqqqqqqqqqqqqqqqqqqqqq"


def recipient(rid, value, created_at="2026-11-24T00:00:00Z", rtype="age-pq", **ends):
    entry = {"id": rid, "type": rtype, "recipient": value, "created_at": created_at}
    entry.update(ends)
    return entry


def pin(name, **override):
    """A pinned key, as a connection file gives it."""
    publisher, key = name.split("/", 1)
    return dict({"publisher": publisher, "id": key, "alg": alg_of(name), "public_key": public_key(name)}, **override)


def signer(name):
    """The signer a reader records: publisher and key id, or None for something unsigned."""
    if name is None:
        return None
    publisher, key = name.split("/", 1)
    return {"publisher": publisher, "key": key}


K2024 = ("acme.example/2024-01", "2024-01-01T00:00:00Z")
K2025 = ("acme.example/2025-06", "2025-06-01T00:00:00Z")
K2026 = ("acme.example/2026-11", "2026-11-24T00:00:00Z")
K2027 = ("acme.example/2027-03", "2027-03-01T00:00:00Z")
RETIRED_2026 = {"retired_at": "2027-03-01T00:00:00Z"}
RETIRED = {"retired_at": "2026-11-24T00:00:00Z"}
REVOKED = {"revoked_at": "2026-06-01T00:00:00Z"}


def key_set_cases():
    """Directories under vectors/key-sets/: case.json, keys.json, and keys.sig when signed."""
    cases = []

    def add(name, previous, pins, new, expect, signer=None, **how):
        cases.append((name, previous, pins, new, expect, signer, how))

    def held(*entries, updated_at=HELD_AT):
        return key_set(*entries, updated_at=updated_at)

    # The endorser is active in the previous set; the new set retires it and adds 2026-11.
    prev = held(key_entry(*K2025))
    new = key_set(key_entry(*K2026), key_entry(*K2025, **RETIRED))
    add("endorsed-by-active", prev, [], new, "accepted", signer=K2025[0])
    # The endorser was already retired in the previous set.
    prev = held(key_entry(*K2025, **RETIRED), key_entry(*K2026))
    new = key_set(key_entry(*K2027), key_entry(*K2026), key_entry(*K2025, **RETIRED))
    add("endorsed-by-retired", prev, [], new, "bad_endorsement", signer=K2025[0])
    # The endorser was already revoked in the previous set.
    prev = held(key_entry(*K2025, **REVOKED), key_entry(*K2026))
    new = key_set(key_entry(*K2027), key_entry(*K2026), key_entry(*K2025, **REVOKED))
    add("endorsed-by-revoked", prev, [], new, "bad_endorsement", signer=K2025[0])
    # A key is added and nothing endorses it.
    prev = held(key_entry(*K2025))
    new = key_set(key_entry(*K2026), key_entry(*K2025))
    add("new-key-unsigned", prev, [], new, "needs_approval")
    # Only an end date is added, so nothing needs approval.
    prev = held(key_entry(*K2025), key_entry(*K2026))
    new = key_set(key_entry(*K2025, **RETIRED), key_entry(*K2026))
    add("no-new-key-unsigned", prev, [], new, "accepted")
    # No previous set: the endorser is pinned, and the new set doesn't revoke it.
    new = key_set(key_entry(*K2026), key_entry(*K2025, **RETIRED))
    add("stateless-endorsed-by-pin", None, [pin(K2025[0])], new, "accepted", signer=K2025[0])
    # No previous set: the endorser is a key the reader has no pin for.
    new = key_set(key_entry(*K2027), key_entry(*K2026, **RETIRED_2026), key_entry(*K2025, **RETIRED))
    add("stateless-second-rotation", None, [pin(K2025[0])], new, "needs_approval", signer=K2026[0])
    # Signed with the manifest context instead of the keys context.
    prev = held(key_entry(*K2025))
    new = key_set(key_entry(*K2026), key_entry(*K2025, **RETIRED))
    add("endorsement-wrong-context", prev, [], new, "bad_endorsement",
        signer=K2025[0], context="manifest")

    # Rollback: refused before any endorsement is looked at.
    prev = held(key_entry(*K2025, **REVOKED), key_entry(*K2026))
    new = key_set(key_entry(*K2025), key_entry(*K2026))
    add("unsigned-clears-revoked", prev, [], new, "key_set_rollback")
    prev = held(key_entry(*K2025, **RETIRED), key_entry(*K2026))
    new = key_set(key_entry(*K2025), key_entry(*K2026))
    add("unsigned-clears-retired", prev, [], new, "key_set_rollback")
    # Validly endorsed, but older than the set the reader holds.
    prev = held(key_entry(*K2025), updated_at="2026-11-24T00:00:00Z")
    new = key_set(key_entry(*K2026), key_entry(*K2025, **RETIRED), updated_at="2026-06-01T00:00:00Z")
    add("signed-old-updated-at", prev, [], new, "key_set_rollback", signer=K2025[0])
    prev = held(key_entry(*K2025), key_entry(*K2026))
    new = key_set(key_entry(*K2026))
    add("drops-held-key", prev, [], new, "key_set_rollback")

    # A revoked key's public key comes back under a fresh id. The revoked entry keeps its id
    # but is given other bytes, so that no public key is listed twice (that would be
    # bad_key_set, step 1) and only the rollback rule catches it.
    prev = held(key_entry(*K2025, **REVOKED), key_entry(*K2026))
    reborn = key_entry(*K2025, id="2025-06b")
    rebound = key_entry(*K2025, public_key=public_key(K2027[0]), **REVOKED)
    new = key_set(rebound, key_entry(*K2026), reborn, updated_at=HELD_AT)
    add("revoked-key-new-id", prev, [], new, "key_set_rollback")

    # A key id listed twice: the reader refuses the set, whichever entry it would have read.
    prev = held(key_entry(*K2025, **REVOKED), key_entry(*K2026))
    new = key_set(key_entry(*K2025), key_entry(*K2025, **REVOKED), key_entry(*K2026),
                  updated_at=HELD_AT)
    add("duplicate-id-unrevokes", prev, [], new, "bad_key_set")
    add("duplicate-id-stateless", None, [pin(K2025[0])], new, "bad_key_set")

    # updated_at is compared as an instant: 09:30 at -02:00 is later than 10:00Z, though
    # it sorts earlier as text.
    prev = held(key_entry(*K2025), updated_at="2026-11-24T10:00:00Z")
    new = key_set(key_entry(*K2026), key_entry(*K2025, **RETIRED), updated_at="2026-11-24T09:30:00-02:00")
    add("updated-at-with-offset", prev, [], new, "accepted", signer=K2025[0])

    # More endorsement cases.
    prev = held(key_entry(*K2025))
    new = key_set(key_entry(*K2026), key_entry(*K2025, **REVOKED))
    add("revokes-own-endorser", prev, [], new, "bad_endorsement", signer=K2025[0])
    # A pinned key the new set revokes may not endorse it, stateless or not.
    add("stateless-revokes-own-endorser", None, [pin(K2025[0])], new, "bad_endorsement", signer=K2025[0])
    new = key_set(key_entry(*K2026), key_entry(*K2025, **RETIRED))
    add("pinned-endorser-bad-signature", None, [pin(K2025[0])], new, "bad_endorsement",
        signer=K2025[0], signed_bytes=b"not the key set")
    # Nothing is new, so an endorsement nobody can check changes nothing.
    new = key_set(key_entry(*K2025))
    add("stateless-unpinned-endorser-no-new-key", None, [pin(K2025[0])], new, "accepted",
        signer=K2026[0])
    prev = held(key_entry(*K2025))
    new = key_set(key_entry(*K2026), key_entry(*K2025, **RETIRED))
    add("endorsement-other-publisher", prev, [], new, "bad_endorsement", signer="other.example/1")
    add("endorsement-unknown-alg", prev, [], new, "bad_endorsement", signer=K2025[0], alg="rsa")
    add("endorsement-unparseable", prev, [], new, "bad_endorsement", raw_sig=b"not json\n")

    # Endorsement by a key that is no anchor is no endorsement, with a held set too.
    prev = held(key_entry(*K2025))
    new = key_set(key_entry(*K2027), key_entry(*K2025))
    add("unheld-endorser-new-key", prev, [], new, "needs_approval", signer=K2027[0])
    prev = held(key_entry(*K2025), key_entry(*K2026))
    new = key_set(key_entry(*K2025, **RETIRED), key_entry(*K2026))
    add("unheld-endorser-no-new-key", prev, [], new, "accepted", signer=K2027[0])
    # A pinned key is an anchor beside the held set: it endorses a set that adds 2027-03.
    prev = held(key_entry(*K2025))
    new = key_set(key_entry(*K2027), key_entry(*K2026), key_entry(*K2025))
    add("pinned-endorser-with-held-set", prev, [pin(K2026[0])], new, "accepted", signer=K2026[0])
    # The pin for 2026-11 has other bytes than the held set's 2026-11: that id is no anchor.
    prev = held(key_entry(*K2026))
    new = key_set(key_entry(*K2027), key_entry(*K2026))
    add("pin-conflicts-with-held-set", prev, [pin(K2026[0], public_key=public_key(K2027[0]))], new,
        "needs_approval", signer=K2026[0])
    # The pin for 2026-11 is an alias: the new set lists those bytes as 2026-11-b. A keys.sig
    # naming the pin is no endorsement, so the added key waits for approval.
    new = key_set(key_entry(*K2026, id="2026-11-b"), key_entry(*K2027))
    add("pin-alias-endorser-in-new-set", None, [pin(K2026[0])], new, "needs_approval", signer=K2026[0])
    # A held key whose alg changed is new, so it needs an endorsement.
    prev = held(key_entry(*K2026))
    new = key_set(key_entry(*K2026, alg="ml-dsa-44"))
    add("alg-changed-unsigned", prev, [], new, "needs_approval")

    # An ed25519 key is no endorser (records.md § Algorithms): its keys.sig is no endorsement,
    # held, pinned, or both. Moving to ML-DSA takes a person once (§ Moving to ML-DSA).
    KED = (ED, "2025-01-01T00:00:00Z")
    KED_OLD = (ED_OLD, "2024-07-01T00:00:00Z")
    prev = held(key_entry(*KED))
    new = key_set(key_entry(*K2026), key_entry(*KED))
    add("ed25519-endorser-held", prev, [], new, "needs_approval", signer=ED)
    add("ed25519-endorser-pinned", None, [pin(ED)], new, "needs_approval", signer=ED)
    add("ed25519-endorser-held-and-pinned", prev, [pin(ED)], new, "needs_approval", signer=ED)
    # ... and endorses no Ed25519 key either.
    new = key_set(key_entry(*KED_OLD), key_entry(*KED))
    add("ed25519-endorser-ed25519-key", prev, [], new, "needs_approval", signer=ED)
    # With nothing new, an ed25519 keys.sig changes nothing: ending its key's life needs no
    # endorsement.
    prev = held(key_entry(*KED), key_entry(*K2026))
    new = key_set(key_entry(*KED, revoked_at="2026-11-30T00:00:00Z"), key_entry(*K2026))
    add("ed25519-endorser-no-new-key", prev, [], new, "accepted", signer=ED)
    # Once the ML-DSA key is held, it endorses the next rotation, ed25519 keys or not.
    new = key_set(key_entry(*K2027), key_entry(*K2026, **RETIRED_2026), key_entry(*KED))
    add("ml-dsa-endorser-beside-ed25519", prev, [], new, "accepted", signer=K2026[0])
    # keys.sig's alg isn't its key's: an Ed25519 signature naming the ML-DSA anchor.
    prev = held(key_entry(*K2025))
    new = key_set(key_entry(*K2026), key_entry(*K2025, **RETIRED))
    add("endorsement-alg-not-the-keys", prev, [], new, "bad_endorsement", signer=K2025[0],
        alg="ed25519", signature=sign(ED, "keys", stored_json(new)))
    # A public key of the wrong length for its alg.
    new = key_set(key_entry(*K2026, public_key=public_key(ED)))
    add("ml-dsa-key-ed25519-length", None, [], new, "bad_key_set")
    new = key_set(key_entry(*KED, public_key=public_key(K2026[0])))
    add("ed25519-key-ml-dsa-length", None, [], new, "bad_key_set")

    # Refused in step 1, before anything else.
    new = key_set(key_entry(*K2026), key_entry(*K2026, id="2026-11b"))
    add("same-key-two-ids", None, [pin(K2025[0])], new, "bad_key_set")
    new = key_set(key_entry(*K2026, public_key=non_canonical(public_key(K2026[0]))))
    add("non-canonical-public-key", None, [], new, "bad_key_set")
    add("not-json", None, [pin(K2025[0])], None, "bad_key_set", raw_keys=b"not json\n")
    add("not-a-key-set", None, [pin(K2025[0])], {"$type": "org.legiblerecords.keys", "version": 1},
        "bad_key_set")
    # updated_at more than 24 hours after the reader's clock (2026-12-01T00:00:00Z when not given).
    prev = held(key_entry(*K2025))
    new = key_set(key_entry(*K2025, **RETIRED), updated_at="2026-12-02T00:00:01Z")
    add("updated-at-future", prev, [], new, "bad_key_set")
    new = key_set(key_entry(*K2025, **RETIRED), updated_at="2026-12-02T00:00:00Z")
    add("updated-at-24-hours-ahead", prev, [], new, "accepted")
    new = key_set(key_entry(*K2025, **RETIRED))
    add("updated-at-future-of-now", prev, [], new, "bad_key_set", now="2026-11-22T23:59:59Z")

    # Recipients (records.md § Recipient keys): trusted like keys. A new one needs an
    # endorsement; ending one's life doesn't; the rollback rules cover them.
    RA = recipient("archive-2026-11", R1)
    RB = recipient("archive-2027-03", R2, created_at="2027-03-01T00:00:00Z")
    prev = held(key_entry(*K2025))
    new = key_set(key_entry(*K2025), recipients=[RA])
    add("recipient-new-unsigned", prev, [], new, "needs_approval")
    add("recipient-new-endorsed", prev, [], new, "accepted", signer=K2025[0])
    # With no held set, every recipient is new: unsigned, it waits for a person.
    add("recipient-first-contact-unsigned", None, [], new, "needs_approval")
    add("recipient-first-contact-pinned-endorser", None, [pin(K2025[0])], new, "accepted", signer=K2025[0])
    prev = key_set(key_entry(*K2025), updated_at=HELD_AT, recipients=[RA])
    new = key_set(key_entry(*K2025), recipients=[dict(RA, retired_at="2026-11-24T00:00:00Z")])
    add("recipient-retired-unsigned", prev, [], new, "accepted")
    new = key_set(key_entry(*K2025), recipients=[dict(RA, recipient=R2)])
    add("recipient-changed-unsigned", prev, [], new, "needs_approval")
    new = key_set(key_entry(*K2025), recipients=[RB])
    add("recipient-dropped", prev, [], new, "key_set_rollback")
    new = key_set(key_entry(*K2025))
    add("recipients-dropped-entirely", prev, [], new, "key_set_rollback")
    prev = key_set(key_entry(*K2025), updated_at=HELD_AT,
                   recipients=[dict(RA, revoked_at="2026-06-01T00:00:00Z")])
    new = key_set(key_entry(*K2025), recipients=[RA])
    add("recipient-clears-revoked", prev, [], new, "key_set_rollback", signer=K2025[0])
    new = key_set(key_entry(*K2025), recipients=[
        dict(RA, recipient=R3, revoked_at="2026-06-01T00:00:00Z"), dict(RA, id="archive-2026-11b")])
    add("recipient-revoked-new-id", prev, [], new, "key_set_rollback", signer=K2025[0])
    new = key_set(key_entry(*K2025), recipients=[RA, dict(RA, recipient=R2)])
    add("recipient-duplicate-id", None, [], new, "bad_key_set")
    new = key_set(key_entry(*K2025), recipients=[RA, dict(RA, id="archive-2026-11b")])
    add("recipient-duplicate-value", None, [], new, "bad_key_set")
    new = key_set(key_entry(*K2025), recipients=[dict(RA, recipient=R_X25519)])
    add("recipient-x25519-as-pq", None, [], new, "bad_key_set")
    new = key_set(key_entry(*K2025), recipients=[dict(RA, recipient="age1pq1Upper")])
    add("recipient-pq-uppercase", None, [], new, "bad_key_set")
    # A type the reader doesn't know is kept (a writer skips it), and is new like any other.
    prev = held(key_entry(*K2025))
    new = key_set(key_entry(*K2025), recipients=[recipient("later", "an opaque later recipient", rtype="later-kem")])
    add("recipient-unknown-type-endorsed", prev, [], new, "accepted", signer=K2025[0])

    files = {}
    for name, previous, pins, new, expect, signer_, how in cases:
        stored = how.get("raw_keys") or stored_json(new)
        base = f"key-sets/{name}/"
        case = {"name": name, "previous": previous, "pins": pins, "expect": expect}
        if "now" in how:
            case["now"] = how["now"]
        files[base + "case.json"] = stored_json(case)
        files[base + "keys.json"] = stored
        if "raw_sig" in how:
            files[base + "keys.sig"] = how["raw_sig"]
        elif signer_:
            signed = how.get("signed_bytes", stored)
            files[base + "keys.sig"] = stored_json(signature_file(
                signer_, how.get("signature") or sign(signer_, how.get("context", "keys"), signed),
                alg=how.get("alg")))
    return files


def fingerprint(name):
    """The DNS record's fp for the test key `name` (records.md § Key sets in DNS)."""
    raw = private_key(name).public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return "sha256:" + b64url(hashlib.sha256(raw).digest())


DNS_DOMAIN = "acme.example"
WELL_KNOWN = f"https://{DNS_DOMAIN}/.well-known/legible-records/keys.json"
DELEGATED = "https://records.acme.example/.well-known/legible-records/keys.json"


def dns_cases():
    """Directories under vectors/dns/: case.json, keys.json, and keys.sig when signed."""
    cases = []

    def add(name, txt, new, expect, signer=None, previous=None, pins=(), **how):
        cases.append((name, txt, new, expect, signer, previous, list(pins), how))

    def rec(*pairs):
        return ["; ".join(("v=lr1",) + pairs)]

    fp25, fp26, fp27 = fingerprint(K2025[0]), fingerprint(K2026[0]), fingerprint(K2027[0])
    rotated = key_set(key_entry(*K2026), key_entry(*K2025, **RETIRED))
    ok = {"record": "found", "location": WELL_KNOWN}

    # No record: the key set is read as before.
    add("no-record", [], rotated, {"record": "none", "location": WELL_KNOWN, "key_set": "needs_approval"})
    add("other-txt-only", [["google-site-verification=abc"]], rotated,
        {"record": "none", "location": WELL_KNOWN, "key_set": "needs_approval"})
    add("lr10-is-not-lr1", [["v=lr10; fp=" + fp26]], rotated,
        {"record": "none", "location": WELL_KNOWN, "key_set": "needs_approval"})
    # First contact: the fingerprinted key endorses, so no person is needed.
    add("first-contact", [rec("fp=" + fp26)], rotated, dict(ok, key_set="accepted"), signer=K2026[0])
    add("first-contact-delegated", [rec("fp=" + fp26, "keys=" + DELEGATED)], rotated,
        {"record": "found", "location": DELEGATED, "key_set": "accepted"}, signer=K2026[0])
    add("two-fingerprints", [rec("fp=" + fp25, "fp=" + fp26)], rotated, dict(ok, key_set="accepted"),
        signer=K2026[0])
    add("other-txt-beside", [["google-site-verification=abc"], rec("fp=" + fp26)], rotated,
        dict(ok, key_set="accepted"), signer=K2026[0])
    # The record's strings are joined with nothing between them.
    whole = "v=lr1; fp=" + fp26
    add("split-strings", [[whole[:20], whole[20:]]], rotated, dict(ok, key_set="accepted"), signer=K2026[0])
    add("spaces-and-unknown-names", [["v = lr1 ;  fp = " + fp26 + " ; note=hello ;"]], rotated,
        dict(ok, key_set="accepted"), signer=K2026[0])
    # dns_mismatch: the endorsement isn't by a current ml-dsa-65 key the record fingerprints.
    add("mismatch-other-key", [rec("fp=" + fp27)], rotated, dict(ok, key_set="dns_mismatch"), signer=K2026[0])
    add("mismatch-unsigned", [rec("fp=" + fp26)], rotated, dict(ok, key_set="dns_mismatch"))
    # The set may retire the key that endorses it, as in a rotation, but not revoke it.
    add("fingerprinted-endorser-retired-by-set", [rec("fp=" + fp25)], rotated,
        dict(ok, key_set="accepted"), signer=K2025[0])
    revoking = key_set(key_entry(*K2026), key_entry(*K2025, **REVOKED))
    add("mismatch-fingerprinted-key-revoked", [rec("fp=" + fp25)], revoking,
        dict(ok, key_set="dns_mismatch"), signer=K2025[0])
    add("mismatch-bad-signature", [rec("fp=" + fp26)], rotated, dict(ok, key_set="dns_mismatch"),
        signer=K2026[0], signed_bytes=b"not the key set")
    edset = key_set(key_entry(ED, "2025-01-01T00:00:00Z"))
    add("mismatch-ed25519", [rec("fp=" + fingerprint(ED))], edset, dict(ok, key_set="dns_mismatch"), signer=ED)
    # The set names the domain it was fetched for, not the host it came from.
    elsewhere = key_set(key_entry(*K2026), publisher="records.acme.example")
    add("delegated-names-host", [rec("fp=" + fp26, "keys=" + DELEGATED)], elsewhere,
        {"record": "found", "location": DELEGATED, "key_set": "bad_key_set"}, signer=K2026[0])
    # A held set: the fingerprints are a further check, never a way in.
    prev = key_set(key_entry(*K2025), updated_at=HELD_AT)
    new = key_set(key_entry(*K2027), key_entry(*K2025))
    add("held-set-fingerprint-is-no-anchor", [rec("fp=" + fp27)], new, dict(ok, key_set="needs_approval"),
        signer=K2027[0], previous=prev)
    add("held-set-endorsed-by-held", [rec("fp=" + fp25)], rotated, dict(ok, key_set="accepted"),
        signer=K2025[0], previous=prev)
    add("held-set-mismatch", [rec("fp=" + fp27)], rotated, dict(ok, key_set="dns_mismatch"),
        signer=K2025[0], previous=prev)
    # Rollback is decided before the record is looked at.
    prev = key_set(key_entry(*K2026), key_entry(*K2025, **RETIRED), updated_at="2026-11-30T00:00:00Z")
    add("rollback-before-dns", [rec("fp=" + fp26)], rotated, dict(ok, key_set="key_set_rollback"),
        signer=K2026[0], previous=prev)
    # Pins come first: with a pin for the publisher, the fingerprints aren't anchors.
    add("pinned-reader-fingerprint-is-no-anchor", [rec("fp=" + fp26)], rotated,
        dict(ok, key_set="needs_approval"), signer=K2026[0], pins=[pin(K2027[0])])
    # bad_dns_record: the reader goes on as for a failed lookup.
    bad = {"record": "bad_dns_record"}
    add("two-records", [rec("fp=" + fp26), rec("fp=" + fp25)], rotated, bad)
    add("no-fingerprint", [rec("keys=" + DELEGATED)], rotated, bad)
    add("fingerprint-hex", [rec("fp=sha256:" + hashlib.sha256(b"x").hexdigest())], rotated, bad)
    add("fingerprint-other-hash", [rec("fp=sha512:" + fp26[7:])], rotated, bad)
    add("two-locations", [rec("fp=" + fp26, "keys=" + DELEGATED, "keys=" + DELEGATED)], rotated, bad)
    add("location-http", [rec("fp=" + fp26, "keys=" + DELEGATED.replace("https:", "http:"))], rotated, bad)
    add("location-userinfo", [rec("fp=" + fp26, "keys=https://user:pw@records.acme.example/keys.json")], rotated, bad)
    add("location-not-keys-json", [rec("fp=" + fp26, "keys=https://records.acme.example/keys")], rotated, bad)
    add("pair-without-equals", [rec("fp=" + fp26, "oops")], rotated, bad)

    files = {}
    for name, txt, new, expect, signer_, previous, pins, how in cases:
        stored = stored_json(new)
        base = f"dns/{name}/"
        case = {"name": name, "domain": DNS_DOMAIN, "txt": txt, "previous": previous, "pins": pins,
                "expect": expect}
        files[base + "case.json"] = stored_json(case)
        files[base + "keys.json"] = stored
        if signer_:
            signed = how.get("signed_bytes", stored)
            files[base + "keys.sig"] = stored_json(signature_file(signer_, sign(signer_, "keys", signed)))
    return files


BUNDLE_PUBLISHED_AT = "2026-11-24T10:00:00Z"
FEED_ID = "acme.example/track"
STREAM = "policy-acknowledgments"
# Invented record and attachment, shared by every bundle case.
RECORD_PATH = "records/note/welcome.json"
RECORD = stored_json({
    "$type": "example.note",
    "version": 1,
    "title": "Welcome to Acme",
    "body": "Invented text for a test vector.",
})
ATTACHMENT = b"invented attachment bytes\n"
ATTACHMENT_PATH = "files/" + hashlib.sha256(ATTACHMENT).hexdigest()


def bundle_files():
    return {RECORD_PATH: RECORD, ATTACHMENT_PATH: ATTACHMENT}


def record_set_lines(records):
    """A record set's bytes: canonical lines, sorted by id (records.md § Record sets)."""
    return b"".join(canonical_line(r) for r in sorted(records, key=lambda r: r["id"].encode()))


def es_number(value):
    """A number as ECMAScript writes it (RFC 8785 § 3.2.2.3), the form record-set lines use."""
    x = float(value)
    if x == 0:
        return "0"
    sign = "-" if x < 0 else ""
    mantissa, _, exp = repr(abs(x)).partition("e")
    whole, _, frac = mantissa.partition(".")
    digits = (whole + frac).lstrip("0")
    point = len(whole) - (len(whole + frac) - len((whole + frac).lstrip("0"))) + int(exp or 0)
    digits = digits.rstrip("0")
    k, n = len(digits), point
    if k <= n <= 21:
        text = digits + "0" * (n - k)
    elif 0 < n <= 21:
        text = digits[:n] + "." + digits[n:]
    elif -6 < n <= 0:
        text = "0." + "0" * -n + digits
    else:
        e = n - 1
        text = digits[0] + ("." + digits[1:] if k > 1 else "") + "e" + ("+" if e >= 0 else "-") + str(abs(e))
    return sign + text


def canonical_json(value):
    if value is None or isinstance(value, bool):
        return json.dumps(value)
    if isinstance(value, (int, float)):
        return es_number(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list):
        return "[" + ",".join(canonical_json(v) for v in value) + "]"
    return "{" + ",".join(json.dumps(k, ensure_ascii=False) + ":" + canonical_json(value[k])
                          for k in sorted(value, key=lambda k: k.encode())) + "}"


def canonical_line(record):
    return canonical_json(record).encode() + b"\n"


def bundle_manifest(files, published_at=BUNDLE_PUBLISHED_AT, entries=None, **extra):
    """manifest.json bytes listing `files` (path -> bytes); the manifest never lists itself.

    A record's type and version come from the record; a record set's from its first line,
    with `count` its number of lines. `entries` maps a path to fields that replace or add
    to its entry, for a manifest that is wrong on purpose.
    """
    listed = []
    for path in sorted(files):
        entry = {"path": path, "sha256": hashlib.sha256(files[path]).hexdigest()}
        if path.endswith(".ndjson"):
            lines = [line for line in files[path].lstrip("\ufeff".encode()).replace(b"\r", b"").split(b"\n") if line]
            first = json.loads(lines[0])
            entry.update(record_type=first["$type"], record_version=first["version"], count=len(lines))
        elif path.startswith("records/"):
            record = json.loads(files[path])
            if isinstance(record, dict):
                entry.update(record_type=record["$type"], record_version=record["version"])
        else:
            entry["media_type"] = "text/plain"
        entry.update((entries or {}).get(path, {}))
        listed.append(entry)
    manifest = {
        "$type": "org.legiblerecords.bundle",
        "version": 1,
        "files": listed,
        "published_at": published_at,
        "feed": {"id": FEED_ID, "stream": STREAM},
    }
    if published_at is None:
        del manifest["published_at"]
    manifest.update(extra)
    return stored_json(manifest)


def zip_bytes(entries, repeated=()):
    """A zip that is the same bytes on every run: sorted entries, fixed date, deflate.

    `repeated` is a list of (path, bytes) written again after the sorted entries, for a
    zip with two entries of one name.
    """
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z, warnings.catch_warnings():
        warnings.simplefilter("ignore")  # zipfile warns about a repeated name; that is the point
        for path, data in [(p, entries[p]) for p in sorted(entries)] + list(repeated):
            info = zipfile.ZipInfo(path, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o644 << 16
            z.writestr(info, data, compresslevel=9)
    return out.getvalue()


def bundle_cases():
    """Directories under vectors/bundles/: case.json and bundle.zip."""
    cases = []

    def add(name, trust, expect, expected_publisher="acme.example", signer=None, mutate=None,
            files=None, published_at=BUNDLE_PUBLISHED_AT, now=None, repeated=(), entries=None,
            signed_by=None, **extra):
        files = dict(bundle_files() if files is None else files)
        manifest = bundle_manifest(files, published_at, entries, **extra)
        # signed_by: the key that really signs, under signer's name and with its own alg.
        by = signed_by or signer
        sig = signature_file(signer, sign(by, "manifest", manifest), alg=alg_of(by)) if signer else None
        entries = dict(files)
        entries["manifest.json"] = mutate(manifest) if mutate else manifest
        if sig:
            entries["manifest.sig"] = stored_json(sig)
        cases.append((name, trust, expected_publisher, expect, entries, now,
                      [(path, entries[path]) for path in repeated]))

    def trust(*sets, pins=()):
        return {"pins": list(pins), "key_sets": list(sets)}

    active = key_set(key_entry(*K2026))
    verified = {"status": "verified", "publisher": "acme.example", "key": "2026-11"}
    add("signed-active", trust(active), verified, signer=K2026[0])
    # Retired before the bundle was published: still verifies, the key was never compromised.
    retired = key_set(key_entry(*K2026, retired_at="2026-11-24T09:00:00Z"))
    add("signed-retired", trust(retired), verified, signer=K2026[0])
    # Revoked after published_at: a revoked key's dates mean nothing, so it is still refused.
    revoked = key_set(key_entry(*K2026, revoked_at="2026-12-01T00:00:00Z"))
    add("signed-revoked-backdated", trust(revoked), {"error": "revoked_key"}, signer=K2026[0])
    # An Ed25519 signature still verifies (records.md § Algorithms).
    add("signed-ed25519", trust(key_set(key_entry(ED, "2025-01-01T00:00:00Z"))),
        {"status": "verified", "publisher": "acme.example", "key": "2025-01"}, signer=ED)
    # An Ed25519 signature naming the ML-DSA key 2026-11: its alg isn't its key's.
    add("sig-alg-not-the-keys", trust(active), {"error": "bad_signature"}, signer=K2026[0], signed_by=ED)
    add("unsigned", trust(), {"status": "unverified"}, expected_publisher=None)
    add("unsigned-pinned-publisher", trust(pins=[pin(K2026[0])]),
        {"error": "unsigned_from_pinned_publisher"})
    # manifest.json changed after signing; its file hashes are still right.
    add("tampered-manifest", trust(active), {"error": "bad_signature"}, signer=K2026[0],
        mutate=lambda m: m.replace(b"2026-11-24T10:00:00Z", b"2026-11-24T11:00:00Z"))
    # The attachment changed after the manifest was made and signed.
    entries = bundle_files()
    manifest = bundle_manifest(entries)
    entries[ATTACHMENT_PATH] = ATTACHMENT + b"x"
    cases.append(("tampered-file", trust(active), "acme.example", {"error": "bad_bundle"},
                  dict(entries, **{"manifest.json": manifest,
                                   "manifest.sig": stored_json(signature_file(
                                       K2026[0], sign(K2026[0], "manifest", manifest)))}), None, []))
    # Signed by a key the key set doesn't list.
    add("unknown-key", trust(active), {"error": "unknown_key"}, signer=K2027[0])
    # A file in the zip the manifest doesn't list.
    extra = dict(bundle_files(), **{"records/note/extra.json": RECORD})
    manifest = bundle_manifest(bundle_files())
    cases.append(("extra-unlisted-file", trust(active), "acme.example", {"error": "bad_bundle"},
                  dict(extra, **{"manifest.json": manifest,
                                 "manifest.sig": stored_json(signature_file(
                                     K2026[0], sign(K2026[0], "manifest", manifest)))}), None, []))
    # A valid signature by another publisher's trusted key, on a bundle for acme.example's feed.
    other = key_set(key_entry("other.example/1", "2026-01-01T00:00:00Z"), publisher="other.example")
    add("sig-publisher-mismatch", trust(active, other), {"error": "publisher_mismatch"},
        signer="other.example/1")

    # Two entries named manifest.json, both the same signed manifest: refused by name alone.
    add("duplicate-manifest-entry", trust(active), {"error": "bad_bundle"}, signer=K2026[0],
        repeated=["manifest.json"])
    # The manifest changed after signing and a file changed after the manifest: the signature
    # is checked first.
    entries = bundle_files()
    manifest = bundle_manifest(entries)
    entries[ATTACHMENT_PATH] = ATTACHMENT + b"x"
    entries["manifest.sig"] = stored_json(signature_file(K2026[0], sign(K2026[0], "manifest", manifest)))
    entries["manifest.json"] = manifest.replace(b"2026-11-24T10:00:00Z", b"2026-11-24T11:00:00Z")
    cases.append(("bad-signature-and-file", trust(active), "acme.example", {"error": "bad_signature"},
                  entries, None, []))
    # The key set lists 2026-11 with an alg the reader doesn't know.
    other_alg = key_set(key_entry(*K2026, alg="ml-dsa-44"))
    add("key-unknown-alg", trust(other_alg), {"error": "unknown_alg"}, signer=K2026[0])
    # The pin for 2026-11 has other bytes than the held set's 2026-11: neither is trusted.
    add("pin-conflicts-with-key-set", trust(active, pins=[pin(K2026[0], public_key=public_key(K2027[0]))]),
        {"error": "unknown_key"}, signer=K2026[0])
    # The held set revokes the pinned key's public key under another id.
    revoked_elsewhere = key_set(key_entry(*K2026, id="2026-11-old", revoked_at="2026-11-25T00:00:00Z"))
    add("pin-revoked-under-other-id", trust(revoked_elsewhere, pins=[pin(K2026[0])]),
        {"error": "revoked_key"}, signer=K2026[0])
    # The held set lists the pinned key's public key under another id, not revoked: one key has
    # one name, so the pin doesn't count and a signature naming the pinned id is unknown_key.
    alias = key_set(key_entry(*K2026, id="2026-11-b"))
    add("pin-alias-in-key-set", trust(alias, pins=[pin(K2026[0])]), {"error": "unknown_key"}, signer=K2026[0])
    # Trust comes only from a held key set: an unsigned bundle is still refused.
    add("unsigned-key-set-only", trust(active), {"error": "unsigned_from_pinned_publisher"})
    # published_at more than 24 hours after the reader's clock.
    add("published-at-future", trust(active), {"error": "bad_bundle"}, signer=K2026[0],
        published_at="2026-12-02T00:00:01Z")
    add("published-at-future-of-now", trust(active), {"error": "bad_bundle"}, signer=K2026[0],
        now="2026-11-23T09:59:59Z")

    # Record sets (records.md § Record sets). Unsigned unless said otherwise.
    def alert(id_, version=1, **extra):
        return dict({"$type": "example.alert", "version": version, "id": id_, "repo": id_.split("-")[0],
                     "severity": "high"}, **extra)

    alerts = [alert("api-12"), alert("api-7"), alert("web-3")]
    sorted_set = record_set_lines(alerts)
    unverified = {"status": "unverified"}
    bad = {"error": "bad_bundle"}

    def with_set(data, path="records/alert.ndjson", **more):
        return dict(bundle_files(), **{path: data}, **more)

    add("record-set-valid", trust(), unverified, expected_publisher=None, files=with_set(sorted_set))
    # A stream with nothing left (feeds.md § Publishing): no files at all, its type still in
    # `complete`. A valid bundle, so a reader can learn every alert was removed.
    add("empty-complete", trust(active), verified, signer=K2026[0], files={}, complete=["example.alert"])
    add("record-set-signed", trust(active), verified, signer=K2026[0], files=with_set(sorted_set))
    # v2 alerts in the set, a v1 alert under another key in a per-record file.
    add("record-set-mixed-versions", trust(), unverified, expected_publisher=None,
        files=with_set(record_set_lines([alert("api-12", 2), alert("api-7", 2)]),
                       **{"records/alert/web-3.json": stored_json(alert("web-3"))}))
    add("unicode-text", trust(), unverified, expected_publisher=None,
        files=with_set(record_set_lines([alert("api-1", title="Café 漢字")])))
    add("unsorted-lines", trust(), bad, expected_publisher=None,
        files=with_set(canonical_line(alerts[1]) + canonical_line(alerts[0]) + canonical_line(alerts[2])))
    add("repeated-id", trust(), bad, expected_publisher=None,
        files=with_set(canonical_line(alerts[0]) + canonical_line(alert("api-12", severity="low"))))
    add("missing-id", trust(), bad, expected_publisher=None,
        files=with_set(canonical_line({k: v for k, v in alerts[0].items() if k != "id"})))
    add("id-not-a-key", trust(), bad, expected_publisher=None,
        files=with_set(canonical_line(alert("API-1"))))
    add("non-canonical-line", trust(), bad, expected_publisher=None,
        files=with_set(json.dumps(alerts[0], sort_keys=True).encode() + b"\n" + canonical_line(alerts[1])))
    add("crlf-lines", trust(), bad, expected_publisher=None, files=with_set(sorted_set.replace(b"\n", b"\r\n")))
    add("blank-line", trust(), bad, expected_publisher=None,
        files=with_set(canonical_line(alerts[0]) + b"\n" + canonical_line(alerts[1])))
    add("no-final-newline", trust(), bad, expected_publisher=None, files=with_set(sorted_set[:-1]))
    add("bom", trust(), bad, expected_publisher=None, files=with_set("\ufeff".encode() + sorted_set))
    add("count-wrong", trust(), bad, expected_publisher=None, files=with_set(sorted_set),
        entries={"records/alert.ndjson": {"count": 4}})
    add("count-on-record-file", trust(), bad, expected_publisher=None, files=bundle_files(),
        entries={RECORD_PATH: {"count": 1}})
    add("wrong-type-line", trust(), bad, expected_publisher=None,
        files=with_set(record_set_lines([alerts[0], dict(alerts[1], **{"$type": "example.other"})])))
    add("key-in-set-and-file", trust(), bad, expected_publisher=None,
        files=with_set(sorted_set, **{"records/alert/api-12.json": stored_json(alerts[0])}))
    add("set-wrong-path", trust(), bad, expected_publisher=None,
        files=with_set(sorted_set, path="records/alerts/all.ndjson"))
    # Without the type's schema, a reader takes the set's file name as its kind, as it does
    # a per-record folder: a type whose title is vuln-alert is packed at records/vuln-alert.ndjson.
    add("set-named-by-title", trust(), unverified, expected_publisher=None,
        files=with_set(sorted_set, path="records/vuln-alert.ndjson"))
    # A per-record file's name is its record's id.
    add("stem-differs-from-id", trust(), bad, expected_publisher=None,
        files=dict(bundle_files(), **{"records/alert/other.json": stored_json(alert("api-12"))}))
    # Numbers are written as ECMAScript writes them (RFC 8785).
    numbers = alert("n-1", cvss=7.5, probability=0.00001, tiny=1e-7, huge=1e21, count=123456789,
                    delta=-3, zero=0, half=0.5)
    add("numbers-canonical", trust(), unverified, expected_publisher=None,
        files=with_set(canonical_line(numbers)))
    def number_text(old, new):
        return with_set(canonical_line(numbers).replace(old, new))
    add("number-exponent-form", trust(), bad, expected_publisher=None,
        files=number_text(b'"probability":0.00001', b'"probability":1e-05'))
    add("number-trailing-zero", trust(), bad, expected_publisher=None,
        files=number_text(b'"cvss":7.5', b'"cvss":7.50'))
    add("number-beyond-double", trust(), bad, expected_publisher=None,
        files=number_text(b'"count":123456789', b'"count":18446744073709551616'))
    add("number-nan", trust(), bad, expected_publisher=None,
        files=number_text(b'"count":123456789', b'"count":NaN'))
    # Types are exact: true isn't 1, and a manifest's count and record_type have their types.
    add("line-version-true", trust(), bad, expected_publisher=None,
        files=with_set(canonical_line(dict(alerts[0], version=True))),
        entries={"records/alert.ndjson": {"record_version": 1}})
    add("count-true", trust(), bad, expected_publisher=None,
        files=with_set(canonical_line(alerts[0])), entries={"records/alert.ndjson": {"count": True}})
    add("record-type-not-string", trust(), bad, expected_publisher=None,
        files=with_set(sorted_set), entries={"records/alert.ndjson": {"record_type": 5}})
    add("record-file-not-object", trust(), bad, expected_publisher=None,
        files=dict(bundle_files(), **{"records/alert/a-1.json": b"[1,2]\n"}),
        entries={"records/alert/a-1.json": {"record_type": "example.alert", "record_version": 1}})
    add("record-path-too-deep", trust(), bad, expected_publisher=None,
        files=dict(bundle_files(), **{"records/alert/x/a-1.json": stored_json(alert("a-1"))}))

    files = {}
    for name, trust_, expected_publisher, expect, entries, now, repeated in cases:
        base = f"bundles/{name}/"
        case = {"name": name, "trust": trust_, "expected_publisher": expected_publisher, "expect": expect}
        if now is not None:
            case["now"] = now
        files[base + "case.json"] = stored_json(case)
        files[base + "bundle.zip"] = zip_bytes(entries, repeated)
    return files


# Feeds. Every feed case reads acme.example/track, with three streams.
FEED_STREAMS = [STREAM, "access-reviews", "incidents"]
FEED_OLD = "2026-11-24T09:00:00Z"
FEED_HELD = "2026-11-24T10:00:00Z"  # when the reader last accepted the feed and its bundles
FEED_NEW = "2026-11-24T11:00:00Z"
FEED_LATER = "2026-11-24T12:00:00Z"
FEED_URL = "https://feeds.acme.example/track/"


def feed_bundle(stream, published_at, revision=1, feed_id=FEED_ID, signer=K2026[0], tamper=False):
    """`published_at` None leaves it out of the manifest."""
    """A stream's bundle zip: one invented record and the shared attachment, signed for the feed."""
    files = {
        f"records/note/{stream}.json": stored_json({
            "$type": "example.note",
            "version": 1,
            "title": f"Invented note for {stream}",
            "body": f"Invented text for a test vector, revision {revision}.",
        }),
        ATTACHMENT_PATH: ATTACHMENT,
    }
    manifest = bundle_manifest(files, published_at, feed={"id": feed_id, "stream": stream})
    entries = dict(files, **{"manifest.json": manifest})
    if signer:
        entries["manifest.sig"] = stored_json(signature_file(signer, sign(signer, "manifest", manifest)))
    if tamper:
        entries[ATTACHMENT_PATH] = ATTACHMENT + b"x"
    return zip_bytes(entries)


def sha256_hex(data):
    return hashlib.sha256(data).hexdigest()


def feed_connection(pinned=True):
    connection = {
        "$type": "org.legiblerecords.feed-connection",
        "version": 1,
        "feed": FEED_ID,
        "location": {"kind": "https", "url": FEED_URL},
        "auth": {"method": "bearer", "token_env": "ACME_FEED_TOKEN"},
    }
    if pinned:
        connection["keys"] = [pin(K2026[0])]
    return connection


def feed_dir(streams, updated_at, signer=K2026[0], extra=None, contents=None, paths=None, raw_index=None,
             published=None, feed_id=FEED_ID, tamper_index=None):
    """The files at a feed's base URL, as {path: bytes}.

    `streams` is a list of (stream id, bundle zip bytes). `contents` replaces what is
    stored at a bundle's path; `paths` ({position in streams: path}) replaces the
    `bundle` path an entry gives; `published` ({position: published_at}) replaces the
    `published_at` an entry gives (by default its manifest's); `raw_index` replaces
    feed.json's bytes, and is signed like them; `tamper_index` changes feed.json's bytes
    after they are signed; `extra` adds files beside feed.json.
    """
    listed, files = [], {}
    for position, (stream, data) in enumerate(streams):
        digest = sha256_hex(data)
        path = f"bundles/{digest}.zip"
        files[path] = data
        path = (paths or {}).get(position, path)
        published_at = (published or {}).get(position) or json.loads(read_manifest(data))["published_at"]
        listed.append({
            "id": stream,
            "title": f"Invented stream {stream}",
            "record_types": ["example.note"],
            "bundle": path,
            "sha256": digest,
            "published_at": published_at,
        })
    files.update(contents or {})
    index = stored_json({
        "$type": "org.legiblerecords.feed",
        "version": 1,
        "id": feed_id,
        "publisher": "acme.example",
        "audience": "Monorail, for Track",
        "updated_at": updated_at,
        "streams": listed,
    })
    if raw_index is not None:
        index = raw_index
    files["feed.json"] = index
    if signer:
        files["feed.sig"] = stored_json(signature_file(signer, sign(signer, "feed", index)))
    if tamper_index:
        files["feed.json"] = tamper_index(index)
    files.update(extra or {})
    return files


def read_manifest(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return z.read("manifest.json")


def bundle_signer(data):
    """The signer a reader records for a bundle zip, or None when it is unsigned."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if "manifest.sig" not in z.namelist():
            return None
        sig = json.loads(z.read("manifest.sig"))
    return {"publisher": sig["publisher"], "key": sig["key"]}


def reader_state(bundles, updated_at=FEED_HELD, feed_signer=K2026[0], held_keys=None, approved=()):
    """What a reader holds after accepting `bundles` ({stream: zip bytes}) in a feed at
    `updated_at`, signed by `feed_signer`; `held_keys` is the acme.example key set it holds."""
    return {
        "feed_updated_at": updated_at,
        "feed_signer": signer(feed_signer),
        "streams": {
            stream: {
                "sha256": sha256_hex(data),
                "published_at": json.loads(read_manifest(data))["published_at"],
                "signer": bundle_signer(data),
            }
            for stream, data in bundles.items()
        },
        "key_sets": {"acme.example": held_keys or key_set(key_entry(*K2026))},
        "approved": list(approved),
    }


def cleared_stream(published_at):
    """A stream a revocation cleared: no sha256 or signer, and its published_at kept as a floor."""
    return {"sha256": None, "published_at": published_at, "signer": None}


def served_keys(new, signer_=None):
    """The key-set/ files a publisher serves: keys.json, and keys.sig when `signer_` endorses it."""
    stored = stored_json(new)
    files = {"keys.json": stored}
    if signer_:
        files["keys.sig"] = stored_json(signature_file(signer_, sign(signer_, "keys", stored)))
    return files


def feed_cases():
    """Directories under vectors/feeds/: case.json, and feed/ with the files at the feed's base URL."""
    s0, s1, s2 = FEED_STREAMS
    held = {s: feed_bundle(s, FEED_HELD) for s in FEED_STREAMS}
    newer = {s: feed_bundle(s, FEED_NEW, revision=2) for s in FEED_STREAMS}
    current = list(held.items())
    cases = []

    def add(name, state, files, index, streams, connection=None, keys=None, key_set_=None, now=None,
            after=None):
        """`keys` is the key-set/ files the publisher serves, and `key_set_` what the reader makes of them;
        `after`, when given, is the reader state the poll must leave."""
        expect = {"index": index, "streams": streams}
        if keys is not None:
            expect["key_set"] = key_set_
        if after is not None:
            expect["state"] = after
        cases.append((name, state, files, expect, connection or feed_connection(), keys or {}, now))

    def every(outcome, **others):
        return dict({s: outcome for s in FEED_STREAMS}, **others)

    add("first-read", None, feed_dir(current, FEED_NEW), "ok", every("accepted"))
    add("unchanged", reader_state(held), feed_dir(current, FEED_HELD), "ok", every("unchanged"))
    add("one-changed", reader_state(held), feed_dir([(s0, newer[s0])] + current[1:], FEED_NEW),
        "ok", every("unchanged", **{s0: "accepted"}))
    add("withdrawn", reader_state(held), feed_dir(current[:2], FEED_NEW),
        "ok", every("unchanged", **{s2: "withdrawn"}))
    add("stale-index", reader_state(held), feed_dir(current, FEED_OLD), "stale_feed", {})
    # The reader holds the newer bundle; the feed offers the older signed one again.
    state = reader_state(dict(held, **{s0: newer[s0]}), updated_at=FEED_NEW)
    add("replay", state, feed_dir(current, FEED_LATER), "ok", every("unchanged", **{s0: "replay"}))
    # Different bytes, published at the same instant as the held bundle, written with another offset.
    same_instant = feed_bundle(s0, "2026-11-24T11:00:00+01:00", revision=2)
    add("equal-published-at", reader_state(held), feed_dir([(s0, same_instant)] + current[1:], FEED_NEW),
        "ok", every("unchanged", **{s0: "replay"}))
    add("swapped-streams", reader_state(held),
        feed_dir([(s0, newer[s1]), (s1, newer[s0]), (s2, held[s2])], FEED_NEW),
        "ok", every("unchanged", **{s0: "wrong_stream", s1: "wrong_stream"}))
    other = feed_bundle(s0, FEED_HELD, feed_id="acme.example/other")
    add("other-feed", None, feed_dir([(s0, other)] + current[1:], FEED_NEW),
        "ok", every("accepted", **{s0: "wrong_feed"}))
    # bundles/<sha256 of held[s0]>.zip holds other bytes.
    add("download-mismatch", None,
        feed_dir(current, FEED_NEW, contents={f"bundles/{sha256_hex(held[s0])}.zip": newer[s0]}),
        "ok", every("accepted", **{s0: "download_mismatch"}))
    add("unsigned-index-pinned", None, feed_dir(current, FEED_NEW, signer=None),
        "unsigned_from_pinned_publisher", {})
    # Refused before anything is decrypted, so an empty feed.json.age is enough.
    add("plain-and-encrypted", None, feed_dir(current, FEED_NEW, extra={"feed.json.age": b""}),
        "plain_and_encrypted", {})
    # A stateless reader can't tell an old bundle from a new one; it passes published_at on.
    old = feed_bundle(s0, FEED_OLD, revision=0)
    add("stateless-replay", None, feed_dir([(s0, old)] + current[1:], FEED_NEW), "ok", every("accepted"))
    bad = feed_bundle(s0, FEED_HELD, tamper=True)
    add("one-stream-bad-others-fine", None, feed_dir([(s0, bad)] + current[1:], FEED_NEW),
        "ok", every("accepted", **{s0: "bad_bundle"}))

    # Trust comes only from the key set the reader holds: the connection pins nothing.
    add("unsigned-index-key-set", reader_state(held), feed_dir(current, FEED_NEW, signer=None),
        "unsigned_from_pinned_publisher", {}, connection=feed_connection(pinned=False))
    # Signed, so the signature passes and the index is refused for what it holds.
    add("index-not-json", None, feed_dir(current, FEED_NEW, raw_index=b"not json\n"), "bad_feed", {})
    add("repeated-stream-id", None, feed_dir(current + [(s0, newer[s0])], FEED_NEW), "bad_feed", {})
    # The entry's sha256 is held[s0]'s, but its path names held[s1]'s file.
    add("bundle-path-mismatch", None,
        feed_dir(current, FEED_NEW, paths={0: f"bundles/{sha256_hex(held[s1])}.zip"}), "bad_feed", {})

    # The index and its signature, each case one defect.
    add("index-tampered", None,
        feed_dir(current, FEED_NEW, tamper_index=lambda b: b.replace(b"Monorail, for Track", b"Monorail, for Trace")),
        "bad_signature", {})
    revoked_2025 = key_set(key_entry(*K2026), key_entry(*K2025, **REVOKED), updated_at=HELD_AT)
    add("index-signed-by-revoked", reader_state(held, held_keys=revoked_2025),
        feed_dir(current, FEED_NEW, signer=K2025[0]), "revoked_key", {})
    # Signed by a key of another publisher that the reader doesn't trust: the publisher is
    # checked before the key is looked up.
    add("index-other-publisher", None, feed_dir(current, FEED_NEW, signer="other.example/1"),
        "publisher_mismatch", {})
    add("index-unknown-key", None, feed_dir(current, FEED_NEW, signer=K2027[0]), "unknown_key", {})
    add("index-wrong-id", None, feed_dir(current, FEED_NEW, feed_id="acme.example/other"), "wrong_feed", {})
    add("plain-feed-lists-zip-age", None,
        feed_dir(current, FEED_NEW, paths={0: f"bundles/{sha256_hex(held[s0])}.zip.age"}), "bad_feed", {})
    # The index is dated more than 24 hours after the reader's clock.
    add("index-future-updated-at", None, feed_dir(current, FEED_NEW), "bad_feed", {},
        now="2026-11-23T10:59:59Z")

    # One stream, one defect.
    no_date = feed_bundle(s0, None)
    add("bundle-missing-published-at", None,
        feed_dir([(s0, no_date)] + current[1:], FEED_NEW, published={0: FEED_HELD}),
        "ok", every("accepted", **{s0: "missing_published_at"}))
    # Unsigned throughout, from a publisher the reader doesn't trust: published_at is still required.
    unsigned_feed = [(s0, feed_bundle(s0, None, signer=None))] + [
        (s, feed_bundle(s, FEED_HELD, signer=None)) for s in (s1, s2)]
    add("unsigned-bundle-missing-published-at", None,
        feed_dir(unsigned_feed, FEED_NEW, signer=None, published={0: FEED_HELD}),
        "ok", every("accepted", **{s0: "missing_published_at"}), connection=feed_connection(pinned=False))
    unsigned = feed_bundle(s0, FEED_NEW, revision=2, signer=None)
    add("unsigned-bundle-pinned", None, feed_dir([(s0, unsigned)] + current[1:], FEED_NEW),
        "ok", every("accepted", **{s0: "unsigned_from_pinned_publisher"}))
    add("unsigned-bundle-key-set-only", reader_state(held), feed_dir([(s0, unsigned)] + current[1:], FEED_NEW),
        "ok", every("unchanged", **{s0: "unsigned_from_pinned_publisher"}), connection=feed_connection(pinned=False))
    add("published-at-mismatch", None, feed_dir(current, FEED_NEW, published={0: FEED_NEW}),
        "ok", every("accepted", **{s0: "bad_bundle"}))
    future = feed_bundle(s0, "2026-12-02T00:00:01Z")
    add("bundle-future-published-at", None, feed_dir([(s0, future)] + current[1:], FEED_NEW),
        "ok", every("accepted", **{s0: "bad_bundle"}))

    # The key set the publisher serves on this poll.
    with_2027 = key_set(key_entry(*K2027), key_entry(*K2026))
    add("key-set-rotation-used-at-once", None, feed_dir(current, FEED_NEW, signer=K2027[0]),
        "ok", every("accepted"), keys=served_keys(with_2027, K2026[0]), key_set_="accepted")
    add("key-set-pending-key-unknown", None, feed_dir(current, FEED_NEW, signer=K2027[0]),
        "unknown_key", {}, keys=served_keys(with_2027), key_set_="needs_approval")
    approved = [dict(pin(K2027[0]))]
    add("key-set-approved-key", reader_state(held, approved=approved), feed_dir(current, FEED_NEW, signer=K2027[0]),
        "ok", every("unchanged"), keys=served_keys(with_2027), key_set_="accepted")
    add("key-set-other-publisher", None, feed_dir(current, FEED_NEW),
        "ok", every("accepted"),
        keys=served_keys(key_set(key_entry("other.example/1", "2026-01-01T00:00:00Z"), publisher="other.example")),
        key_set_="bad_key_set")
    add("key-set-future-updated-at", None, feed_dir(current, FEED_NEW),
        "ok", every("accepted"),
        keys=served_keys(key_set(key_entry(*K2026), updated_at="2026-12-02T00:00:01Z")), key_set_="bad_key_set")
    # The connection pins nothing and the reader holds nothing, but the publisher serves a
    # key set: it signs, so an unsigned index from it is refused.
    add("unsigned-index-served-key-set", None, feed_dir(current, FEED_NEW, signer=None),
        "unsigned_from_pinned_publisher", {}, connection=feed_connection(pinned=False),
        keys=served_keys(key_set(key_entry(*K2026))), key_set_="needs_approval")
    # A set waiting for approval still revokes: the pinned 2025-06 signed the index.
    pins_2025_2026 = dict(feed_connection(), keys=[pin(K2025[0]), pin(K2026[0])])
    add("pending-set-revokes-pin", None, feed_dir(current, FEED_NEW, signer=K2025[0]),
        "revoked_key", {}, connection=pins_2025_2026,
        keys=served_keys(key_set(key_entry(*K2027), key_entry(*K2026), key_entry(*K2025, **REVOKED))),
        key_set_="needs_approval")

    # A revocation in the held set (one accepted on this poll included) clears what the key
    # signed: the stream's sha256 and signer go, so it is fetched again next poll, and its
    # published_at stays as the replay floor.
    both = key_set(key_entry(*K2026), key_entry(*K2025), updated_at=HELD_AT)
    revokes_2025 = key_set(key_entry(*K2026), key_entry(*K2025, **REVOKED))
    by_2025 = dict(held, **{s0: feed_bundle(s0, FEED_HELD, signer=K2025[0])})
    cleared = cleared_stream(FEED_HELD)
    after = reader_state(by_2025, updated_at=FEED_NEW, held_keys=revokes_2025)
    after["streams"][s0] = cleared
    add("revoked-key-clears-stream", reader_state(by_2025, held_keys=both),
        feed_dir(list(by_2025.items()), FEED_NEW),
        "ok", every("unchanged", **{s0: "revoked_key"}), keys=served_keys(revokes_2025), key_set_="accepted",
        after=after)
    # The same, and the index is then refused: the stream is still cleared.
    after = reader_state(by_2025, held_keys=revokes_2025)
    after["streams"][s0] = cleared
    add("revoked-key-index-refused", reader_state(by_2025, held_keys=both),
        feed_dir(list(by_2025.items()), FEED_NEW, signer=None),
        "unsigned_from_pinned_publisher", {s0: "revoked_key"}, keys=served_keys(revokes_2025), key_set_="accepted",
        after=after)
    # The thief of 2025-06 signed an index dated ahead. Revoking 2025-06 clears the index's
    # signer but keeps its updated_at: a floor at most 24 hours ahead, never a reopened replay.
    ahead = "2026-12-01T12:00:00Z"
    after = reader_state(held, updated_at=ahead, feed_signer=None, held_keys=revokes_2025)
    add("revoked-key-keeps-watermark",
        reader_state(held, updated_at=ahead, feed_signer=K2025[0], held_keys=both),
        feed_dir(current, FEED_NEW), "stale_feed", {}, keys=served_keys(revokes_2025), key_set_="accepted",
        after=after)
    # A stream cleared by a revocation is later offered an older bundle, signed by a key that
    # is still trusted: the kept published_at refuses it.
    state = reader_state(held, held_keys=revoked_2025)
    state["streams"][s0] = cleared
    older = feed_bundle(s0, FEED_OLD, revision=0)
    add("revoked-stream-older-bundle", state, feed_dir([(s0, older)] + current[1:], FEED_NEW),
        "ok", every("unchanged", **{s0: "replay"}))

    # A revocation in a served set the reader doesn't hold refuses what the key signed on this
    # poll, and changes nothing the reader keeps. Whoever controls the server can serve such a
    # set with no key; if it cleared the floors, the next poll could replay old signed content.
    state = reader_state(held)
    revokes_2026 = key_set(key_entry(*K2027), key_entry(*K2026, **REVOKED))
    add("pending-set-revokes-signer", state, feed_dir(current, FEED_HELD),
        "revoked_key", {}, keys=served_keys(revokes_2026), key_set_="needs_approval", after=state)
    # The next poll: the genuine key set again, with an older index and bundles that 2026-11
    # really signed. The watermark is still there.
    old_feed = [(s, feed_bundle(s, FEED_OLD, revision=0)) for s in FEED_STREAMS]
    add("pending-set-revokes-signer-next-poll", state, feed_dir(old_feed, FEED_OLD),
        "stale_feed", {}, keys=served_keys(key_set(key_entry(*K2026))), key_set_="accepted", after=state)
    # The same revocation in a set refused as key_set_rollback (older than the held set) ...
    add("rollback-set-revokes-signer", state, feed_dir(current, FEED_HELD),
        "revoked_key", {}, keys=served_keys(key_set(key_entry(*K2026, **REVOKED), updated_at=HELD_AT)),
        key_set_="key_set_rollback", after=state)
    # ... and in one refused as bad_endorsement (2026-11 may not endorse a set that revokes it).
    add("bad-endorsement-set-revokes-signer", state, feed_dir(current, FEED_HELD),
        "revoked_key", {}, keys=served_keys(revokes_2026, K2026[0]), key_set_="bad_endorsement", after=state)

    # The connection pins 2026-11's public key as 2026-11; the publisher's key set lists the
    # same bytes as 2026-11-b. One key has one name, so the pin doesn't count and an index
    # signed naming 2026-11 is unknown_key: whether the reader holds that set ...
    alias = key_set(key_entry(*K2026, id="2026-11-b"))
    state = reader_state(held, held_keys=alias)
    add("pin-alias-held-set", state, feed_dir(current, FEED_NEW), "unknown_key", {}, after=state)
    # ... or is served it on this poll, by a stateless reader, waiting for approval.
    add("pin-alias-served-set", None, feed_dir(current, FEED_NEW), "unknown_key", {},
        keys=served_keys(alias), key_set_="needs_approval")

    files = {}
    for name, state, feed_files, expect, connection, keys, now in cases:
        base = f"feeds/{name}/"
        case = {"name": name, "connection": connection, "state": state, "expect": expect}
        if now is not None:
            case["now"] = now
        files[base + "case.json"] = stored_json(case)
        for path, data in feed_files.items():
            files[base + "feed/" + path] = data
        for path, data in keys.items():
            files[base + "key-set/" + path] = data
    return files


PROVENANCE = ("produced_by", "source")


def content_line(record):
    """A record's content line (records.md § Content lines): its canonical line
    without top-level produced_by and source, and without the final newline."""
    return canonical_json({k: v for k, v in record.items() if k not in PROVENANCE})


def content_lines():
    plain = {
        "$type": "tech.monorail.policy.document", "version": 1, "id": "access-control",
        "title": "Access control", "revision": 3, "effective_date": "2026-11-01",
        "status": "published", "body": "# Access control\n\nEveryone uses MFA.",
    }
    provenance = {"produced_by": {"app": "outpost", "build": "2026.11.3"},
                  "source": {"system": "outpost", "as_of": "2026-11-20T09:00:00Z"}}
    cases = [
        ("plain", plain),
        ("provenance-removed", {**plain, **provenance}),
        ("nested-source-kept", {**plain, "details": {"source": "handbook", "produced_by": "people team"}}),
        ("unicode", {**plain, "title": "Zugriffskontrolle für Büros ✓", "body": "Ünïcödé — \u00e9 and 日本"}),
        ("crlf-in-body", {**plain, "body": "line one\r\nline two\ttabbed \"quoted\" \\ back"}),
        ("numbers", {**plain, "score": 0.00001, "big": 1e21, "ratio": 7.5, "whole": 2.0, "neg": -0.0}),
        ("changed-field", {**plain, "revision": 4}),
    ]
    out = []
    for name, record in cases:
        line = content_line(record)
        out.append({"name": name, "record": record, "content_line": line,
                    "sha256": hashlib.sha256(line.encode()).hexdigest()})
    # Record texts that have no canonical form, so no content line: a tool refuses them.
    refused = [
        ("duplicate-key", '{"$type":"tech.monorail.policy.document","id":"access-control","version":1,"title":"A","title":"B"}'),
        ("integer-beyond-double", '{"$type":"tech.monorail.policy.document","id":"access-control","version":1,"count":9007199254740993}'),
        ("long-integer", '{"$type":"tech.monorail.policy.document","id":"access-control","version":1,"count":123456789012345678901234567890}'),
        ("lone-surrogate", '{"$type":"tech.monorail.policy.document","id":"access-control","version":1,"title":"\\ud800"}'),
        ("not-an-object", '["access-control"]'),
    ]
    return {
        "description": "Content lines and their SHA-256 (spec/records.md § Content lines). "
                       "plain and provenance-removed hash alike; changed-field differs. "
                       "Each refused record_text has no canonical form, and a tool refuses it.",
        "cases": out,
        "refused": [{"name": n, "record_text": t} for n, t in refused],
    }


# Intents (spec/intents.md).
INTENT_KEY = "acme.example/2026-11"


def signed_line(intent):
    """intents.md § Signing: the canonical line without sig, without every op's body,
    and without the final newline."""
    unsigned = {k: v for k, v in intent.items() if k != "sig"}
    unsigned["ops"] = [{k: v for k, v in op.items() if k != "body"} for op in intent["ops"]]
    return canonical_json(unsigned).encode()


def sign_intent(intent, key=INTENT_KEY, context="intent", line=None):
    line = signed_line(intent) if line is None else line
    return {**intent, "sig": signature_file(key, sign(key, context, line))}


def record_hash(record):
    return hashlib.sha256(content_line(record).encode()).hexdigest()


def body_bytes(record):
    """An op's body: the record's canonical line (intents.md § Ops)."""
    return canonical_line(record)


ROSTER = {"$type": "tech.monorail.people.roster", "version": 1, "id": "current",
          "produced_by": {"app": "outpost/policies", "build": "12"},
          "people": [{"email": "ana@acme.example", "name": "Ana Lima"}]}
ROSTER_OLD = {"$type": "tech.monorail.people.roster", "version": 1, "id": "current",
              "people": [{"email": "bo@acme.example", "name": "Bo Ström"}]}


def intent(id_, seq=None, prev=None, generation=None, **extra):
    value = {
        "$type": "org.legiblerecords.intent", "version": 1, "id": id_,
        "produced_by": {"app": "outpost/policies", "build": "12"},
        "source": {"system": "outpost", "refs": ["acme.example"]},
        "name": "roster.save", "label": "Roster saved — für Büros",
        "actor": {"person": {"emails": ["ana@acme.example"], "name": "Ana Lima"}, "role": "signer"},
        "at": "2026-12-01T15:04:05.000Z",
        "ops": [{"op": "put",
                 "record": {"type": ROSTER["$type"], "key": "current", "sha256": record_hash(ROSTER)},
                 "previous": record_hash(ROSTER_OLD)}],
    }
    if seq is not None:
        value["log"] = {"seq": seq, **({"prev": prev} if prev else {}), **({"generation": generation} if generation else {})}
    value.update(extra)
    return value


def intent_signature_cases():
    base = intent("01je4m7x2q9v8k3t6r5b0n1c2d")
    good = sign_intent(base)
    with_body = {**good, "ops": [{**good["ops"][0], "body": {
        "sha256": hashlib.sha256(body_bytes(ROSTER)).hexdigest(),
        "name": "roster-current.json", "media_type": "application/json"}}]}
    changed_app = {**good, "produced_by": {"app": "outpost/other", "build": "12"}}
    changed_op = {**good, "ops": [{**good["ops"][0], "previous": record_hash(ROSTER)}]}
    no_provenance = {k: v for k, v in base.items() if k not in PROVENANCE}
    ed_good = sign_intent(base, key=ED)
    cases = [
        ("valid", good, "valid"),
        # A body added after signing: the signed line leaves bodies out.
        ("valid-body-added", with_body, "valid"),
        # The signed line keeps produced_by and source, unlike a content line.
        ("produced-by-changed", changed_app, "bad_signature"),
        ("op-changed", changed_op, "bad_signature"),
        ("signed-over-content-line", sign_intent(base, line=canonical_json(no_provenance).encode()), "bad_signature"),
        ("signed-with-final-newline", sign_intent(base, line=signed_line(base) + b"\n"), "bad_signature"),
        ("signed-over-stored-json", sign_intent(base, line=stored_json(base)), "bad_signature"),
        ("signed-as-manifest", sign_intent(base, context="manifest"), "bad_signature"),
        ("unknown-alg", {**good, "sig": {**good["sig"], "alg": "rsa"}}, "unknown_alg"),
        # An Ed25519 producer's intent still verifies.
        ("ed25519-valid", ed_good, "valid", ED),
        # The right 64 bytes, spelled with a nonzero unused bit (an ML-DSA-65 signature has
        # no unused bits).
        ("non-canonical-signature", {**ed_good, "sig": {**ed_good["sig"], "signature": non_canonical(ed_good["sig"]["signature"])}},
         "bad_signature_file", ED),
    ]
    cases = [c if len(c) == 4 else (*c, INTENT_KEY) for c in cases]
    return [{"name": n, "intent": i, "alg": alg_of(k), "public_key": public_key(k),
             "signed_line": signed_line(i).decode(), "expect": e} for n, i, e, k in cases]


def intent_body_cases():
    put = lambda record, hashed: {"op": "put", "record": {"type": record["$type"], "key": record["id"],
                                                         "sha256": record_hash(hashed)}}
    cases = [
        # The body's content hash ignores produced_by; the body's bytes keep it.
        ("valid", put(ROSTER, ROSTER), body_bytes(ROSTER), "valid"),
        ("valid-provenance-differs", put(ROSTER, {k: v for k, v in ROSTER.items() if k != "produced_by"}),
         body_bytes(ROSTER), "valid"),
        ("another-version", put(ROSTER, ROSTER_OLD), body_bytes(ROSTER), "bad_intent_body"),
        ("not-json", put(ROSTER, ROSTER), b"not a record\n", "bad_intent_body"),
        ("not-an-object", put(ROSTER, ROSTER), b"[\"current\"]\n", "bad_intent_body"),
    ]
    return [{"name": n, "op": op, "body_b64": b64url(body), "expect": e} for n, op, body, e in cases]


def intent_log_cases():
    def chain(start, count, generation="g1", prev=None, first_prev=None):
        out = []
        for seq in range(start, start + count):
            p = first_prev if seq == start and first_prev else prev
            i = intent(f"01je4m7x2q9v8k3t6r5b0n{seq:04d}", seq=seq, prev=p, generation=generation)
            i = sign_intent(i)
            out.append(i)
            prev = hashlib.sha256(content_line(i).encode()).hexdigest()
        return out

    h = lambda i: hashlib.sha256(content_line(i).encode()).hexdigest()
    one_to_five = chain(1, 5)
    cases = []

    def add(name, held, incoming, expect):
        cases.append({"name": name, "held": held, "incoming": incoming, "expect": expect})

    add("in-order", [], one_to_five[:3], [{"outcome": "accepted"}] * 3)
    add("first-read-late", [], one_to_five[3:5], [{"outcome": "accepted"}] * 2)
    six_after_gap = chain(6, 1, first_prev=h(one_to_five[4]))
    add("gap", one_to_five[:2], [six_after_gap[0]],
        [{"outcome": "log_gap", "missing": [3, 4, 5]}])
    after_gap = chain(7, 1, first_prev=h(six_after_gap[0]))
    add("gap-then-follows", one_to_five[:2], [six_after_gap[0], after_gap[0]],
        [{"outcome": "log_gap", "missing": [3, 4, 5]}, {"outcome": "accepted"}])
    wrong_prev = sign_intent(intent("01je4m7x2q9v8k3t6r5b0n9003", seq=3, prev=h(one_to_five[0]), generation="g1"))
    add("prev-mismatch", one_to_five[:2], [wrong_prev, one_to_five[2]],
        [{"outcome": "log_rewrite"}, {"outcome": "accepted"}])
    # prev over the signed line (no sig) is not the content hash the spec names.
    prev_signed_line = hashlib.sha256(signed_line(one_to_five[1])).hexdigest()
    over_line = sign_intent(intent("01je4m7x2q9v8k3t6r5b0n9004", seq=3, prev=prev_signed_line, generation="g1"))
    add("prev-over-signed-line", one_to_five[:2], [over_line], [{"outcome": "log_rewrite"}])
    repeat = sign_intent(intent("01je4m7x2q9v8k3t6r5b0n9005", seq=2, prev=h(one_to_five[0]), generation="g1"))
    add("seq-repeats", one_to_five[:2], [repeat], [{"outcome": "log_rewrite"}])
    restored = chain(4, 1, generation="g2", first_prev=h(one_to_five[2]))
    add("new-generation", one_to_five, [restored[0]],
        [{"outcome": "accepted", "lost": [4, 5]}])
    unknown = sign_intent(intent("01je4m7x2q9v8k3t6r5b0n9006", seq=4, prev="00" * 32, generation="g2"))
    add("new-generation-unknown-prev", one_to_five, [unknown], [{"outcome": "log_rewrite"}])
    # A log's prev leaves bodies out, as the signed line does: the same chain read with each
    # put's body attached follows, and a prev taken over an intent with its body is a rewrite.
    def with_body(i):
        out = json.loads(json.dumps(i))
        for op in out["ops"]:
            if op["op"] == "put":
                op["body"] = {"sha256": hashlib.sha256(body_bytes(ROSTER)).hexdigest(),
                              "name": "current.json", "media_type": "application/json"}
        return out
    add("bodies-attached", [with_body(x) for x in one_to_five[:2]], [with_body(one_to_five[2])],
        [{"outcome": "accepted"}])
    over_body = sign_intent(intent("01je4m7x2q9v8k3t6r5b0n9007", seq=3, prev=h(with_body(one_to_five[1])),
                                   generation="g1"))
    add("prev-over-body", [with_body(x) for x in one_to_five[:2]], [over_body], [{"outcome": "log_rewrite"}])
    return cases


def intents():
    return {
        "description": "Intents (spec/intents.md). signatures: each intent's signed line and the outcome "
                       "of checking its sig with public_key. bodies: an op and its body's bytes, valid or "
                       "bad_intent_body. logs: a reader holding held (oldest first) reads incoming in order; "
                       "expect gives the outcome for each, with missing seqs for log_gap and lost seqs for a "
                       "new generation.",
        "signatures": intent_signature_cases(),
        "bodies": intent_body_cases(),
        "logs": intent_log_cases(),
    }


# Record signatures (spec/records.md § Record signatures).
RECORD_KEY = "acme.example/2026-11"


def record_signed_line(record):
    """records.md § Record signatures: the content line without sig."""
    return content_line({k: v for k, v in record.items() if k != "sig"}).encode()


def sign_record(record, key=RECORD_KEY, context="record", line=None):
    line = record_signed_line(record) if line is None else line
    return {**record, "sig": signature_file(key, sign(key, context, line))}


def message(id_, at, parents=None, thread=None, **extra):
    value = {"$type": "org.legiblerecords.message", "version": 1, "id": id_,
             "produced_by": {"app": "outpost/threads", "build": "3"},
             "origin": "recorded", "actor": {"emails": ["ana@acme.example"], "name": "Ana Lima"},
             "at": at, "method": "sso"}
    if thread is not None:
        value["thread"] = {"type": "org.legiblerecords.message", "key": thread["id"],
                           "publisher": "acme.example", "sha256": record_hash(thread)}
        value["parents"] = parents
    value.update(extra)
    if not any(k in value for k in ("text", "attachments", "subject", "parties")):
        value["text"] = f"Message {id_[-4:]}."
    return value


ROOT_MESSAGE = message("01jf1a2b3c4d5e6f7g8h9j0k1m", "2026-03-02T09:00:00Z",
                       subject="2026 SOC 2 Type II: access reviews",
                       parties=[{"domain": "acme.example", "role": "client"},
                                {"domain": "auditor.example", "role": "auditor"}],
                       text="Opening the thread for **access reviews**.")


def record_signature_cases():
    base = message("01jf2k8q4m6n7p9r0s1t2v3w4x", "2026-03-04T15:20:00Z", parents=[record_hash(ROOT_MESSAGE)],
                   thread=ROOT_MESSAGE, text="Here is the population — für Büros.")
    good = sign_record(base)
    ed_good = sign_record(base, key=ED)
    selection = {"$type": "org.legiblerecords.selection", "version": 1, "id": "audit-sample-march",
                 "type": "org.example.access.account", "members": [{"key": "okta-00u1a2b"}],
                 "sample": {"method": "random", "seed": "8813302"}, "at": "2026-03-05T10:00:00Z"}
    cases = [
        ("valid", good, "valid"),
        # The signed line is the content line: new provenance keeps the signature.
        ("valid-provenance-changed", {**good, "produced_by": {"app": "archive", "build": "1"},
                                      "source": {"system": "archive"}}, "valid"),
        ("valid-selection", sign_record(selection), "valid"),
        ("text-changed", {**good, "text": "Here is another population."}, "bad_signature"),
        ("signed-over-canonical-line", sign_record(base, line=canonical_json(base).encode()), "bad_signature"),
        ("signed-with-final-newline", sign_record(base, line=record_signed_line(base) + b"\n"), "bad_signature"),
        ("signed-over-stored-json", sign_record(base, line=stored_json(base)), "bad_signature"),
        ("signed-as-intent", sign_record(base, context="intent"), "bad_signature"),
        ("signed-as-manifest", sign_record(base, context="manifest"), "bad_signature"),
        ("unknown-alg", {**good, "sig": {**good["sig"], "alg": "rsa"}}, "unknown_alg"),
        ("ed25519-valid", ed_good, "valid", ED),
        ("non-canonical-signature", {**ed_good, "sig": {**ed_good["sig"], "signature": non_canonical(ed_good["sig"]["signature"])}},
         "bad_signature_file", ED),
    ]
    cases = [c if len(c) == 4 else (*c, RECORD_KEY) for c in cases]
    return {
        "description": "Record signatures (spec/records.md § Record signatures). Each case gives a record, its "
                       "signed line (its content line without sig), the alg and public key its sig names, and the "
                       "outcome of checking the sig.",
        "cases": [{"name": n, "record": r, "alg": alg_of(k), "public_key": public_key(k),
                   "signed_line": record_signed_line(r).decode(), "expect": e} for n, r, e, k in cases],
    }


def message_attachment_cases():
    pdf = b"%PDF-1.7 access review Q1\n"
    pdf_hash = hashlib.sha256(pdf).hexdigest()
    selection = {"$type": "org.legiblerecords.selection", "version": 1, "id": "active-accounts-2026-03-01",
                 "produced_by": {"app": "outpost/controls", "build": "9"},
                 "type": "org.example.access.account", "filter": {"type": "org.example.access.account",
                                                                   "where": ["status = active"]},
                 "as_of": {"day": "2026-03-01", "zone": "America/New_York"},
                 "members": [{"key": "github-4183920"}, {"key": "okta-00u1a2b"}], "at": "2026-03-01T17:00:00Z"}
    older = {**selection, "members": [{"key": "okta-00u1a2b"}]}
    signed = sign_record({k: v for k, v in selection.items() if k != "produced_by"})

    def file_att(content, file_hash=None):
        att = {"file": {"name": "access-review-q1.pdf", "media_type": "application/pdf", "size": len(pdf),
                        "sha256": file_hash or pdf_hash}}
        if content is not None:
            att["content"] = {"sha256": hashlib.sha256(content).hexdigest(), "name": "access-review-q1.pdf",
                              "media_type": "application/pdf"}
        return att

    def record_att(meant, content):
        att = {"record": {"type": meant["$type"], "key": meant["id"], "publisher": "acme.example",
                          "sha256": record_hash(meant)}}
        if content is not None:
            att["content"] = {"sha256": hashlib.sha256(content).hexdigest(), "name": f"{meant['id']}.json",
                              "media_type": "application/json"}
        return att

    unsigned_of_signed = {k: v for k, v in signed.items() if k != "sig"}
    cases = [
        ("file-valid", file_att(pdf), pdf, "valid"),
        ("file-not-carried", file_att(None), None, "valid"),
        ("file-content-differs", file_att(pdf, file_hash="00" * 32), pdf, "bad_attachment"),
        ("record-valid", record_att(selection, canonical_line(selection)), canonical_line(selection), "valid"),
        # The content hash leaves produced_by out, so a carried copy with other provenance is the version meant.
        ("record-provenance-differs", record_att({k: v for k, v in selection.items() if k != "produced_by"},
                                                  canonical_line(selection)), canonical_line(selection), "valid"),
        ("record-not-carried", record_att(selection, None), None, "valid"),
        ("record-another-version", record_att(older, canonical_line(selection)), canonical_line(selection), "bad_attachment"),
        ("record-signed-valid", record_att(signed, canonical_line(signed)), canonical_line(signed), "valid"),
        # A content hash covers sig: a reference to the record without its sig is another version.
        ("record-hash-without-sig", record_att(unsigned_of_signed, canonical_line(signed)), canonical_line(signed),
         "bad_attachment"),
        ("record-not-json", record_att(selection, b"not a record\n"), b"not a record\n", "bad_attachment"),
        ("record-not-an-object", record_att(selection, b"[\"active-accounts\"]\n"), b"[\"active-accounts\"]\n",
         "bad_attachment"),
        ("record-duplicate-key", record_att(selection, b'{"id":"a","id":"b"}\n'), b'{"id":"a","id":"b"}\n',
         "bad_attachment"),
    ]
    return [{"name": n, "attachment": a, "content_b64": None if c is None else b64url(c), "expect": e}
            for n, a, c, e in cases]


def message_thread_cases():
    root = ROOT_MESSAGE
    R = record_hash(root)
    h = record_hash
    cases = []

    def add(name, messages, expect):
        cases.append({"name": name, "thread": R, "messages": messages, "expect": expect})

    def expect(order, missing=None, conflicts=None, subject="2026 SOC 2 Type II: access reviews", parties=None):
        return {"order": [h(m) for m in order], "missing": missing or {}, "conflicts": conflicts or [],
                "subject": subject, "parties": parties if parties is not None else root["parties"]}

    a = message("01jf2a000000000000000000aa", "2026-03-03T10:00:00Z", [R], root)
    b = message("01jf2b000000000000000000bb", "2026-03-04T10:00:00Z", [h(a)], root)
    add("linear", [b, root, a], expect([root, a, b]))
    # Signed messages: a parent's hash covers its sig.
    sa = sign_record(a)
    sb = message("01jf2b000000000000000000bc", "2026-03-04T10:00:00Z", [h(sa)], root)
    add("signed-parent", [sb, sa, root], expect([root, sa, sb]))
    # Parents come first whatever their at: c's at is the earliest but it follows x and y.
    x = message("01jf3x000000000000000000xx", "2026-03-05T10:00:00Z", [R], root)
    y = message("01jf3y000000000000000000yy", "2026-03-05T09:00:00Z", [R], root)
    c = message("01jf3c000000000000000000cc", "2026-03-05T08:00:00Z", [h(x), h(y)], root)
    add("branches-join", [c, x, y, root], expect([root, y, x, c]))
    # at compares as an instant: +02:00 at 10:00 is 08:00Z, before 09:00Z.
    p = message("01jf4p000000000000000000pp", "2026-03-06T09:00:00Z", [R], root)
    q = message("01jf4q000000000000000000qq", "2026-03-06T10:00:00+02:00", [R], root)
    add("at-as-instant", [p, q, root], expect([root, q, p]))
    # The same at: the smaller id first.
    m1 = message("01jf5b000000000000000000m1", "2026-03-07T09:00:00Z", [R], root)
    m2 = message("01jf5a000000000000000000m2", "2026-03-07T09:00:00Z", [R], root)
    add("same-at-by-id", [m1, m2, root], expect([root, m2, m1]))
    # A parent the reader doesn't hold: shown, and ordered by its held parents only.
    lost = "ab" * 32
    d = message("01jf6d000000000000000000dd", "2026-03-08T09:00:00Z", [h(a), lost], root)
    add("missing-parent", [d, a, root], expect([root, a, d], missing={h(d): [lost]}))
    # The first message comes first, even when another's at is earlier.
    early = message("01jf6e000000000000000000ee", "2026-03-01T09:00:00Z", [lost], root)
    add("first-message-first", [early, root], expect([root, early], missing={h(early): [lost]}))
    # The same message twice is one; a message of another thread isn't a member.
    other_root = message("01jf7r000000000000000000rr", "2026-03-02T09:00:00Z", subject="Another thread",
                         parties=[{"domain": "acme.example"}])
    other = message("01jf7o000000000000000000oo", "2026-03-03T09:00:00Z", [record_hash(other_root)], other_root)
    add("duplicate-and-other-thread", [a, root, a, other, other_root], expect([root, a]))
    # Two messages with one id: both kept, ordered by content hash, and the conflict reported.
    k1 = message("01jf8k000000000000000000kk", "2026-03-09T09:00:00Z", [R], root, text="The first version.")
    k2 = message("01jf8k000000000000000000kk", "2026-03-09T09:00:00Z", [R], root, text="The second version.")
    first_k, second_k = sorted([k1, k2], key=h)
    add("id-conflict", [k1, k2, root], expect([root, first_k, second_k], conflicts=["01jf8k000000000000000000kk"]))
    # Subject and parties follow the messages in order.
    s1 = message("01jf9s000000000000000000s1", "2026-03-10T09:00:00Z", [R], root,
                 subject="2026 SOC 2 Type II: access and change management",
                 parties=[{"domain": "consultant.example", "role": "consultant", "name": "Monorail"}])
    s2 = message("01jf9s000000000000000000s2", "2026-03-11T09:00:00Z", [h(s1)], root,
                 parties=[{"domain": "auditor.example", "removed": True},
                          {"domain": "acme.example", "role": "client", "name": "Acme"}])
    add("subject-and-parties", [s2, s1, root], expect(
        [root, s1, s2], subject="2026 SOC 2 Type II: access and change management",
        parties=[{"domain": "acme.example", "role": "client", "name": "Acme"},
                 {"domain": "consultant.example", "role": "consultant", "name": "Monorail"}]))
    # An earlier at doesn't make an earlier subject win: the last in order does.
    t1 = message("01jfat000000000000000000t1", "2026-03-12T09:00:00Z", [R], root, subject="Renamed by the auditor")
    t2 = message("01jfat000000000000000000t2", "2026-03-12T08:00:00Z", [h(t1)], root, subject="Renamed by the client")
    add("subject-last-in-order", [t2, t1, root], expect([root, t1, t2], subject="Renamed by the client"))
    return cases


def messages():
    return {
        "description": "Messages (spec/messages.md). attachments: an attachment and its content's bytes "
                       "(content_b64, null when this copy doesn't carry it), valid or bad_attachment. threads: "
                       "the messages a reader holds, in no order, and the thread named by its first message's "
                       "content hash; expect gives the members' content hashes in order, each message's parents "
                       "the reader doesn't hold (by content hash), the ids in conflict, and the current subject "
                       "and parties.",
        "attachments": message_attachment_cases(),
        "threads": message_thread_cases(),
    }


# File name under vectors/ -> function returning its JSON value.
VECTOR_FILES = {
    "signatures.json": signatures,
    "content-lines.json": content_lines,
    "intents.json": intents,
    "record-signatures.json": record_signature_cases,
    "messages.json": messages,
}

# Functions returning {path under vectors/: bytes} for vectors kept as directories.
VECTOR_TREES = [key_set_cases, dns_cases, bundle_cases, feed_cases]


def render(value):
    return json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def expected_files():
    """Every generated file: path under vectors/ -> bytes."""
    files = {name: render(build()).encode("utf-8") for name, build in VECTOR_FILES.items()}
    for tree in VECTOR_TREES:
        files.update(tree())
    return files


def main(argv):
    check = "--check" in argv[1:]
    files = expected_files()
    stale = []
    for name, data in files.items():
        path = ROOT / "vectors" / name
        if check:
            if not path.exists() or path.read_bytes() != data:
                stale.append(name)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    # Exactly the ML-DSA signatures the vectors use (see the docstring).
    cache = render(dict(sorted(USED_SIGNATURES.items()))).encode("utf-8")
    if check:
        if not SIGNATURE_CACHE_PATH.exists() or SIGNATURE_CACHE_PATH.read_bytes() != cache:
            print("FAIL scripts/ml-dsa-signatures.json is missing a signature or holds an unused one; "
                  "run python scripts/make_vectors.py")
            stale.append("../scripts/ml-dsa-signatures.json")
    else:
        SIGNATURE_CACHE_PATH.write_bytes(cache)
    if check:
        # A generated directory must hold nothing that isn't generated.
        for tree in sorted({n.split("/", 1)[0] for n in files if "/" in n}):
            for path in sorted((ROOT / "vectors" / tree).rglob("*")):
                rel = path.relative_to(ROOT / "vectors").as_posix()
                if path.is_file() and rel not in files:
                    stale.append(rel)
    for name in stale:
        print(f"FAIL vectors/{name} is missing, out of date or not generated; run python scripts/make_vectors.py")
    if check:
        print(f"{len(files)} vector files checked, {len(stale)} out of date")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
