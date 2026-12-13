#!/usr/bin/env python3
"""Check that the test vectors are well formed.

This doesn't run an implementation: it checks the vectors themselves, so a
mistake in them is caught before an implementation is tested against it.

- every case has a unique name and the keys its kind needs;
- every expected body is a valid JSON Schema 2020-12 schema;
- every restricted-YAML case expects either a value or a known error;
- every rules case has a short form with a rules list, records that hold and records that
  break a rule, and failures with a pointer to an object in the record, in document order,
  and a message in the form of one shape's template. The tools run the rules themselves.
- every filter evaluation case, re-evaluated by scripts/check_filters.py (parsed and evaluated
  as spec/evaluating-filters.md says, with its own day arithmetic and zone database), gives its expected
  results and reasons; every filter checking case's problems are in the form of a template.

- every key-set case, re-checked under rules written here (the key set validated against
  its schema first, timestamps parsed as strict RFC 3339, the reader's clock from "now"),
  gives its expected outcome;
- every bundle case, opened as a zip and re-checked here (entry names, signature in the
  order of spec/records.md § Reading a signed bundle, trust as in spec/feeds.md § Trust,
  then manifest hashes and file list), gives its expected outcome;
- every feed case, re-checked here step by step in the order of spec/feeds.md § Reading a
  feed (the served key set, revocation, the index, each stream), gives its expected key
  set, index and stream outcomes, and the reader state it expects after the poll; its
  connection and reader state are well formed;
- every intent case, re-checked here: each intent validates against its schema; its signed
  line (spec/intents.md § Signing), rebuilt here, is the one given, and its signature gives
  the expected outcome; each body gives valid or bad_intent_body by its content hash; each
  log, followed from the held intents as § The log says, gives the expected outcomes;
- every record-signature case, re-checked here: the record validates against its schema, its
  signed line (spec/records.md § Record signatures), rebuilt here, is the one given, and its
  signature gives the expected outcome;
- every message case, re-checked here: each attachment's content gives valid or bad_attachment
  (spec/messages.md § Attachments); each thread, assembled as § Reading a thread says, gives the
  expected order, missing parents, conflicts, subject and parties;
- every outcome code a vector expects is in the tables in spec/feeds.md § Outcomes,
  spec/intents.md § Outcomes and spec/messages.md § Outcomes;
- every signature case verifies, or fails with its expected code.

Nothing here is imported from make_vectors.py. LEGIBLE_VECTORS_MUTATION turns a check off,
for scripts/check_mutations.py.

Needs: pip install jsonschema cryptography
"""

import base64
import binascii
import copy
import decimal
import hashlib
import io
import json
import os
import re
from datetime import datetime, timedelta, timezone
import sys
import zipfile
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PublicKey
from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.exceptions import SchemaError

from check_filters import check_checks, check_filters, check_selections
from check_fixtures import load_registry

ROOT = Path(__file__).resolve().parent.parent
YAML_ERRORS = {
    "too_large", "too_deep", "multiple_documents", "anchor", "alias", "tag",
    "non_string_key", "duplicate_key", "syntax", "number_range",
}
# records.md § Algorithms: each alg's public key and signature lengths, in bytes.
ALGS = {"ml-dsa-65": (1952, 3309), "ed25519": (32, 64)}

SIGNATURE_CONTEXTS = {
    "manifest": b"legible-records/v1 manifest\n",
    "feed": b"legible-records/v1 feed\n",
    "keys": b"legible-records/v1 keys\n",
    "intent": b"legible-records/v1 intent\n",
    "record": b"legible-records/v1 record\n",
}
B64URL = re.compile(r"^[A-Za-z0-9_-]*$")
# LEGIBLE_VECTORS_MUTATION=<name>[,<name>…] turns a check off, so that scripts/check_mutations.py
# can show the vectors catch its absence: feed-sig-verify, manifest-sig-verify, zip-names,
# future-skew, served-key-set, revocation-clears, forget-unaccepted, revocation-drops-floors,
# intent-line-keeps-body, intent-line-drops-provenance, intent-body-hash, intent-log-prev,
# record-line-keeps-provenance, attachment-file-hash, attachment-record-hash, message-hash-drops-sig,
# thread-parents-first, thread-at-as-text, thread-first-message-first, thread-conflicts,
# thread-party-removed, thread-subject-latest-at, and the filter-* mutations in check_filters.py.
MUTATIONS = set(filter(None, os.environ.get("LEGIBLE_VECTORS_MUTATION", "").split(",")))
OPTIONS = {"base", "common", "location"}


def outcome_codes(name="feeds.md"):
    """The codes in the table under "## Outcomes" in spec/<name>, or None if it has none."""
    try:
        text = (ROOT / "spec" / name).read_text()
    except OSError:
        return None
    match = re.search(r"^## Outcomes\s*$(.*?)(?=^## |\Z)", text, re.M | re.S)
    if not match:
        return None
    codes = set()
    for row in re.findall(r"^\|([^|]*)\|", match.group(1), re.M):
        codes.update(re.findall(r"`([a-z_]+)`", row))
    return codes or None


def check_schema_language(path, problems):
    data = json.loads(path.read_text())
    names = set()
    for i, case in enumerate(data["cases"]):
        where = f"{path.name} case {i} ({case.get('name')})"
        name = case.get("name")
        if not name or name in names:
            problems.append(f"{where}: missing or duplicate name")
        names.add(name)
        if not isinstance(case.get("schema"), str):
            problems.append(f"{where}: no schema name")
        unknown = set(case.get("options", {})) - OPTIONS
        if unknown:
            problems.append(f"{where}: unknown options {sorted(unknown)}")
        expect = case.get("expect", {})
        if "short" in case:
            if set(expect) not in ({"body"}, {"problems"}):
                problems.append(f"{where}: an expansion case expects exactly body or problems")
            if "body" in expect:
                try:
                    Draft202012Validator.check_schema(expect["body"])
                except SchemaError as err:
                    problems.append(f"{where}: expected body isn't a valid schema: {err.message}")
            for p in expect.get("problems", []):
                if set(p) != {"line", "path", "message"}:
                    problems.append(f"{where}: a problem needs line, path and message")
        elif "body" in case:
            if set(expect) != {"short"}:
                problems.append(f"{where}: a generation case expects short")
            try:
                Draft202012Validator.check_schema(case["body"])
            except SchemaError as err:
                problems.append(f"{where}: input body isn't a valid schema: {err.message}")
        else:
            problems.append(f"{where}: neither short nor body")
    return len(data["cases"])


def check_restricted_yaml(path, problems):
    data = json.loads(path.read_text())
    names = set()
    for i, case in enumerate(data["cases"]):
        where = f"{path.name} case {i} ({case.get('name')})"
        if case.get("name") in names:
            problems.append(f"{where}: duplicate name")
        names.add(case.get("name"))
        if not isinstance(case.get("yaml"), str):
            problems.append(f"{where}: no yaml")
        expect = case.get("expect", {})
        if set(expect) == {"error"}:
            if expect["error"] not in YAML_ERRORS:
                problems.append(f"{where}: unknown error {expect['error']}")
        elif set(expect) != {"value"}:
            problems.append(f"{where}: expects exactly value or error")
    return len(data["cases"])


# The messages of vectors/rules.json, one template per shape. A rule's semantics are run by the
# tools against the file; here only each message's form is checked.
_NAME = r"[A-Za-z_][A-Za-z0-9_-]*"
_KEY = rf"{_NAME}(?:\.{_NAME})*"
_PATH = rf"{_NAME}(?:\[\])?(?:\.{_NAME}(?:\[\])?)*"
_NAMES = rf"(?:{_NAME}, )*{_NAME} or {_NAME}"
_VALUE = r"[^\s,()]+"
_PHRASE = rf"(?:not )*{_VALUE}(?:(?:, {_VALUE})* or {_VALUE})?"
RULE_MESSAGES = {
    "one_of": re.compile(rf"needs exactly one of (?:{_NAME} and {_NAME}|(?:{_NAME}, )+{_NAME} or {_NAME})"),
    "at_most_one": re.compile(rf"{_NAME} and {_NAME} both given"),
    "any_of": re.compile(rf"needs {_NAMES}"),
    "requires": re.compile(rf"{_PHRASE} (?:needs|only when) {_PHRASE}"),
    "before": re.compile(rf"{_NAME} .+ isn't before {_NAME} .+"),
    "not_after": re.compile(rf"{_NAME} .+ is after {_NAME} .+"),
    "ascending": re.compile(rf"{_NAME} isn't in order of {_KEY}"),
    "unique": re.compile(rf"more than one item in {_NAME} has {_KEY} .+"),
    "within": re.compile(rf".+ at {_PATH} isn't among {_PATH}"),
}
RULE_IN_SHORT = re.compile(r"^(\s*)rules:[ \t]*\n(?:\1[ \t]*- \S.*\n)+", re.M)


def objects_in_order(value, pointer=""):
    """Every object in a record, by JSON pointer, in document order: an object before the ones
    inside it, an object's members in property name order (by code point), a list's items in
    index order."""
    if isinstance(value, dict):
        yield pointer
        items = sorted(value.items())
    elif isinstance(value, list):
        items = enumerate(value)
    else:
        return
    for key, child in items:
        step = str(key).replace("~", "~0").replace("/", "~1")
        yield from objects_in_order(child, f"{pointer}/{step}")


