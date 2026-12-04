# Intents

Status: draft.

An **intent** is one action someone took that changed records: what the action was, who took it, when, and the records it put or removed. It is a record of type [`org.legiblerecords.intent`](../schemas/org.legiblerecords.intent/v1.yaml), so it travels, validates and is signed like any other record.

A publisher whose records are current state (a feed's streams, an app's store) can say what changed and why with intents, as a log beside its current records. A feed still carries current state; intents don't replace it, and a reader of a feed needs none ([feeds.md](feeds.md)). An intent names the records it changed by type, key and content hash; it is not those records, and a reader never resolves it against the records in its bundle.

## An intent

| Field | Meaning |
|---|---|
| `id` | The action's id, unique among its producer's intents, such as a lowercase ULID. Its key in a record set. |
| `name` | What the action is called in its producer's vocabulary, such as `roster.save`. A producer (`produced_by.app`) owns its names; two producers' names mean nothing to each other. |
| `label` | The action's name for people, such as "Roster saved". |
| `actor` | Who took the action: `person` (a [person match](records.md#pointing-at-records-elsewhere)), `agent` (a tool or AI agent that acted, alone or for the person), or both, and the `role` the producer gave them. The producer says who acted; nothing in the action's own data can. |
| `at` | When the action was applied. |
| `ops` | The records it put, removed or redacted, in the order it applied them (§ Ops). |
| `group` | Shared by intents that make up one larger action the producer couldn't apply at once. |
| `log` | Its place in the producer's log, when the producer keeps one (§ The log). |
| `sig` | The producer's signature (§ Signing). |

An action is applied whole or not at all, so one intent's ops all happened. Intents that share a `group` were applied separately, and a reader may hold some without the rest.

### Ops

Each op is `put` (the record was written, creating or replacing it), `remove` (it was deleted) or `redact` (the contents of some of its versions were erased: § Redaction), and names the record with an [external reference](records.md#pointing-at-records-elsewhere): its `type`, its `key`, and on a put, `sha256`, the [content hash](records.md#content-lines) of what was written.

- `previous` is the content hash of the record the op replaced or removed. A put without it created the record. A redact has none.
- `body` is an attachment holding the record as written, when the intent travels with its records' contents (as in an export). The attachment's bytes are the record's canonical line ([records.md § Record sets](records.md#record-sets)) followed by `\n`. Only a put has one.
- A reader that has a body parses it, computes its content hash and compares it with the op's `sha256`. A mismatch is `bad_intent_body`.
- A body can be left out of a copy that keeps the intent, for instance because the record was redacted. The op's hash still says exactly what was written, and the intent's signature and its place in the log still verify, since both leave bodies out (§ Signing, § The log).

### Redaction

A `redact` op says that the contents of some versions of a record were erased, because they should never have been kept: personal data, a secret, a legal order. It names the record, the content hashes of the versions erased (`hashes`, at least one) and a `reason` from an open list (`personal_data`, `secret`, `legal`, `other`). It never holds a body, and nothing in it is the erased content, so the intent that carries it can be kept and passed on.

- A redact says nothing about whether the record still exists. A producer that also deletes it puts a `remove` op in the same intent; one that erases only earlier versions doesn't.
- A reader that holds the bodies of those versions deletes them, from its own copies and from what it passes on, and keeps the hashes: the intents that wrote those versions still verify, since their signatures leave bodies out. It shows each such version as redacted, with the reason, and never fetches its contents again.
- A reader that never held those versions keeps the redact as it keeps any intent, so that it can tell whoever it passes intents to.
- The hashes can be matched by guessing, for a record with few possible contents. A redact keeps them anyway: without them a reader can't tell which of its copies to erase.

## Signing

An intent is signed by its producer, with a key from the producer's key set ([records.md § Key sets](records.md#key-sets)), under the context

```
legible-records/v1 intent\n
```

followed by the **signed line**: the intent's canonical line ([records.md § Record sets](records.md#record-sets)) with `sig` removed, and with `body` removed from every op, without the final `\n`. `sig` has the fields of [`manifest.sig`](records.md#signed-bundles): `alg` (`ml-dsa-65`, or `ed25519` for what was signed before; [records.md § Algorithms](records.md#algorithms)), `publisher`, `key` and `signature`.

- The signed line keeps `produced_by` and `source`: who produced an intent is part of what it claims.
- It leaves out bodies, so that a copy without a body, or with one added, still verifies. A body is checked against its op's `sha256` instead.
- A reader checks a signature as it checks a manifest's, in the order of [records.md § Reading a signed bundle](records.md#reading-a-signed-bundle): the publisher's key set, the key's state (a revoked key verifies nothing, a retired one still verifies what it signed), then the signature over the context and the signed line. The outcomes are those of that section; a signature that doesn't verify is `bad_signature`.
- An intent without `sig` is unsigned, and is shown as unverified, as an unsigned bundle is.

## The log

A producer that keeps a log of its intents numbers them. `log.seq` is the intent's number, one more than the intent before it; `log.prev` is that intent's [content hash](records.md#content-lines) taken with `body` removed from every op, as the signed line is (so it covers its `sig`, and not its `produced_by`, its `source` or any body: an intent's place in the log doesn't change when a copy adds or leaves out bodies); `log.generation` changes when the producer restores its log from a copy.

A reader that follows a log keeps the last intent it accepted, and for the next one:

| It finds | Means | Outcome |
|---|---|---|
| `seq` one more, `prev` the last intent's hash, the same generation | The next intent | accepted |
| `seq` more than one more | Intents it never received | `log_gap`, naming the numbers missing |
| `seq` not more, or `prev` another hash, in the same generation | The log was rewritten | `log_rewrite` |
| A new generation | The producer restored its log; intents after the restore point that the reader holds were lost at the producer | accepted, with the earlier generation's later intents marked lost |

- A reader that holds no intent from the log yet accepts the first it reads, whatever its `seq`: there is nothing to have missed.
- After `log_gap`, the reader accepts the intent and follows the log from it; the missing numbers stay reported.
- After `log_rewrite`, the reader refuses the intent and keeps the last one it accepted.
- In a new generation, the restore point is the held intent whose content hash is the new intent's `prev`; the held intents after it are the lost ones. A new generation whose `prev` matches no held intent is `log_rewrite`.

A reader never fills a gap with guesses. A producer that deletes old intents (a log kept for a time) leaves gaps for readers that come back too late, and those readers say so.

[vectors/intents.json](../vectors/intents.json) gives signed intents and their signed lines, bodies and the outcome of checking each, and logs a reader follows, with the outcome for each intent.

## Intents in a bundle

Intents travel as records: per-record files (`records/intent/<id>.json`) or a record set (`records/intent.ndjson`), sorted by `id`. Their bodies are attachments, `files/<sha256>`, listed in the manifest like any other. The records the intents name are not in the bundle as records: several intents may name versions of one record, and each version is a body, not a `kind:key`.

A bundle of intents may be signed by someone other than the intents' producer, such as an archive exporting what it holds. The bundle's signature says who made the bundle; each intent's `sig` says who produced the intent. A reader checks both.

## Outcomes

| Code | When |
|---|---|
| `bad_intent_body` | A body doesn't parse as a record, or its content hash isn't its op's `sha256`. |
| `log_gap` | A log's next intent skips numbers. |
| `log_rewrite` | A log's next intent repeats or goes back in number, or doesn't follow from the last intent's hash, in the same generation. |

Signature outcomes are those of [records.md § Reading a signed bundle](records.md#reading-a-signed-bundle).
