# Legible Records

**Legible, portable, pragmatic security records.**

Legible Records is a small set of conventions for security records that an organization owns: risk decisions, controls, policies, systems and data flows, diagrams, audit evidence. A Legible Record says what it is, where it came from and how sensitive its fields are. It moves between tools, firms and agents, and stays readable after the app that made it is gone.

- **Legible:** plain JSON, a short schema syntax, Markdown for long text. A person can open a file and understand it without special tools.
- **Portable:** every file names its type and version and says where it came from; bundles carry hashes. Records move with the organization they describe.
- **Pragmatic:** standard JSON Schema 2020-12 rather than a new schema language, a small subset of it, additive changes, lenses only when unavoidable.

Status: draft. The specification hasn't had its first release, and anything in it may change until it does. The `version` in a record or schema is its type's version, not the specification's.

## What's here

| Path | What it is |
|---|---|
| [spec/records.md](spec/records.md) | What every record and bundle contains |
| [spec/feeds.md](spec/feeds.md) | Feeds a reader polls for bundles, connection files, and the outcome codes readers return |
| [spec/intents.md](spec/intents.md) | Intents: one action that changed records, how it is signed, and a producer's log of them |
| [spec/messages.md](spec/messages.md) | Messages: threads between organizations, delivered as bundles by any channel, signed by whoever recorded each message, with text, files and records |
| [spec/software-releases.md](spec/software-releases.md) | Software releases: one release of a piece of software, its order, and what it was built from |
| [spec/schema-language.md](spec/schema-language.md) | The short form for writing schemas: its grammar, how it expands to JSON Schema, and how it's generated back |
| [spec/restricted-yaml.md](spec/restricted-yaml.md) | The YAML subset the short form is written in |
| [spec/rules.md](spec/rules.md) | The published subset, compatible changes, open value lists, lenses |
| [spec/filters.md](spec/filters.md) | Filters: saying which records of one type something covers, by conditions on their fields; what each condition means, which fields a filter may name, and checking a filter against its type |
| [spec/evaluating-filters.md](spec/evaluating-filters.md) | Legible Records Filters: exactly which records a filter picks, in, out or unknown, at two levels |
| [spec/selections-and-checks.md](spec/selections-and-checks.md) | Legible Records Filters: selections that keep what a filter picked, and checks that judge records against what is expected |
| [schemas/](schemas/) | The shared definitions every type uses, and the spec's own types (bundles, key sets, feeds, connection files, intents, messages, software releases, named filters, selections, checks), under `org.legiblerecords` |
| [fixtures/](fixtures/) | Records every implementation must accept or reject |
| [vectors/](vectors/) | Test vectors for the schema language, restricted YAML, filters, selections and checks, signatures, record signatures, key sets, key sets in DNS, bundles, feeds, intents and messages |
| [site/](site/) | The documentation site at [legiblerecords.org](https://legiblerecords.org): guides, this spec as pages, and the schemas at their `$id`s |

Everything in `spec/` is the core spec, except Legible Records Filters (`evaluating-filters.md` and `selections-and-checks.md`), a companion spec. A tool can implement the core spec without it: it can write, check and show filters without evaluating them.

## Types and namespaces

Legible Records defines how types work, not which types exist. Anyone publishes types under a domain they control, in reverse order: Monorail's controls type is `tech.monorail.controls.control`, published at `https://monorail.tech/schemas/`. Definitions every type shares live here, under `org.legiblerecords.*`, with `$id`s at `https://legiblerecords.org/schemas/`.

A file is then "a Legible Record of type `tech.monorail.controls.control`."

## A record

```json
{
  "$type": "tech.monorail.risk.appetite",
  "version": 1,
  "produced_by": { "app": "tolerance.monorail.tools", "build": "1.2.0" },
  "organization": "Example Co",
  "currency": "USD",
  "decided_at": "2026-11-18",
  "thresholds": [
    { "level": "serious", "label": "A major setback", "loss": 2000000, "one_in_years": 25 },
    { "level": "existential", "label": "Company-ending", "loss": 8000000, "one_in_years": 200 }
  ]
}
```

## Stewardship

[Monorail](https://monorail.tech) started Legible Records and maintains it for now. It is meant to be shared: if others come to depend on it, stewardship can move to a neutral body. See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).

## License

Each part is under the licence that suits how it's used:

| What | Licence |
|---|---|
| The specification's text, in `spec/`, and the site's guides, `site/src/*.md` | [CC BY 4.0](spec/LICENSE), by Monorail Technology: share and adapt it, with credit |
| The schemas, fixtures and test vectors, in `schemas/`, `fixtures/` and `vectors/` | [CC0 1.0](schemas/LICENSE): copy them into your own types, tests and tools with no conditions and no notice to keep |
| The code: the scripts in `scripts/` and the site's build, in `site/` | [Apache License 2.0](LICENSE) |

The schemas' licence is also served at `https://legiblerecords.org/schemas/LICENSE`, beside the schemas themselves.