def check_rules(path, problems):
    data = json.loads(path.read_text())
    if not isinstance(data.get("description"), str):
        problems.append(f"{path.name}: no description")
    names, shapes = set(), set()
    for i, case in enumerate(data["cases"]):
        where = f"{path.name} case {i} ({case.get('name')})"
        name = case.get("name")
        if not name or name in names:
            problems.append(f"{where}: missing or duplicate name")
        names.add(name)
        unknown = set(case) - {"name", "short", "options", "records"}
        if unknown:
            problems.append(f"{where}: unknown keys {sorted(unknown)}")
        short = case.get("short")
        if not isinstance(short, str) or not RULE_IN_SHORT.search(short):
            problems.append(f"{where}: short isn't a short form with a rules list")
        else:
            shapes.update(re.findall(r"^\s*- ([a-z_]+)\(", short, re.M))
        unknown = set(case.get("options", {})) - OPTIONS
        if unknown:
            problems.append(f"{where}: unknown options {sorted(unknown)}")
        records = case.get("records")
        if not isinstance(records, list) or not records:
            problems.append(f"{where}: no records")
            continue
        if all(r.get("failures") for r in records) or all(not r.get("failures") for r in records):
            problems.append(f"{where}: needs a record that holds and a record that breaks a rule")
        for j, entry in enumerate(records):
            at = f"{where} record {j}"
            if set(entry) != {"record", "failures"} or not isinstance(entry["record"], dict):
                problems.append(f"{at}: a record needs record, an object, and failures")
                continue
            order = {p: n for n, p in enumerate(objects_in_order(entry["record"]))}
            last = -1
            for failure in entry["failures"]:
                if set(failure) != {"pointer", "message"}:
                    problems.append(f"{at}: a failure needs pointer and message")
                    continue
                pointer, message = failure["pointer"], failure["message"]
                if pointer not in order:
                    problems.append(f"{at}: pointer {pointer!r} isn't an object in the record")
                elif order[pointer] < last:
                    problems.append(f"{at}: failure at {pointer!r} is out of document order")
                else:
                    last = order[pointer]
                if not any(t.fullmatch(message) for t in RULE_MESSAGES.values()):
                    problems.append(f"{at}: message {message!r} fits no shape's template")
    missing = set(RULE_MESSAGES) - shapes
    if missing:
        problems.append(f"{path.name}: no case has {sorted(missing)}")
    return len(data["cases"])


def unb64url(text, length):
    """Decode canonical base64url without padding to exactly `length` bytes (any length when
    `length` is None), or None."""
    if not isinstance(text, str) or not B64URL.match(text):
        return None
    try:
        raw = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except (binascii.Error, ValueError):
        return None
    if (length is not None and len(raw) != length) or not raw \
            or base64.urlsafe_b64encode(raw).rstrip(b"=").decode() != text:
        return None
    return raw


def verify_signature(case):
    """What a reader returns for this case: "valid" or an outcome code."""
    sig = case["signature_file"]
    if set(sig) != {"alg", "publisher", "key", "signature"} or not all(
        isinstance(v, str) for v in sig.values()
    ):
        return "bad_signature_file"
    # alg before the signature is decoded: another algorithm's signature has another length.
    if sig["alg"] not in ALGS:
        return "unknown_alg"
    signature = unb64url(sig["signature"], ALGS[sig["alg"]][1])
    if signature is None:
        return "bad_signature_file"
    # The key's own alg, which a signature must share (records.md § Signed bundles). No
    # mutation turns this off: each alg's keys and signatures have their own lengths, so a
    # signature of one alg never verifies with a key of another, and no vector could tell.
    if case["alg"] != sig["alg"]:
        return "bad_signature"
    public = unb64url(case["public_key"], ALGS[case["alg"]][0])
    text = case["message_b64"]
    message = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    if public is None or not verifies(sig["alg"], public, signature, case["context"], message):
        return "bad_signature"
    return "valid"


def check_signatures(path, problems, codes):
    data = json.loads(path.read_text())
    names = set()
    for i, case in enumerate(data["cases"]):
        where = f"{path.name} case {i} ({case.get('name')})"
        name = case.get("name")
        if not name or name in names:
            problems.append(f"{where}: missing or duplicate name")
        names.add(name)
        if case.get("context") not in SIGNATURE_CONTEXTS:
            problems.append(f"{where}: context must be manifest, feed or keys")
            continue
        if not isinstance(case.get("signature_file"), dict) or not all(
            isinstance(case.get(k), str) for k in ("alg", "public_key", "message_b64")
        ) or case["alg"] not in ALGS:
            problems.append(f"{where}: needs alg (a known one), public_key, message_b64 and signature_file")
            continue
        expect = case.get("expect")
        if expect != "valid" and expect not in codes:
            problems.append(f"{where}: unknown expectation {expect!r}")
            continue
        got = verify_signature(case)
        if got != expect:
            problems.append(f"{where}: expected {expect}, the re-check gives {got}")
    return len(data["cases"])


DEFAULT_NOW = "2026-12-01T00:00:00Z"  # the reader's clock when a case gives no "now"
SKEW = timedelta(hours=24)  # a timestamp further ahead of the clock than this is refused
RFC3339 = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})[Tt](\d{2}):(\d{2}):(\d{2})(\.\d+)?([Zz]|([+-])(\d{2}):(\d{2}))$")


def instant(text):
    """An RFC 3339 date-time as a point in time, so +01:00 and Z compare as instants.

    Strict: the full date, a time with seconds, and an offset are required, and every
    field must be in range. Raises ValueError for anything else.
    """
    match = RFC3339.match(text) if isinstance(text, str) else None
    if not match:
        raise ValueError(f"not an RFC 3339 date-time: {text!r}")
    year, month, day, hour, minute, second = (int(g) for g in match.groups()[:6])
    fraction = match.group(7)
    if match.group(8) in ("Z", "z"):
        offset = timedelta(0)
    else:
        hours, minutes = int(match.group(10)), int(match.group(11))
        if hours > 23 or minutes > 59:
            raise ValueError(f"offset out of range: {text!r}")
        offset = timedelta(hours=hours, minutes=minutes) * (1 if match.group(9) == "+" else -1)
    # RFC 3339 allows a leap second; it is the same instant as the end of that minute.
    leap = second == 60
    value = datetime(year, month, day, hour, minute, 59 if leap else second,
                     int((fraction[1:] + "000000")[:6]) if fraction else 0, tzinfo=timezone(offset))
    return value + timedelta(seconds=1) if leap else value


def too_far_ahead(text, now):
    """True when the timestamp is more than SKEW after the reader's clock `now`."""
    return "future-skew" not in MUTATIONS and instant(text) - now > SKEW


def key_bytes(text, alg=None):
    """A public key's bytes, from canonical base64url, or None: of `alg`'s length when it is
    a known alg, of any length otherwise."""
    return unb64url(text, ALGS[alg][0] if alg in ALGS else None)


def parse_signature_file(data):
    """A signature file's members, or None unless it is a JSON object with exactly the
    four string members. Doesn't look at alg or decode the signature."""
    try:
        sig = json.loads(data)
    except (ValueError, TypeError):
        return None
    if not isinstance(sig, dict) or set(sig) != {"alg", "publisher", "key", "signature"}:
        return None
    if not all(isinstance(v, str) for v in sig.values()):
        return None
    return sig


def verifies(alg, public, signature, context, message):
    """records.md § Algorithms: ML-DSA-65 with an empty FIPS 204 context, or Ed25519, over
    Legible Records' context string and the message."""
    data = SIGNATURE_CONTEXTS[context] + message
    try:
        if alg == "ml-dsa-65":
            MLDSA65PublicKey.from_public_bytes(public).verify(signature, data)
        elif alg == "ed25519":
            Ed25519PublicKey.from_public_bytes(public).verify(signature, data)
        else:
            return False
    except (InvalidSignature, TypeError, ValueError):
        return False
    return True


