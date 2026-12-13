# Messages

Status: draft.

A **message** is one contribution to a thread between organizations, such as an auditor and the company it audits, or a company and a vendor it reviews. It is a record of type [`org.legiblerecords.message`](../schemas/org.legiblerecords.message/v1.yaml), signed by the organization that recorded it. A message never changes. It carries text, files and other records. A **thread** is a set of messages, each naming the messages it followed by content hash.

A thread needs no server. It travels as a bundle, signed and optionally encrypted, by email, chat, a shared drive or anything else that carries a file. The recipient checks it, replies, and sends a bundle back. Each party holds its own copy, and two copies merge.

## A message

| Field | Meaning |
|---|---|
| `id` | The message's id, unique among every party's messages in its thread, such as a lowercase ULID. Its key in a record set. |
| `thread` | The thread's first message, by type, key, publisher and content hash. Absent on the first message. |
| `parents` | The content hashes of the messages this one follows. Absent on the first message, at least one on every other (§ Threads). |
| `subject` | On the first message, the thread's subject; on a later one, a new subject. |
| `parties` | On the first message, every party; on a later one, the parties it adds, changes or removes (§ Parties). |
| `text` | The message, in Markdown (§ Text). |
| `attachments` | Files and records the message carries (§ Attachments). |
| `origin` | `recorded` or `imported` (§ Who a message is from). |
| `imported` | For an imported message, what its source said about it (§ Imported messages). |
| `actor`, `at` | Who recorded it and when, [stamped](records.md#stamped-fields) by its publisher. |
| `method` | How the publisher authenticated the actor: `passkey`, `sso`, `email-link`. An open list. |
| `party` | The party the actor speaks for, when it isn't the publisher (§ Who a message is from). |
| `sig` | The publisher's signature ([records.md § Record signatures](records.md#record-signatures)). |

A message has at least one of `text`, `attachments`, `subject` and `parties`. A correction is a new message; erasing what a message carried is § Erasure.

## Who a message is from

A message's signature means: its publisher recorded this message, at `at`, having authenticated `actor` as `method` says. It never means that a person signed it on a device of their own. An organization signs its messages with a key from its [key set](records.md#key-sets), from a service that authenticates its people; no person holds a key.

| `origin` | `actor` and `at` | Who the text is from |
|---|---|---|
| `recorded` | The writer, authenticated by the publisher as they sent it | The writer, on the publisher's word; for the party in `party`, when it has one |
| `imported` | The person who imported it, and when | What the source said, in `imported` (§ Imported messages) |

**A party's people can write on another party's publisher.** A client may invite an auditor to sign in to its own service and write there. The message is the client's record: the client signs it, with the auditor as `actor` and the auditor's firm in `party`. `party` is the publisher's statement, as `actor` is; the firm itself vouches for nothing. A reader shows such a message as the actor's, for the party, recorded by the publisher, such as "Bo Chen, auditor.example, recorded by acme.example". A writer that records a message for another party sends it to that party as well, so that the party holds what was recorded under its name, and its later messages' parents pin it.

A reader shows each message as one of these, and never merges them into one mark:

- **Recorded:** `recorded`, and `sig` verifies with a key the reader trusts for its publisher. With `party`, it says whose service recorded it.
- **Imported, with DKIM:** `imported`, with a `dkim` result of `pass`.
- **Imported:** any other imported message.
- **Unverified:** no `sig`, or one that doesn't verify. A reader shows the code.

A signed message can be passed on, and still verifies wherever it goes. That is what makes it evidence, and a writer can't later deny it.

## Threads

- **The first message** has no `thread` and no `parents`. The thread is named by its content hash ([records.md § Content lines](records.md#content-lines)).
- **Every later message** names the first in `thread`, and lists in `parents` the content hashes of the messages its writer had and is following: normally the latest message of each branch. Two parties who reply at once make two branches; a message that lists both joins them.
- **A parent pins history.** A content hash covers a message's `sig`, so listing a message as a parent says its writer held exactly that message, as signed. Once a party has replied, the messages before its reply can't be changed without its reply no longer matching them.
- **Merging is a union.** Messages are kept by content hash. One received twice is kept once, and two copies of a thread merge by keeping every message of both.

### Reading a thread

A reader assembles a thread from the messages it holds:

1. Each message is identified by its content hash. Messages with the same hash are one message.
2. The thread's members are its first message and every message whose `thread.sha256` is the first message's content hash. `thread`'s `type`, `key` and `publisher` are for people and for finding the first message; the hash decides.
3. Two different messages with the same `id` are `message_conflict`. The reader keeps both, by content hash, and shows the conflict.
4. A parent the reader doesn't hold is `missing_parent`: the message is shown, with the hashes it follows that the reader hasn't received. A reader never guesses what they were.
5. **Order.** The first message comes first. Then, repeatedly, of the messages not yet placed whose held parents have all been placed, the one with the earliest `at` comes next, compared as instants, not as text; then the smaller `id`, compared as bytes; then the smaller content hash. Parents come before what follows them whatever their `at`, since another organization's `at` is its own clock.
6. **The current subject** is the `subject` of the last message in that order that has one.
7. **The current parties** start empty. For each message in order, each entry of its `parties` replaces the party with that `domain`, or adds it; an entry with `removed` true removes it. The result keeps the order in which parties were first added, without `removed`.

Nothing stores the current subject or parties: they are what the messages say, in order. A message whose `thread` names a first message the reader doesn't hold is kept until the first message arrives.

### Parties

A party is an organization, named by a domain it controls: the publisher its own messages are signed by, and the `party` of messages its people write on another party's service. `role` says what it is in the thread (`client`, `auditor`, `consultant`, `vendor`, `reviewer`; an open list). `recipients` are the age recipients deliveries to it are encrypted to (§ Deliveries).

A party's entry may be written by another party, such as the one that invited it. A party's own entry, in a message it signed, is the one a writer uses for its recipients.

## Text

`text` is [CommonMark 0.31.2](https://spec.commonmark.org/0.31.2/). A reader renders these, and nothing else:

- paragraphs, line breaks, emphasis and strong emphasis, code spans;
- bullet and ordered lists, and block quotes;
- links whose destination is an `https:` URL, or `attachment:` and an attachment's position in `attachments`, counted from 1, such as `[the report](attachment:2)`.

Anything else is shown as its source text: headings, code blocks, thematic breaks, raw HTML, images, and links with any other destination. An image would make a reader fetch something; an image is an attachment instead.

- A reader opens an `https:` link in a new context, with no referrer and nothing of the reader's own. It follows an `attachment:` link to that attachment, never to a URL; one that names no attachment is shown as its text.
- A reader builds what it renders from the parsed text, never by inserting HTML made from it.

## Attachments

Each attachment is a file or a record. Neither is ever inlined in the message: the message holds what the attachment is and its hash, and its content, when a copy carries it, is a file of the bundle, `files/<sha256>`, as raw bytes ([records.md § Bundles](records.md#bundles)).

| Field | Meaning |
|---|---|
| `file` | A file: `name`, `media_type`, `size` in bytes, and `sha256` of its bytes. |
| `record` | A record: an [external reference](records.md#pointing-at-records-elsewhere) with `type`, `key`, `sha256`, the record's content hash, and `publisher` and `revision` where they apply. |
| `content` | When this copy carries it, an [attachment reference](records.md#references) to the file, or to the record's canonical line followed by `\n`, as an [intent's body](intents.md#ops) is. |

Each has exactly one of `file` and `record`.

- **A message's signature covers the hash,** so it covers the attachment whether or not a copy carries its content. A copy can leave out content every party already holds, and still verifies.
- **A file's `content`** has the `sha256` of its `file`. One that doesn't is `bad_attachment`.
- **A record's `content`** parses as a record with a canonical form whose content hash is `record.sha256`. One that doesn't is `bad_attachment`. The record's own `produced_by` and `source` may differ from the version the message meant: they aren't in its content hash.
- **A record without `content`** is one the reader may already hold, such as a control the company published: it finds it by type, key and content hash, and shows the reference as unresolved when it doesn't hold it. It is never resolved inside the bundle.
- **Records are attachments, not records of the bundle.** A bundle holds each `kind:key` once, and a thread may carry two versions of one record, or two publishers' records with one key. Carried by content hash, each version is a file of its own.
- A reader shows an attachment whose content this copy doesn't carry as such, and the message it can be found in, when it holds that message with its content.

**Who vouches for a carried record.** A message's signature says that its publisher sent these bytes. It doesn't make the record the publisher's:

- a record with its own [signature](records.md#record-signatures) is its signer's;
- a signed bundle carried as a file is its signer's;
- any other record is shown as carried by the message's publisher, with the publisher the record names, on the message publisher's word.

A bad attachment is shown with its code and never makes a bundle `bad_bundle`; the message's other attachments and its text are shown as usual.

## Imported messages

A message written outside these records, such as an email, a chat message or a comment in another system, is recorded by the party that imports it. Its `origin` is `imported`, and its stamped `actor` and `at` are the importer and the import, which is what the importer knows. `imported` says what the source said:

| Field | Meaning |
|---|---|
| `system` | Where it came from, in lowercase: `email`, `slack`, … |
| `external_id` | Its id there, such as an email's Message-ID. |
| `from` | Who the source said wrote it: a person match, never stamped. |
| `sent_at` | When the source said it was sent. |
| `dkim` | For an email, the DKIM check the importer made when it imported it: `result` (`pass`, `fail`, `none`), the signing `domain` and `selector`, and `checked_at`. |

- An importer keeps the original, such as the email as `message/rfc822`, as a file attachment, and the source's own attachments as file attachments beside it.
- A DKIM signature is the sender's mail domain's own signature, so a passing result says that domain sent the email, when the signature covers its whole body. It names a domain, not a person. A domain's DKIM keys aren't kept once rotated, so the check is the importer's, made at import, and can't be repeated later.
- An importer converts an email's HTML to the Markdown of § Text.

## Deliveries

A delivery is a [bundle](records.md#bundles):

```
manifest.json
manifest.sig                 the sender's signature
records/message/<id>.json    the messages this copy carries, or records/message.ndjson
files/<sha256>               attachments' content
```

- **The sender signs the bundle.** The bundle's signature says who sent this copy; each message's `sig` says who recorded that message. A reader checks both.
- **A delivery carries the whole thread** unless its sender leaves messages out, so that a party that missed one catches up from the next. It may leave out content that every party holds.
- **`message` is never listed in `complete`** ([records.md § Describing a delivery](records.md#describing-a-delivery)): a message missing from a later copy wasn't removed.
- **Encrypted** to the parties' `recipients`, as `records.md` § Encrypted bundles says: post-quantum age recipients, or a passphrase. Encryption hides a thread from the channel it travels by. It doesn't stop a party that can decrypt it from passing it on.

## Erasure

A party that must erase what a message carried, because it holds personal data, a secret, or under a legal order, deletes the attachment's content from the copies it holds and from the copies it sends, and keeps the hash, as [intents.md § Redaction](intents.md#redaction) does for bodies. The message still verifies, since its signature covers the hash and not the content, and a reader shows the attachment as erased.

## Outcomes

| Code | When |
|---|---|
| `bad_attachment` | A file attachment's `content` doesn't have its `file.sha256`, or a record attachment's `content` doesn't parse as a record with a canonical form whose content hash is `record.sha256`. |
| `message_conflict` | A thread holds two different messages with the same `id`. Both are kept and shown. |
| `missing_parent` | A message follows a message the reader doesn't hold. Not a refusal: the message is shown, with what it follows. |

Signature outcomes are those of [records.md § Reading a signed bundle](records.md#reading-a-signed-bundle), for the bundle and for each message's `sig`.

[vectors/messages.json](../vectors/messages.json) gives attachments and the outcome of checking each, and sets of messages with the thread a reader assembles from them: its order, missing parents, conflicts, subject and parties.
