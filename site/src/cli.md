---
title: CLI
lede: Every legible command. The npm package's command has the same ones, except feeds, filters and selections, and adds age encryption.
---

## Schemas and records

| Command | Does |
|---|---|
| `legible expand <schema.yaml>` | Expands a short-form schema to JSON Schema |
| `legible generate <schema.json>` | Writes a JSON Schema back as canonical short form |
| `legible lint <schema>` | Checks a published type against the published subset |
| `legible check-compat <old> <new>` | Lists changes that would break readers or writers of the old version |
| `legible validate -s <schema> <record.json\|record.ndjson>…` | Validates records against their types, chosen by `$type` and `version`; a `.ndjson` file holds one record per line |
| `legible record hash <record.json>…` | Prints each record's [content hash](/types/#content-lines), what an external reference's `sha256` pins |

For a published type, give the base of its `$id` with `--base`. Shared names such as `date` then point at `org.legiblerecords.common`. `validate` never fetches anything: give every schema it needs with `-s`. It reports a failure in a `.ndjson` file by its line, as `<file>: line <n>: <pointer>: <message>`.

## Bundles

| Command | Does |
|---|---|
| `legible bundle pack <file or dir>… -o <bundle.zip>` | Packs records and attachments into a bundle, with record sets for large kinds |
| `legible bundle verify <bundle>` | Checks hashes, file list, references and signature |
| `legible bundle unpack <bundle> -d <dir>` | Verifies, then writes the files into a new or empty directory |
| `legible bundle sign <bundle.zip> -k <key.json> -o <signed.zip>` | Signs a bundle's manifest as stored |

`pack` writes a kind with more than 1,000 records as a record set. `--set <kind>` (repeatable) asks for one, and `--no-sets` writes every record as its own file.

`verify` and `unpack` take `--pin <publisher>/<id>=<public_key>` and `--key-set <keys.json>`, each repeatable, and `-i <identity>` to decrypt.

## Keys

| Command | Does |
|---|---|
| `legible keys new --publisher <domain> --id <id> -o <key.json>` | Makes a signing key and prints its key-set entry |
| `legible keys sign <keys.json> -k <key.json> -o <keys.sig>` | Endorses a key set |

## Filters and selections

A [filter](/spec/filters/) picks records of one type. A [selection](/spec/selections-and-checks/#named-filters-and-selections) keeps what one picked, as of a day. The npm package's command doesn't have these yet.

| Command | Does |
|---|---|
| `legible filter check -f <filter.json> -s <schema>… [-t <taxonomy.json>…]` | Checks a filter against its type: conditions that parse, fields the type has and lists as filterable, values those fields can hold. Prints problems (exit 1) and warnings |
| `legible filter run -f <filter.json> --zone <zone> [--as-of <day>] <bundle\|record files\|dir>…` | Runs a filter over records and prints each record of its type as in, out or unknown, with the condition that decided it |
| `legible selection make -f <filter.json> --id <id> --zone <zone> [--as-of <day>] [--pin] <records>… -o <selection.json>` | Runs a filter and keeps the run as a selection record |
| `legible selection rerun <selection.json> <records>…` | Reruns a selection's filter as of its own day and zone, and lists what's different (exit 1 when anything is) |

`--zone` is the organization's IANA time zone. `--as-of` is the day `today` means. Without it, `run` and `make` read the clock once, so give it to get the same result again later.

## Feeds

| Command | Does |
|---|---|
| `legible feed publish <dir> --feed <id> --stream <id> …` | Packs records into a stream of a feed in a directory |
| `legible feed check <connection.json>` | Polls a feed and reports each stream's outcome. Keeps nothing. |
| `legible feed pull <connection.json> --state <dir> --out <dir>` | Polls a feed, writes accepted bundles, and keeps reader state |

## Exit status

| Status | Means |
|---|---|
| 0 | Everything passed |
| 1 | The input has problems |
| 2 | The tool couldn't run |