class Trust:
    """The keys a reader trusts, as feeds.md § Trust defines them.

    `anchors` are pinned and approved keys ({publisher, id, alg, public_key}); `held` maps a
    publisher to the key set the reader holds for it (one accepted on this poll included);
    `revoking` are served sets that passed key-set step 1 but aren't held (waiting for
    approval, bad_endorsement, key_set_rollback): their revocations refuse signatures on this
    poll, and clear nothing.
    """

    def __init__(self, anchors, held, revoking=()):
        self.anchors = list(anchors)
        self.held = dict(held)
        self.revoking = list(revoking)

    def trusts_publisher(self, publisher):
        return publisher in self.held or any(a["publisher"] == publisher for a in self.anchors)

    def sources(self, publisher, key_id):
        """Every (alg, public key bytes) the reader's sources give for this key id."""
        found = [(a["alg"], key_bytes(a["public_key"])) for a in self.anchors
                 if a["publisher"] == publisher and a["id"] == key_id]
        entry = self.held_entry(publisher, key_id)
        if entry is not None:
            found.append((entry["alg"], key_bytes(entry["public_key"])))
        return found

    def held_entry(self, publisher, key_id):
        held = self.held.get(publisher)
        return next((k for k in held["keys"] if k["id"] == key_id), None) if held else None

    def revoked(self, publisher, key_id, public, held_only=False):
        """True when a held set, or unless `held_only` a revoking one, revokes this id, or this
        public key under any id."""
        sets = [self.held.get(publisher)]
        if not held_only:
            sets += [s for s in self.revoking if s["publisher"] == publisher]
        return any(k.get("revoked_at") and (k["id"] == key_id or key_bytes(k["public_key"]) == public)
                   for s in sets if s for k in s["keys"])

    def alias(self, publisher, key_id, public):
        """True when `key_id` is pinned or approved and the held set, or a served set that
        passed step 1 (held or revoking), lists these public key bytes under another id."""
        if not any(a["publisher"] == publisher and a["id"] == key_id for a in self.anchors):
            return False
        sets = [self.held.get(publisher)] + [s for s in self.revoking if s["publisher"] == publisher]
        return any(k["id"] != key_id and key_bytes(k["public_key"]) == public
                   for s in sets if s for k in s["keys"])

    def lookup(self, publisher, key_id):
        """The key's public bytes, or {"error": code}: records.md § Reading a signed bundle, step 1.5."""
        found = set(self.sources(publisher, key_id))
        if not found:
            return {"error": "unknown_key"}
        if len(found) > 1:
            # The sources disagree about this id: none of them is trusted.
            return {"error": "unknown_key"}
        alg, public = found.pop()
        if self.revoked(publisher, key_id, public):
            return {"error": "revoked_key"}
        if self.alias(publisher, key_id, public) and "pin-alias" not in MUTATIONS:
            # A pinned or approved key whose bytes a key set lists under another id: one key,
            # one name, so the pin doesn't count.
            return {"error": "unknown_key"}
        if alg not in ALGS:
            return {"error": "unknown_alg"}
        return alg, public

    def signer_revoked(self, signer):
        """For a signer the reader recorded: has the held set revoked its key since? Only a held
        revocation clears state (feeds.md § Trust)."""
        held_only = "forget-unaccepted" not in MUTATIONS
        found = self.sources(signer["publisher"], signer["key"]) or [(None, None)]
        return any(self.revoked(signer["publisher"], signer["key"], public, held_only) for _, public in found)


def signature_outcome(sig_bytes, context, message, trust, expected_publisher, trusted):
    """What a reader makes of a signature file over `message`, in the order of records.md
    § Reading a signed bundle: {"status": "verified", "publisher", "key"}, {"status":
    "unverified"} when there is none, or {"error": code}.

    `trusted` says whether the reader trusts the expected publisher (feeds.md § Trust),
    which makes an unsigned file an error.
    """
    if sig_bytes is None:
        return {"error": "unsigned_from_pinned_publisher"} if trusted else {"status": "unverified"}
    sig = parse_signature_file(sig_bytes)  # 1. the signature file
    if sig is None:
        return {"error": "bad_signature_file"}
    if sig["alg"] not in ALGS:  # 2. alg, before the signature is decoded
        return {"error": "unknown_alg"}
    signature = unb64url(sig["signature"], ALGS[sig["alg"]][1])  # 3. canonical, of alg's length
    if signature is None:
        return {"error": "bad_signature_file"}
    if expected_publisher is not None and sig["publisher"] != expected_publisher:  # 4.
        return {"error": "publisher_mismatch"}
    found = trust.lookup(sig["publisher"], sig["key"])  # 5. the key
    if isinstance(found, dict):
        return found
    alg, public = found
    # 6. the signature, with a key of its own alg (see verify_signature on why no mutation)
    if alg != sig["alg"]:
        return {"error": "bad_signature"}
    skip = f"{context}-sig-verify" in MUTATIONS
    if not skip and not verifies(alg, public, signature, context, message):
        return {"error": "bad_signature"}
    return {"status": "verified", "publisher": sig["publisher"], "key": sig["key"]}


def key_set_problem(data, validator, now, fetched_from):
    """Why a key set as served is bad_key_set (records.md § Key sets, step 1), or None."""
    try:
        new = json.loads(data)
    except (ValueError, TypeError):
        return "not JSON"
    if any(True for _ in validator.iter_errors(new)):
        return "not a valid org.legiblerecords.keys"
    ids = [k["id"] for k in new["keys"]]
    if len(set(ids)) != len(ids):
        return "a key id twice"
    raw = [key_bytes(k["public_key"], k["alg"]) for k in new["keys"]]
    if any(r is None for r in raw):
        return "a public_key that isn't canonical base64url, of its alg's length for a known alg"
    if len(set(raw)) != len(raw):
        return "one public key under two ids"
    try:
        for k in new["keys"]:
            for field in ("created_at", "retired_at", "revoked_at"):
                if field in k:
                    instant(k[field])
        if too_far_ahead(new["updated_at"], now):
            return "updated_at too far ahead"
    except ValueError:
        return "a timestamp that isn't RFC 3339"
    if fetched_from is not None and new["publisher"] != fetched_from:
        return "publisher isn't the domain it was fetched from"
    recipients = new.get("recipients", [])
    rids = [r["id"] for r in recipients]
    if len(set(rids)) != len(rids):
        return "a recipient id twice"
    values = [r["recipient"] for r in recipients]
    if len(set(values)) != len(values):
        return "one recipient under two ids"
    if any(r["type"] == "age-pq" and not re.fullmatch(r"age1pq1[a-z0-9]+", r["recipient"]) for r in recipients):
        return "an age-pq recipient that isn't age1pq1 and lowercase letters and digits"
    try:
        for r in recipients:
            for field in ("created_at", "retired_at", "revoked_at"):
                if field in r:
                    instant(r[field])
    except ValueError:
        return "a timestamp that isn't RFC 3339"
    return None


def recipient_rollback(new, previous):
    """Whether a new key set rolls back the held set's recipients (records.md § Key sets,
    step 2): drops one, clears its end dates, or lists a revoked one under another id."""
    if "recipient-rollback" in MUTATIONS:
        return False
    new_by_id = {r["id"]: r for r in new.get("recipients", [])}
    for old in previous.get("recipients", []):
        now_ = new_by_id.get(old["id"])
        if now_ is None or any(old.get(end) and not now_.get(end) for end in ("retired_at", "revoked_at")):
            return True
    revoked = {r["recipient"]: r["id"] for r in previous.get("recipients", []) if r.get("revoked_at")}
    return any(revoked.get(r["recipient"], r["id"]) != r["id"] for r in new.get("recipients", []))


def new_recipients(new, previous):
    """The new set's recipients that the held set doesn't list with the same id, type and
    recipient (all of them, with no held set)."""
    if "recipients-not-new" in MUTATIONS:
        return []
    held = {(r["id"], r["type"], r["recipient"]) for r in (previous or {}).get("recipients", [])}
    return [r for r in new.get("recipients", []) if (r["id"], r["type"], r["recipient"]) not in held]


def decide_key_set(keys_bytes, sig_bytes, previous, anchors, now, validator, fetched_from=None,
                   after_rollback=None):
    """What a reader decides about a served key set (records.md § Key sets): (outcome, set),
    the set being the parsed key set when it is valid, else None.

    `previous` is the set the reader holds, or None; `anchors` its pinned and approved keys.
    `after_rollback(new, anchors)`, when given, runs after step 2 and returns (an outcome that
    stops here, or None; the anchors to go on with): the DNS record's check.
    """
    if key_set_problem(keys_bytes, validator, now, fetched_from) is not None:  # 1. Parse
        return "bad_key_set", None
    new = json.loads(keys_bytes)
    publisher = new["publisher"]
    new_by_id = {k["id"]: k for k in new["keys"]}
    if previous is not None:  # 2. Rollback
        if previous["publisher"] != publisher:
            return "bad_endorsement", new
        if instant(new["updated_at"]) < instant(previous["updated_at"]):
            return "key_set_rollback", new
        for old in previous["keys"]:
            now_ = new_by_id.get(old["id"])
            if now_ is None or any(old.get(end) and not now_.get(end) for end in ("retired_at", "revoked_at")):
                return "key_set_rollback", new
        revoked_bytes = {key_bytes(k["public_key"]): k["id"] for k in previous["keys"] if k.get("revoked_at")}
        if any(revoked_bytes.get(key_bytes(k["public_key"]), k["id"]) != k["id"] for k in new["keys"]):
            return "key_set_rollback", new
        if recipient_rollback(new, previous):
            return "key_set_rollback", new
    if after_rollback is not None:  # records.md § Key sets in DNS, between steps 2 and 3
        stop, anchors = after_rollback(new, anchors)
        if stop is not None:
            return stop, new
    trust = Trust([a for a in anchors if a["publisher"] == publisher],
                  {publisher: previous} if previous is not None else {})
    added = [k for k in new["keys"]
             if (k["alg"], key_bytes(k["public_key"])) not in set(trust.sources(publisher, k["id"]))]
    added += new_recipients(new, previous)
    endorsed = False
    if sig_bytes is not None:  # 3. Endorsement: every failure is bad_endorsement
        sig = parse_signature_file(sig_bytes)
        if sig is None or sig["alg"] not in ALGS or unb64url(sig["signature"], ALGS[sig["alg"]][1]) is None:
            return "bad_endorsement", new
        if sig["publisher"] != publisher:
            return "bad_endorsement", new
        found = set(trust.sources(publisher, sig["key"]))
        if len(found) == 1 and (next(iter(found))[0] != "ed25519" or "ed25519-endorses" in MUTATIONS):
            # Otherwise no anchor, anchors that disagree, or an ed25519 anchor (records.md
            # § Algorithms): no endorsement.
            alg, public = found.pop()
            held = trust.held_entry(publisher, sig["key"])
            if held is not None and (held.get("retired_at") or held.get("revoked_at")):
                return "bad_endorsement", new
            if trust.revoked(publisher, sig["key"], public):
                return "bad_endorsement", new
            if new_by_id.get(sig["key"], {}).get("revoked_at") or any(
                    k.get("revoked_at") and key_bytes(k["public_key"]) == public for k in new["keys"]):
                return "bad_endorsement", new
            if Trust(trust.anchors, trust.held, [new]).alias(publisher, sig["key"], public) \
                    and "pin-alias" not in MUTATIONS:
                # An anchor the held set or this new set lists under another id: no endorsement.
                return ("needs_approval" if added else "accepted"), new
            if alg not in ALGS or (alg != sig["alg"]):
                return "bad_endorsement", new
            if not verifies(alg, public, unb64url(sig["signature"], ALGS[sig["alg"]][1]), "keys", keys_bytes):
                return "bad_endorsement", new
            endorsed = True
    if endorsed:  # 4.
        return "accepted", new
    return ("needs_approval" if added else "accepted"), new  # 5.


