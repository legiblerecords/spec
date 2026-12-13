#!/usr/bin/env python3
"""Check that the vectors catch a checker that skips a rule.

Runs scripts/check_vectors.py once per mutation, with LEGIBLE_VECTORS_MUTATION set so
that the checker skips one check, and fails unless every run then reports problems.
A mutation that nothing catches means a rule has no vector that isolates it.

    python scripts/check_mutations.py

Needs what check_vectors.py needs.
"""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Each turns off one check in check_vectors.py.
MUTATIONS = {
    "feed-sig-verify": "feed.sig is never verified",
    "manifest-sig-verify": "manifest.sig is never verified",
    "zip-names": "zip entry names aren't checked",
    "future-skew": "timestamps far ahead of the clock are allowed",
    "served-key-set": "the key set served on a poll is decided but never used",
    "revocation-clears": "a revocation doesn't clear what the key signed",
    "forget-unaccepted": "forget on unaccepted revocation: a set that isn't held clears state",
    "revocation-drops-floors": "a revocation drops the replay floors instead of keeping them",
    "ed25519-endorses": "an ed25519 key's keys.sig endorses a key set",
    "pin-alias": "pin alias allowed: a pinned key a key set lists under another id is trusted, and endorses",
    "record-set-order": "a record set's lines needn't be sorted by id",
    "content-nested-provenance": "content lines drop produced_by and source at every depth, not just the top",
    "number-form": "numbers in record-set lines are written as Python writes them, not as RFC 8785 does",
    "intent-line-keeps-body": "an intent's signed line keeps its ops' bodies",
    "intent-line-drops-provenance": "an intent's signed line drops produced_by and source, as a content line does",
    "intent-body-hash": "an op's body isn't checked against its content hash",
    "intent-log-prev": "a log's next intent isn't checked against the last one's hash",
    "record-line-keeps-provenance": "a record's signed line keeps produced_by and source",
    "attachment-file-hash": "a file attachment's content isn't checked against file.sha256",
    "attachment-record-hash": "a record attachment's content isn't checked against record.sha256",
    "message-hash-drops-sig": "a message's content hash leaves out its sig",
    "thread-parents-first": "a thread is ordered by at alone, not parents first",
    "thread-at-as-text": "a message's at is compared as text, not as an instant",
    "thread-first-message-first": "a thread's first message is ordered like any other",
    "thread-conflicts": "two messages with one id aren't reported",
    "thread-party-removed": "a party entry with removed true is kept, not removed",
    "thread-subject-latest-at": "the current subject is the one with the latest at, not the last in order",
    "filter-missing-is-out": "a filter's test on a value that isn't given is out, not unknown",
    "filter-first-unknown-wins": "all of a filter's conditions are unknown when an unknown comes before an out",
    "filter-not-unknown": "not turns unknown into in",
    "filter-given-empty-string": "an empty string counts as given",
    "filter-number-bool": "true equals 1 and false equals 0",
    "filter-under-prefix": "under matches any prefix, not just a key and the keys below it",
    "filter-month-days": "a month is 30 days, not a calendar month",
    "filter-moment-day-utc": "a moment becomes a day in UTC, not in the organization's zone",
    "filter-offset-moments": "two datetimes with an offset in days compare as moments, not days",
    "selection-pin-provenance": "a member's pin hashes the record with produced_by and source",
    "selection-condition-normalized": "an unknown record's condition has its spaces collapsed, not kept as written",
    "selection-empty-unknown": "a selection with no unknown records writes unknown as an empty list",
    "selection-verify-condition": "verifying doesn't report an unknown record that is unknown by another condition",
    "selection-new-unknown": "verifying doesn't report a record that wasn't selected and is now unknown",
    "check-expects-first-entry": "an expects filter goes to the first scope entry of its type, not every one",
    "check-unknown-is-out": "a record no entry has in and one has unknown is out, not unknown",
    "check-excepted-not-met": "a record not met counts against the outcome even with excepted_by",
    "check-unknown-counts-met": "counts.met includes the records whose met is unknown",
    "check-scope-bound": "a row's scope past the last entry isn't a problem",
    "check-verify-condition": "verifying doesn't report a result decided by another condition",
    "recipients-not-new": "a key set's added recipients aren't new, so need no endorsement",
    "recipient-rollback": "a key set may drop a held recipient or clear its end dates",
    "dns-strings-spaced": "a TXT record's strings are joined with spaces, not nothing",
    "dns-no-check": "the DNS record's fingerprints aren't checked against the endorsement",
    "dns-anchor-always": "the DNS record's fingerprinted keys are anchors even with a held set or pins",
    "filter-follow-missing-out": "a reference to a record that isn't among the inputs is out, not unknown",
}


def main():
    failures = 0
    for name, what in MUTATIONS.items():
        env = dict(os.environ, LEGIBLE_VECTORS_MUTATION=name)
        run = subprocess.run([sys.executable, str(ROOT / "scripts" / "check_vectors.py")],
                             env=env, capture_output=True, text=True)
        caught = [line for line in run.stdout.splitlines() if line.startswith("FAIL ")]
        if run.returncode == 1 and caught:
            print(f"ok   {name} ({what}): caught by {len(caught)} vector(s)")
            for line in caught:
                print(f"       {line[5:]}")
        else:
            failures += 1
            print(f"FAIL {name} ({what}): check_vectors.py exited {run.returncode} with no problems")
    print(f"{len(MUTATIONS)} mutations checked, {failures} not caught")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