def keys_validator():
    return Draft202012Validator(
        json.loads((ROOT / "schemas" / "org.legiblerecords.keys" / "v1.json").read_text()),
        registry=load_registry(), format_checker=FormatChecker())


def check_key_sets(directory, problems, codes):
    if not directory.is_dir():
        problems.append(f"{directory.name}: missing")
        return 0
    validator = keys_validator()
    cases = sorted(p for p in directory.iterdir() if p.is_dir())
    names = set()
    for case_dir in cases:
        where = f"key-sets/{case_dir.name}"
        try:
            case = json.loads((case_dir / "case.json").read_text())
            keys_bytes = (case_dir / "keys.json").read_bytes()
        except (OSError, ValueError) as err:
            problems.append(f"{where}: needs a case.json that parses, and keys.json: {err}")
            continue
        if case.get("name") != case_dir.name or case["name"] in names:
            problems.append(f"{where}: name must be the directory's and unique")
        names.add(case.get("name"))
        if not {"name", "previous", "pins", "expect"} <= set(case) <= {"name", "previous", "pins", "expect", "now"}:
            problems.append(f"{where}: case.json holds name, previous, pins, expect and optionally now")
            continue
        if case["previous"] is not None and any(True for _ in validator.iter_errors(case["previous"])):
            problems.append(f"{where}: previous isn't a valid org.legiblerecords.keys")
            continue
        if any(set(p) != {"publisher", "id", "alg", "public_key"} for p in case["pins"]):
            problems.append(f"{where}: every pin has publisher, id, alg and public_key")
            continue
        if case["expect"] != "accepted" and case["expect"] not in codes:
            problems.append(f"{where}: unknown expectation {case['expect']!r}")
            continue
        sig_path = case_dir / "keys.sig"
        sig_bytes = sig_path.read_bytes() if sig_path.exists() else None
        try:
            now = instant(case.get("now", DEFAULT_NOW))
        except ValueError as err:
            problems.append(f"{where}: {err}")
            continue
        got, _ = decide_key_set(keys_bytes, sig_bytes, case["previous"], case["pins"], now, validator)
        if got != case["expect"]:
            problems.append(f"{where}: expected {case['expect']}, the re-check gives {got}")
    return len(cases)


def parse_dns_record(txt):
    """A publisher's _legible-records record from its TXT records, each a list of strings
    (records.md § Key sets in DNS): ("none", None), ("bad_dns_record", None) or
    ("found", {"fp": [...], "keys": url or None})."""
    joiner = " " if "dns-strings-spaced" in MUTATIONS else ""
    found = []
    for strings in txt:
        pairs = [p.strip() for p in joiner.join(strings).split(";")]
        if pairs and pairs[-1] == "":
            pairs = pairs[:-1]
        if pairs and re.sub(r"\s*=\s*", "=", pairs[0]) == "v=lr1":
            found.append(pairs[1:])
    if not found:
        return "none", None
    if len(found) > 1:
        return "bad_dns_record", None
    fps, keys = [], []
    for pair in found[0]:
        if "=" not in pair:
            return "bad_dns_record", None
        name, value = (part.strip() for part in pair.split("=", 1))
        if name == "fp":
            if not re.fullmatch(r"sha256:[A-Za-z0-9_-]{43}", value) or unb64url(value[7:], 32) is None:
                return "bad_dns_record", None
            fps.append(value)
        elif name == "keys":
            keys.append(value)
    if not fps or len(keys) > 1:
        return "bad_dns_record", None
    if keys:
        url = keys[0]
        authority = url[len("https://"):].split("/", 1)[0] if url.startswith("https://") else ""
        if not url.startswith("https://") or "@" in authority or not url.split("?")[0].endswith("/keys.json"):
            return "bad_dns_record", None
    return "found", {"fp": fps, "keys": keys[0] if keys else None}


def dns_fingerprint(public):
    return "sha256:" + base64.urlsafe_b64encode(hashlib.sha256(public).digest()).rstrip(b"=").decode()


def dns_check(record, sig_bytes, keys_bytes, previous):
    """The DNS record's check, between steps 2 and 3 of § Key sets: a function for
    decide_key_set's after_rollback."""
    def check(new, anchors):
        if "dns-no-check" not in MUTATIONS:
            sig = parse_signature_file(sig_bytes) if sig_bytes is not None else None
            entry = next((k for k in new["keys"] if sig and k["id"] == sig["key"]), None)
            if (sig is None or entry is None or sig["publisher"] != new["publisher"]
                    or entry["alg"] != "ml-dsa-65" or sig["alg"] != "ml-dsa-65"
                    or entry.get("revoked_at")
                    or dns_fingerprint(key_bytes(entry["public_key"])) not in record["fp"]):
                return "dns_mismatch", anchors
            signature = unb64url(sig["signature"], ALGS["ml-dsa-65"][1])
            if signature is None or not verifies("ml-dsa-65", key_bytes(entry["public_key"]), signature,
                                                 "keys", keys_bytes):
                return "dns_mismatch", anchors
        first_contact = previous is None and not any(a["publisher"] == new["publisher"] for a in anchors)
        if first_contact or "dns-anchor-always" in MUTATIONS:
            anchors = list(anchors) + [
                {"publisher": new["publisher"], "id": k["id"], "alg": k["alg"], "public_key": k["public_key"]}
                for k in new["keys"]
                if k["alg"] == "ml-dsa-65" and dns_fingerprint(key_bytes(k["public_key"])) in record["fp"]]
        return None, anchors
    return check


def check_dns(directory, problems, codes):
    if not directory.is_dir():
        problems.append(f"{directory.name}: missing")
        return 0
    validator = keys_validator()
    cases = sorted(p for p in directory.iterdir() if p.is_dir())
    for case_dir in cases:
        where = f"dns/{case_dir.name}"
        try:
            case = json.loads((case_dir / "case.json").read_text())
            keys_bytes = (case_dir / "keys.json").read_bytes()
        except (OSError, ValueError) as err:
            problems.append(f"{where}: needs a case.json that parses, and keys.json: {err}")
            continue
        if case.get("name") != case_dir.name:
            problems.append(f"{where}: name must be the directory's")
        expect = case["expect"]
        if expect["record"] not in ("none", "found") and expect["record"] not in codes:
            problems.append(f"{where}: unknown expectation {expect['record']!r}")
            continue
        if expect.get("key_set", "accepted") != "accepted" and expect["key_set"] not in codes:
            problems.append(f"{where}: unknown expectation {expect['key_set']!r}")
            continue
        sig_path = case_dir / "keys.sig"
        sig_bytes = sig_path.read_bytes() if sig_path.exists() else None
        kind, record = parse_dns_record(case["txt"])
        got = {"record": kind}
        if kind != "bad_dns_record":
            got["location"] = (record and record["keys"]) or \
                f"https://{case['domain']}/.well-known/legible-records/keys.json"
            after = dns_check(record, sig_bytes, keys_bytes, case["previous"]) if record else None
            got["key_set"], _ = decide_key_set(keys_bytes, sig_bytes, case["previous"], case["pins"],
                                               instant(case.get("now", DEFAULT_NOW)), validator,
                                               fetched_from=case["domain"], after_rollback=after)
        if got != expect:
            problems.append(f"{where}: expected {expect}, the re-check gives {got}")
    return len(cases)


BAD_NAMES = "bad zip entry names"


def read_zip(data):
    """A bundle zip's entries as {path: bytes}; BAD_NAMES when two entries share a name or a
    name is absolute, has a backslash, or has a . or .. segment (records.md § Bundles); None
    if it isn't a readable zip."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            infos = z.infolist()
            names = [i.filename for i in infos]
            if "zip-names" not in MUTATIONS and (len(set(names)) != len(names) or any(
                    n.startswith("/") or "\\" in n or any(seg in (".", "..") for seg in n.split("/"))
                    for n in names)):
                return BAD_NAMES
            return {i.filename: z.read(i) for i in infos if not i.is_dir()}
    except (zipfile.BadZipFile, OSError):
        return None


def bundle_outcome(entries, trust, expected_publisher, trusted, now):
    """What a reader returns for an opened bundle: {"status", ...} or {"error": code}.

    The signature is checked first, then the bundle's own checks (records.md § Reading a
    signed bundle).
    """
    status = signature_outcome(entries.get("manifest.sig"), "manifest", entries.get("manifest.json", b""),
                               trust, expected_publisher, trusted)
    if "error" in status:
        return status
    try:
        manifest = json.loads(entries["manifest.json"])
        listed = {f["path"]: f["sha256"] for f in manifest["files"]}
        if "published_at" in manifest and too_far_ahead(manifest["published_at"], now):
            return {"error": "bad_bundle"}
    except (KeyError, ValueError, TypeError):
        return {"error": "bad_bundle"}
    present = {path for path in entries if path not in ("manifest.json", "manifest.sig")}
    if present != set(listed):
        return {"error": "bad_bundle"}
    for path, digest in listed.items():
        if hashlib.sha256(entries[path]).hexdigest() != digest:
            return {"error": "bad_bundle"}
    if record_problem(entries, {f["path"]: f for f in manifest["files"]}):
        return {"error": "bad_bundle"}
    return status


def is_int(value):
    """A JSON integer: Python's bool is an int, and 1.0 == 1, so neither is enough."""
    return type(value) is int


def is_key(text):
    return isinstance(text, str) and text != "" and all(c in "abcdefghijklmnopqrstuvwxyz0123456789-" for c in text)


def es_number(x):
    """ECMAScript Number::toString of a double (RFC 8785 § 3.2.2.3), from its shortest digits."""
    if x == 0:
        return "0"
    d = decimal.Decimal(repr(abs(x))).normalize()
    sign_, digits_t, exponent = d.as_tuple()
    digits = "".join(map(str, digits_t))
    k = len(digits)
    n = exponent + k  # the value is 0.digits * 10^n
    if k <= n <= 21:
        text = digits + "0" * (n - k)
    elif 0 < n <= 21:
        text = digits[:n] + "." + digits[n:]
    elif -6 < n <= 0:
        text = "0." + "0" * (-n) + digits
    else:
        mant = digits[0] + ("." + digits[1:] if k > 1 else "")
        text = f"{mant}e{'+' if n - 1 >= 0 else '-'}{abs(n - 1)}"
    return ("-" if x < 0 else "") + text


def canonical(value):
    r"""records.md § Record sets: compact, keys sorted by UTF-8 bytes, numbers as ECMAScript
    writes them, strings with only the escapes JSON requires (\" \\ \b \f \n \r \t and \u00xx)."""
    if value is None or value is True or value is False:
        return json.dumps(value)
    if type(value) in (int, float):
        x = float(value)
        if x != x or x in (float("inf"), float("-inf")):
            raise ValueError("not a finite number")
        return json.dumps(value) if "number-form" in MUTATIONS else es_number(x)
    if type(value) is str:
        return json.dumps(value, ensure_ascii=False)
    if type(value) is list:
        return "[" + ",".join(canonical(v) for v in value) + "]"
    keys = sorted(value, key=lambda key: key.encode("utf-8"))
    return "{" + ",".join(json.dumps(key, ensure_ascii=False) + ":" + canonical(value[key]) for key in keys) + "}"


def canonical_line(record):
    return canonical(record).encode("utf-8") + b"\n"


def without_provenance(value, top=True):
    """A record without top-level produced_by and source (records.md § Content lines)."""
    if type(value) is dict:
        nested = "content-nested-provenance" in MUTATIONS
        return {k: without_provenance(v, False) for k, v in value.items()
                if not ((top or nested) and k in ("produced_by", "source"))}
    if type(value) is list:
        return [without_provenance(v, False) for v in value]
    return value


def content_refusal(text):
    """Why a record's text has no content line (records.md § Content lines), or None."""
    def no_dupes(pairs):
        keys = [k for k, _ in pairs]
        if len(keys) != len(set(keys)):
            raise ValueError("a key appears twice")
        return dict(pairs)

    def exact_int(token):
        if float(token) != int(token):
            raise ValueError(f"{token} isn't exact as a double")
        return int(token)

    try:
        record = json.loads(text, object_pairs_hook=no_dupes, parse_int=exact_int,
                            parse_constant=refuse_constant)
    except ValueError as e:
        return str(e)
    if type(record) is not dict:
        return "not an object"
    try:
        canonical(record).encode("utf-8")
    except UnicodeEncodeError:
        return "a lone surrogate"
    return None


def check_content_lines(path, problems):
    data = json.loads(path.read_text(encoding="utf-8"))
    hashes = {}
    for i, case in enumerate(data["cases"]):
        where = f"{path.name} case {i} ({case.get('name')})"
        line = canonical(without_provenance(case["record"]))
        if line != case["content_line"]:
            problems.append(f"{where}: content line differs from the re-check")
        digest = hashlib.sha256(line.encode("utf-8")).hexdigest()
        if digest != case["sha256"]:
            problems.append(f"{where}: sha256 differs from the re-check")
        hashes[case["name"]] = digest
    for case in data.get("refused", []):
        if content_refusal(case["record_text"]) is None:
            problems.append(f"{path.name} refused {case['name']}: the re-check accepts it")
    if len(data.get("refused", [])) < 5:
        problems.append(f"{path.name}: expected five refused cases")
    # The cases that must agree, and the one that must not.
    if hashes.get("plain") != hashes.get("provenance-removed"):
        problems.append(f"{path.name}: plain and provenance-removed must hash alike")
    if hashes.get("plain") == hashes.get("changed-field"):
        problems.append(f"{path.name}: changed-field must hash differently from plain")
    return len(data["cases"])


def refuse_constant(name):
    raise ValueError(f"{name} isn't JSON")


def record_set_problem(data, entry):
    """What's wrong with a record set, or None (records.md § Record sets). Its ids when sound."""
    if not is_int(entry.get("count")):
        return "no count", None
    if type(entry.get("record_type")) is not str or not is_int(entry.get("record_version")):
        return "its entry needs a string record_type and an integer record_version", None
    if not data.endswith(b"\n"):
        return "no final newline", None
    ids = []
    for n, line in enumerate(data[:-1].split(b"\n"), 1):
        try:
            record = json.loads(line.decode("utf-8"), parse_constant=refuse_constant)
        except (UnicodeDecodeError, ValueError):
            return f"line {n} doesn't parse", None
        try:
            canonical_form = canonical_line(record) if isinstance(record, dict) else None
        except (ValueError, UnicodeEncodeError):
            canonical_form = None
        if canonical_form != line + b"\n":
            return f"line {n} isn't canonical", None
        if record.get("$type") != entry["record_type"] or not is_int(record.get("version")) \
                or record["version"] != entry["record_version"]:
            return f"line {n} isn't a {entry.get('record_type')} v{entry.get('record_version')}", None
        if not is_key(record.get("id")):
            return f"line {n} has no id that is a key", None
        if ids and record["id"].encode() <= ids[-1].encode():
            if record["id"] == ids[-1]:
                return f"line {n} repeats an id", None
            if "record-set-order" not in MUTATIONS:
                return f"line {n} is out of order", None
        ids.append(record["id"])
    if len(ids) != entry["count"]:
        return "count doesn't match", None
    return None, ids


def record_problem(entries, listed):
    """The bundle-wide record rules: record sets, count only on them, and each kind:key once."""
    seen = set()
    for path, data in entries.items():
        if not path.startswith("records/"):
            continue
        entry = listed.get(path, {})
        parts = path.split("/")
        if path.endswith(".ndjson"):
            # The vectors carry no schemas, so, as for a per-record folder, any kind that is a
            # key is taken as the set's kind.
            kind = parts[1][:-len(".ndjson")] if len(parts) == 2 else None
            if kind is None or not is_key(kind):
                return f"{path}: a record set is records/<kind>.ndjson"
            problem, keys = record_set_problem(data, entry)
            if problem:
                return f"{path}: {problem}"
        else:
            if "count" in entry:
                return f"{path}: count is only for a record set"
            if len(parts) != 3 or not path.endswith(".json"):
                return f"{path}: a record belongs at records/<kind>/<key>.json"
            kind = parts[1]
            try:
                record = json.loads(data)
            except ValueError:
                return f"{path}: doesn't parse"
            if type(record) is not dict or record.get("$type") != entry.get("record_type") \
                    or not is_int(record.get("version")) or record["version"] != entry.get("record_version"):
                return f"{path}: isn't a record of the type and version its entry gives"
            stem = parts[2][:-len(".json")]
            if "id" in record and record["id"] != stem:
                return f"{path}: its id isn't its file name"
            keys = [stem]
        for key in keys:
            if (kind, key) in seen:
                return f"{kind}:{key} appears twice"
            seen.add((kind, key))
    return None


def open_bundle(data):
    """A bundle's entries, or {"error": "bad_bundle"} when its zip can't be read as one."""
    entries = read_zip(data)
    if entries is None or entries == BAD_NAMES or "manifest.json" not in entries:
        return {"error": "bad_bundle"}
    return entries


def check_bundles(directory, problems, codes):
    if not directory.is_dir():
        problems.append(f"{directory.name}: missing")
        return 0
    cases = sorted(p for p in directory.iterdir() if p.is_dir())
    for case_dir in cases:
        where = f"bundles/{case_dir.name}"
        try:
            case = json.loads((case_dir / "case.json").read_text())
            data = (case_dir / "bundle.zip").read_bytes()
        except (OSError, ValueError) as err:
            problems.append(f"{where}: needs case.json that parses and bundle.zip: {err}")
            continue
        if read_zip(data) is None:
            problems.append(f"{where}: bundle.zip isn't a zip")
            continue
        keys = {"name", "trust", "expected_publisher", "expect"}
        if not keys <= set(case) <= keys | {"now"} or set(case["trust"]) != {"pins", "key_sets"}:
            problems.append(f"{where}: case.json holds name, trust (pins, key_sets), expected_publisher, "
                            "expect and optionally now")
            continue
        if case["name"] != case_dir.name:
            problems.append(f"{where}: name must be the directory's")
        expect = case["expect"]
        if set(expect) == {"error"}:
            if expect["error"] not in codes:
                problems.append(f"{where}: {expect['error']} isn't in spec/feeds.md § Outcomes")
        elif expect.get("status") not in ("verified", "unverified"):
            problems.append(f"{where}: expects status verified or unverified, or an error")
            continue
        trust = Trust(case["trust"]["pins"], {ks["publisher"]: ks for ks in case["trust"]["key_sets"]})
        entries = open_bundle(data)
        if "error" in entries:
            got = entries
        else:
            got = bundle_outcome(entries, trust, case["expected_publisher"],
                                 trust.trusts_publisher(case["expected_publisher"]),
                                 instant(case.get("now", DEFAULT_NOW)))
        if got != expect:
            problems.append(f"{where}: expected {expect}, the re-check gives {got}")
    return len(cases)


class VectorProblem(Exception):
    """The vector itself is broken, as opposed to a feed a reader refuses."""


def feed_index_problem(index_bytes, validator, now):
    """True when a plain feed index is bad_feed (feeds.md § Reading a feed, step 5): not JSON,
    not a valid feed, a repeated stream id, a bundle path that isn't bundles/<its
    sha256>.zip, or an updated_at too far ahead of the reader's clock."""
    try:
        feed = json.loads(index_bytes)
    except ValueError:
        return True
    if any(True for _ in validator.iter_errors(feed)):
        return True
    ids = [s["id"] for s in feed["streams"]]
    if len(set(ids)) != len(ids):
        return True
    if any(s["bundle"] != f"bundles/{s['sha256']}.zip" for s in feed["streams"]):
        return True
    try:
        for s in feed["streams"]:
            instant(s["published_at"])
        return too_far_ahead(feed["updated_at"], now)
    except ValueError:
        return True


def feed_outcome(case, files, served, validators):
    """What a reader returns for this feed: ({"index": "ok" or a code, "streams": {id: outcome}},
    and "key_set" when the publisher serves one; the reader state after the poll, or None).

    `files` are the feed's files by path, `served` the key-set/ files. The steps are
    numbered as in spec/feeds.md § Reading a feed.
    """
    connection = case["connection"]
    state = copy.deepcopy(case["state"])
    now = instant(case.get("now", DEFAULT_NOW))
    publisher = connection["feed"].split("/", 1)[0]
    anchors = list(connection.get("keys", [])) + (list(state["approved"]) if state else [])
    held = dict(state["key_sets"]) if state else {}
    result = {"index": None, "streams": {}}

    # 1. The publisher's key set, decided with the held set and the anchors.
    revoking, served_valid = [], False
    if "keys.json" in served:
        outcome, new = decide_key_set(served["keys.json"], served.get("keys.sig"), held.get(publisher),
                                      anchors, now, validators["keys"], fetched_from=publisher)
        result["key_set"] = outcome
        try:
            served_valid = not any(True for _ in validators["keys"].iter_errors(json.loads(served["keys.json"])))
        except ValueError:
            served_valid = False
        if "served-key-set" not in MUTATIONS:
            if outcome == "accepted":
                held[publisher] = new
            elif new is not None:
                # Passed step 1 but isn't held: its revocations count on this poll only.
                revoking.append(new)
    trust = Trust(anchors, held, revoking)
    trusted = trust.trusts_publisher(publisher) or served_valid
    if state is not None:
        state["key_sets"] = held

    # 2. Clear what a key revoked by the held set signed: drop the stream's sha256 and signer,
    # keep its published_at as the replay floor; drop the index's signer, keep its updated_at.
    if state is not None and "revocation-clears" not in MUTATIONS:
        drop_floors = "revocation-drops-floors" in MUTATIONS
        for sid, held_stream in list(state["streams"].items()):
            if held_stream["signer"] is not None and trust.signer_revoked(held_stream["signer"]):
                if drop_floors:
                    del state["streams"][sid]
                else:
                    state["streams"][sid] = dict(held_stream, sha256=None, signer=None)
                result["streams"][sid] = "revoked_key"
        if state["feed_signer"] is not None and trust.signer_revoked(state["feed_signer"]):
            state["feed_signer"] = None
            if drop_floors:
                state["feed_updated_at"] = None

    def refused(code):
        result["index"] = code
        return result, state

    # 3. Fetch the index.
    if "feed.json" in files and "feed.json.age" in files:
        return refused("plain_and_encrypted")
    index_bytes = files.get("feed.json", b"")
    # 4. feed.sig.
    got = signature_outcome(files.get("feed.sig"), "feed", index_bytes, trust, publisher, trusted)
    if "error" in got:
        return refused(got["error"])
    # 5. A valid index.
    if feed_index_problem(index_bytes, validators["feed"], now):
        return refused("bad_feed")
    feed = json.loads(index_bytes)
    # 6. The right feed.
    if feed["id"] != connection["feed"] or feed["publisher"] != publisher:
        return refused("wrong_feed")
    # 7. Not stale.
    if state is not None and state["feed_updated_at"] is not None and \
            instant(feed["updated_at"]) < instant(state["feed_updated_at"]):
        return refused("stale_feed")
    result["index"] = "ok"
    if state is not None:
        state["feed_updated_at"] = feed["updated_at"]
        state["feed_signer"] = ({"publisher": got["publisher"], "key": got["key"]}
                                if got["status"] == "verified" else None)

    held_streams = dict(state["streams"]) if state is not None else {}
    listed = {s["id"]: s for s in feed["streams"]}
    for sid in held_streams:  # 9. Withdrawn: in the state, not in the index.
        if sid not in listed and sid not in result["streams"]:
            result["streams"][sid] = "withdrawn"
            del state["streams"][sid]
    for sid, stream in listed.items():
        if sid in result["streams"]:  # revoked_key in step 2: not checked again on this poll
            continue
        outcome, signer = stream_outcome(stream, held_streams.get(sid), files, feed["id"], trust,
                                         publisher, trusted, now)
        result["streams"][sid] = outcome
        if outcome == "accepted" and state is not None:  # 13. Recorded.
            state["streams"][sid] = {"sha256": stream["sha256"], "published_at": stream["published_at"],
                                     "signer": signer}
    return result, state


def stream_outcome(stream, held, files, feed_id, trust, publisher, trusted, now):
    """One stream of a feed, steps 8 and 10 to 13: (accepted, signer), or (unchanged or an
    outcome code, None). A stream a revocation cleared has no sha256, so it is never unchanged."""
    outcome = stream_check(stream, held, files, feed_id, trust, publisher, trusted, now)
    if isinstance(outcome, dict):
        return "accepted", outcome.get("signer")
    return outcome, None


def stream_check(stream, held, files, feed_id, trust, publisher, trusted, now):
    """stream_outcome's checks: {"signer": ...} when accepted, else the outcome."""
    if held is not None and held["sha256"] == stream["sha256"]:  # 8.
        return "unchanged"
    data = files.get(stream["bundle"])  # 10.
    if data is None:
        raise VectorProblem(f"stream {stream['id']}: {stream['bundle']} is missing from the vector")
    if hashlib.sha256(data).hexdigest() != stream["sha256"]:
        return "download_mismatch"
    entries = open_bundle(data)
    if "error" in entries:
        return entries["error"]
    got = bundle_outcome(entries, trust, publisher, trusted, now)
    if "error" in got:
        return got["error"]
    manifest = json.loads(entries["manifest.json"])
    if "published_at" not in manifest:  # 11. Signed or not.
        return "missing_published_at"
    if instant(manifest["published_at"]) != instant(stream["published_at"]):
        return "bad_bundle"
    if got["status"] == "verified":
        place = manifest.get("feed") or {}
        if place.get("id") != feed_id:
            return "wrong_feed"
        if place.get("stream") != stream["id"]:
            return "wrong_stream"
        # 12. Replay, against the floor a revocation keeps too.
        if held is not None and instant(manifest["published_at"]) <= instant(held["published_at"]):
            return "replay"
        return {"signer": {"publisher": got["publisher"], "key": got["key"]}}  # 13.
    return {"signer": None}


def state_problem(state):
    """Why a feed case's reader state isn't in the vectors' format, or None."""
    if state is None:
        return None
    if set(state) != {"feed_updated_at", "feed_signer", "streams", "key_sets", "approved"}:
        return "state holds feed_updated_at, feed_signer, streams, key_sets and approved"
    signers = [state["feed_signer"]] + [s.get("signer", "missing") for s in state["streams"].values()]
    if any(s is not None and (not isinstance(s, dict) or set(s) != {"publisher", "key"}) for s in signers):
        return "feed_signer and every stream's signer are {publisher, key} or null"
    if any(set(s) != {"sha256", "published_at", "signer"} for s in state["streams"].values()):
        return "every stream holds sha256, published_at and signer"
    if any(s["sha256"] is None and s["signer"] is not None for s in state["streams"].values()):
        return "a stream a revocation cleared has sha256 and signer null"
    if any(set(a) != {"publisher", "id", "alg", "public_key"} for a in state["approved"]):
        return "every approved key has publisher, id, alg and public_key"
    return None


def check_feeds(directory, problems, codes):
    if not directory.is_dir():
        problems.append(f"{directory.name}: missing")
        return 0
    registry = load_registry()
    validators = {
        short: Draft202012Validator(
            json.loads((ROOT / "schemas" / name / "v1.json").read_text()),
            registry=registry, format_checker=FormatChecker())
        for short, name in (("feed", "org.legiblerecords.feed"),
                            ("connection", "org.legiblerecords.feed-connection"),
                            ("keys", "org.legiblerecords.keys"))
    }
    cases = sorted(p for p in directory.iterdir() if p.is_dir())
    for case_dir in cases:
        where = f"feeds/{case_dir.name}"
        try:
            case = json.loads((case_dir / "case.json").read_text())
            files = {p.relative_to(case_dir / "feed").as_posix(): p.read_bytes()
                     for p in (case_dir / "feed").rglob("*") if p.is_file()}
            served = {p.name: p.read_bytes() for p in (case_dir / "key-set").glob("*") if p.is_file()}
        except (OSError, ValueError) as err:
            problems.append(f"{where}: needs case.json that parses and a feed/ directory: {err}")
            continue
        keys = {"name", "connection", "state", "expect"}
        if not keys <= set(case) <= keys | {"now"}:
            problems.append(f"{where}: case.json holds name, connection, state, expect and optionally now")
            continue
        expect = case["expect"]
        if set(expect) - {"state"} != {"index", "streams"} | ({"key_set"} if served else set()):
            problems.append(f"{where}: expect holds index and streams, key_set exactly when there is key-set/, "
                            "and optionally state")
            continue
        if "state" in expect and (case["state"] is None or state_problem(expect["state"])):
            problems.append(f"{where}: expect's state is for a case with state, in the state's format")
            continue
        if served and set(served) - {"keys.json", "keys.sig"} or served and "keys.json" not in served:
            problems.append(f"{where}: key-set/ holds keys.json and optionally keys.sig")
            continue
        if case["name"] != case_dir.name:
            problems.append(f"{where}: name must be the directory's")
        problem = state_problem(case["state"])
        if problem:
            problems.append(f"{where}: {problem}")
            continue
        for err in validators["connection"].iter_errors(case["connection"]):
            problems.append(f"{where}: the connection isn't a valid feed-connection: {err.message}")
        outcomes = [expect["index"], expect.get("key_set", "ok")] + list(expect["streams"].values())
        unknown = [o for o in outcomes if o not in codes | {"ok", "accepted", "unchanged", "withdrawn"}]
        if unknown:
            problems.append(f"{where}: {unknown} aren't in spec/feeds.md § Outcomes")
            continue
        try:
            got, after = feed_outcome(case, files, served, validators)
        except VectorProblem as err:
            problems.append(f"{where}: {err}")
            continue
        if "state" in expect:
            got["state"] = after
        if got != expect:
            problems.append(f"{where}: expected {expect}, the re-check gives {got}")
    return len(cases)


def intent_signed_line(intent):
    """spec/intents.md § Signing: the canonical line without sig and without every op's body,
    and without the final newline."""
    keep = {k: v for k, v in intent.items() if k != "sig"}
    if "intent-line-drops-provenance" in MUTATIONS:
        keep = {k: v for k, v in keep.items() if k not in ("produced_by", "source")}
    if "intent-line-keeps-body" not in MUTATIONS:
        keep["ops"] = [{k: v for k, v in op.items() if k != "body"} for op in intent["ops"]]
    return canonical(keep).encode("utf-8")


def intent_hash(intent):
    """An intent's content hash, which log.prev names: records.md § Content lines, taken with body
    removed from every op (intents.md § The log)."""
    bare = dict(intent)
    if isinstance(bare.get("ops"), list):
        bare["ops"] = [{k: v for k, v in op.items() if k != "body"} if isinstance(op, dict) else op
                       for op in bare["ops"]]
    return hashlib.sha256(canonical(without_provenance(bare)).encode("utf-8")).hexdigest()


def body_outcome(op, body):
    """intents.md § Ops: valid when the body is a record whose content hash is the op's."""
    if content_refusal(body.decode("utf-8", "replace")) is not None:
        return "bad_intent_body"
    try:
        record = json.loads(body)
    except ValueError:
        return "bad_intent_body"
    if "intent-body-hash" in MUTATIONS:
        return "valid"
    digest = hashlib.sha256(canonical(without_provenance(record)).encode("utf-8")).hexdigest()
    return "valid" if digest == op["record"].get("sha256") else "bad_intent_body"


def follow_log(held, incoming):
    """intents.md § The log: the outcome for each incoming intent, from a reader holding held."""
    accepted = list(held)
    outcomes = []
    for intent in incoming:
        log = intent["log"]
        if not accepted:
            accepted.append(intent)
            outcomes.append({"outcome": "accepted"})
            continue
        last = accepted[-1]["log"]
        if log.get("generation") != last.get("generation"):
            point = next((i for i, h in enumerate(accepted) if intent_hash(h) == log.get("prev")), None)
            if point is None:
                outcomes.append({"outcome": "log_rewrite"})
                continue
            lost = [h["log"]["seq"] for h in accepted[point + 1:]]
            accepted = accepted[:point + 1] + [intent]
            outcomes.append({"outcome": "accepted", "lost": lost} if lost else {"outcome": "accepted"})
            continue
        if log["seq"] <= last["seq"]:
            outcomes.append({"outcome": "log_rewrite"})
        elif log["seq"] > last["seq"] + 1:
            accepted.append(intent)
            outcomes.append({"outcome": "log_gap", "missing": list(range(last["seq"] + 1, log["seq"]))})
        elif "intent-log-prev" not in MUTATIONS and log.get("prev") != intent_hash(accepted[-1]):
            outcomes.append({"outcome": "log_rewrite"})
        else:
            accepted.append(intent)
            outcomes.append({"outcome": "accepted"})
    return outcomes


def check_intents(path, problems, codes):
    data = json.loads(path.read_text(encoding="utf-8"))
    validator = Draft202012Validator(
        json.loads((ROOT / "schemas" / "org.legiblerecords.intent" / "v1.json").read_text()),
        registry=load_registry(), format_checker=FormatChecker())
    count = 0
    names = set()

    def named(kind, i, case):
        where = f"{path.name} {kind} {i} ({case.get('name')})"
        if not case.get("name") or (kind, case.get("name")) in names:
            problems.append(f"{where}: missing or duplicate name")
        names.add((kind, case.get("name")))
        return where

    def valid_intent(where, intent):
        for error in validator.iter_errors(intent):
            problems.append(f"{where}: the intent doesn't validate: {error.message}")

    for i, case in enumerate(data.get("signatures", [])):
        count += 1
        where = named("signatures", i, case)
        intent = case["intent"]
        valid_intent(where, intent)
        line = intent_signed_line(intent)
        if line.decode("utf-8") != case["signed_line"]:
            problems.append(f"{where}: signed line differs from the re-check")
        expect = case["expect"]
        if expect != "valid" and expect not in codes:
            problems.append(f"{where}: unknown expectation {expect!r}")
        got = verify_signature({"signature_file": intent.get("sig", {}), "alg": case.get("alg"), "public_key": case["public_key"],
                                "context": "intent", "message_b64": base64.urlsafe_b64encode(line).decode()})
        if got != expect:
            problems.append(f"{where}: expected {expect}, the re-check gives {got}")
    for i, case in enumerate(data.get("bodies", [])):
        count += 1
        where = named("bodies", i, case)
        text = case["body_b64"]
        body = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
        expect = case["expect"]
        if expect != "valid" and expect not in codes:
            problems.append(f"{where}: unknown expectation {expect!r}")
        got = body_outcome(case["op"], body)
        if got != expect:
            problems.append(f"{where}: expected {expect}, the re-check gives {got}")
    for i, case in enumerate(data.get("logs", [])):
        count += 1
        where = named("logs", i, case)
        for intent in case["held"] + case["incoming"]:
            valid_intent(where, intent)
        for outcome in case["expect"]:
            if outcome["outcome"] != "accepted" and outcome["outcome"] not in codes:
                problems.append(f"{where}: unknown outcome {outcome['outcome']!r}")
        got = follow_log(case["held"], case["incoming"])
        if got != case["expect"]:
            problems.append(f"{where}: expected {case['expect']}, the re-check gives {got}")
    if count < 20:
        problems.append(f"{path.name}: expected at least 20 cases")
    return count


def record_signed_line(record):
    """records.md § Record signatures: the content line without sig."""
    keep = {k: v for k, v in record.items() if k != "sig"}
    if "record-line-keeps-provenance" not in MUTATIONS:
        keep = without_provenance(keep)
    return canonical(keep).encode("utf-8")


def schema_validators():
    registry = load_registry()
    out = {}
    for d in (ROOT / "schemas").iterdir():
        for v in d.glob("v*.json"):
            out[(d.name, int(v.stem[1:]))] = Draft202012Validator(
                json.loads(v.read_text()), registry=registry, format_checker=FormatChecker())
    return out


def check_record_signatures(path, problems, codes):
    data = json.loads(path.read_text(encoding="utf-8"))
    validators = schema_validators()
    names = set()
    for i, case in enumerate(data["cases"]):
        where = f"{path.name} case {i} ({case.get('name')})"
        if not case.get("name") or case["name"] in names:
            problems.append(f"{where}: missing or duplicate name")
        names.add(case.get("name"))
        record = case["record"]
        validator = validators.get((record.get("$type"), record.get("version")))
        if validator is None:
            problems.append(f"{where}: no schema for the record's $type and version")
        else:
            for error in validator.iter_errors(record):
                problems.append(f"{where}: the record doesn't validate: {error.message}")
        line = record_signed_line(record)
        if line.decode("utf-8") != case["signed_line"]:
            problems.append(f"{where}: signed line differs from the re-check")
        expect = case["expect"]
        if expect != "valid" and expect not in codes:
            problems.append(f"{where}: unknown expectation {expect!r}")
        got = verify_signature({"signature_file": record.get("sig", {}), "alg": case.get("alg"),
                                "public_key": case["public_key"], "context": "record",
                                "message_b64": base64.urlsafe_b64encode(line).decode()})
        if got != expect:
            problems.append(f"{where}: expected {expect}, the re-check gives {got}")
    if len(data["cases"]) < 10:
        problems.append(f"{path.name}: expected at least 10 cases")
    return len(data["cases"])


def message_hash(record):
    """A message's content hash (records.md § Content lines), which covers its sig."""
    bare = record
    if "message-hash-drops-sig" in MUTATIONS:
        bare = {k: v for k, v in record.items() if k != "sig"}
    return hashlib.sha256(canonical(without_provenance(bare)).encode("utf-8")).hexdigest()


def attachment_outcome(attachment, content):
    """messages.md § Attachments: valid, or bad_attachment."""
    if content is None:
        return "valid"
    if hashlib.sha256(content).hexdigest() != attachment["content"]["sha256"]:
        raise VectorProblem("content's bytes don't have content.sha256 (a bundle check, not this one)")
    if "file" in attachment:
        if "attachment-file-hash" in MUTATIONS:
            return "valid"
        return "valid" if attachment["content"]["sha256"] == attachment["file"]["sha256"] else "bad_attachment"
    text = content.decode("utf-8", "replace")
    if text.endswith("\n"):
        text = text[:-1]
    if content_refusal(text) is not None:
        return "bad_attachment"
    if "attachment-record-hash" in MUTATIONS:
        return "valid"
    record = json.loads(text)
    return "valid" if message_hash(record) == attachment["record"]["sha256"] else "bad_attachment"


def assemble_thread(root_hash, messages):
    """messages.md § Reading a thread."""
    held = {}
    for m in messages:
        held.setdefault(message_hash(m), m)
    root = held.get(root_hash)
    if root is None or "thread" in root:
        raise VectorProblem("the thread's first message isn't among the messages")
    members = {h: m for h, m in held.items()
               if h == root_hash or m.get("thread", {}).get("sha256") == root_hash}
    by_id = {}
    for h, m in members.items():
        by_id.setdefault(m["id"], set()).add(h)
    conflicts = [] if "thread-conflicts" in MUTATIONS else sorted(i for i, hs in by_id.items() if len(hs) > 1)
    missing = {}
    for h, m in members.items():
        lost = [p for p in m.get("parents", []) if p not in members]
        if lost:
            missing[h] = lost

    def sort_key(h):
        m = members[h]
        at = m["at"] if "thread-at-as-text" in MUTATIONS else instant(m["at"])
        return (at, m["id"].encode("utf-8"), h)

    order = []
    placed = set()
    if "thread-first-message-first" not in MUTATIONS:
        order.append(root_hash)
        placed.add(root_hash)
    while len(order) < len(members):
        ready = [h for h in members if h not in placed and (
            "thread-parents-first" in MUTATIONS
            or all(p in placed or p not in members for p in members[h].get("parents", [])))]
        nxt = min(ready, key=sort_key)
        order.append(nxt)
        placed.add(nxt)
    subject = None
    parties = []
    sequence = sorted(order, key=sort_key) if "thread-subject-latest-at" in MUTATIONS else order
    for h in sequence:
        if "subject" in members[h]:
            subject = members[h]["subject"]
    for h in order:
        for entry in members[h].get("parties", []):
            index = next((i for i, p in enumerate(parties) if p["domain"] == entry["domain"]), None)
            if entry.get("removed") and "thread-party-removed" not in MUTATIONS:
                if index is not None:
                    parties.pop(index)
                continue
            kept = {k: v for k, v in entry.items() if k != "removed"}
            if index is None:
                parties.append(kept)
            else:
                parties[index] = kept
    return {"order": order, "missing": missing, "conflicts": conflicts, "subject": subject, "parties": parties}


def check_messages(path, problems, codes):
    data = json.loads(path.read_text(encoding="utf-8"))
    validator = schema_validators()[("org.legiblerecords.message", 1)]
    count = 0
    names = set()

    def named(kind, i, case):
        where = f"{path.name} {kind} {i} ({case.get('name')})"
        if not case.get("name") or (kind, case.get("name")) in names:
            problems.append(f"{where}: missing or duplicate name")
        names.add((kind, case.get("name")))
        return where

    for i, case in enumerate(data.get("attachments", [])):
        count += 1
        where = named("attachments", i, case)
        expect = case["expect"]
        if expect != "valid" and expect not in codes:
            problems.append(f"{where}: unknown expectation {expect!r}")
        text = case["content_b64"]
        content = None if text is None else base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
        if (content is None) != ("content" not in case["attachment"]):
            problems.append(f"{where}: content_b64 is null exactly when the attachment has no content")
            continue
        try:
            got = attachment_outcome(case["attachment"], content)
        except VectorProblem as err:
            problems.append(f"{where}: {err}")
            continue
        if got != expect:
            problems.append(f"{where}: expected {expect}, the re-check gives {got}")
    for i, case in enumerate(data.get("threads", [])):
        count += 1
        where = named("threads", i, case)
        for m in case["messages"]:
            for error in validator.iter_errors(m):
                problems.append(f"{where}: a message doesn't validate: {error.message}")
        try:
            got = assemble_thread(case["thread"], case["messages"])
        except VectorProblem as err:
            problems.append(f"{where}: {err}")
            continue
        if got != case["expect"]:
            problems.append(f"{where}: expected {case['expect']}, the re-check gives {got}")
    if count < 20:
        problems.append(f"{path.name}: expected at least 20 cases")
    return count


def main():
    problems = []
    count = 0
    codes = outcome_codes()
    if codes is None:
        problems.append("spec/feeds.md has no table under '## Outcomes'")
        codes = set()
    intent_codes = outcome_codes("intents.md")
    if intent_codes is None:
        problems.append("spec/intents.md has no table under '## Outcomes'")
        intent_codes = set()
    message_codes = outcome_codes("messages.md")
    if message_codes is None:
        problems.append("spec/messages.md has no table under '## Outcomes'")
        message_codes = set()
    for path in sorted(ROOT.glob("vectors/schema-language*.json")):
        count += check_schema_language(path, problems)
    count += check_restricted_yaml(ROOT / "vectors" / "restricted-yaml.json", problems)
    count += check_rules(ROOT / "vectors" / "rules.json", problems)
    count += check_filters(ROOT / "vectors" / "filters.json", problems)
    count += check_selections(ROOT / "vectors" / "selections.json", problems)
    count += check_checks(ROOT / "vectors" / "checks.json", problems)
    count += check_signatures(ROOT / "vectors" / "signatures.json", problems, codes)
    count += check_content_lines(ROOT / "vectors" / "content-lines.json", problems)
    count += check_intents(ROOT / "vectors" / "intents.json", problems, codes | intent_codes)
    count += check_record_signatures(ROOT / "vectors" / "record-signatures.json", problems, codes)
    count += check_messages(ROOT / "vectors" / "messages.json", problems, codes | message_codes)
    count += check_key_sets(ROOT / "vectors" / "key-sets", problems, codes)
    count += check_dns(ROOT / "vectors" / "dns", problems, codes)
    count += check_bundles(ROOT / "vectors" / "bundles", problems, codes)
    count += check_feeds(ROOT / "vectors" / "feeds", problems, codes)
    for p in problems:
        print(f"FAIL {p}")
    print(f"{count} vector cases checked, {len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
