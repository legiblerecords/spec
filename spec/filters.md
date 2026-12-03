# Filters

Status: draft. Vectors: the checking cases in [vectors/filters.json](../vectors/filters.json).

A **filter** says which records of one type something covers: a type, and a list of conditions, each a statement about one record's fields. `status = active` and `level in (confidential, restricted)` say what they mean, so a filter is useful to a person before any tool runs it. A control that states its scope as a filter says what it covers more plainly, and with less room for doubt, than a paragraph can.

This document is part of the core spec. It says what a filter is, what its conditions mean, which fields a filter may name, and how a filter is checked against its type. Working out exactly which records a filter picks is [Evaluating filters](evaluating-filters.md). Keeping what a filter picked, and judging records against what is expected, is [Selections and checks](selections-and-checks.md). Those two are Legible Records Filters, a companion spec. A tool that implements the core spec can write, check and show filters without evaluating one.

## A filter

A filter is an object with `type`, the records' `$type`, and `where`, a list of conditions as strings. Its form is [`common.filter`](../schemas/org.legiblerecords.common/v1.yaml).

```json
{
  "type": "org.example.systems.system",
  "where": [
    "status = active",
    "production = true",
    "exposure in (internet-facing, authenticated)",
    "level in (confidential, restricted)"
  ]
}
```

- A field that picks records holds a filter inline. Its type is `common.filter`, so any JSON Schema validator checks its shape. Checking its conditions against the target type is [§ Checking a filter](#checking-a-filter).
- A filter worth naming and sharing is a record of type [`org.legiblerecords.filter`](../schemas/org.legiblerecords.filter/v1.yaml), with an `id`, a `title`, an optional `description`, and the filter. Many controls can cover "production systems holding confidential data", so it is written once. A field that points at one is `ref(filter)`. A type that takes either form has two optional fields, such as `applies_to` and `applies_to_ref`, and a `one_of` rule, since the published subset has no `anyOf` for it.
- An empty or absent `where` picks every record of the type.
- A filter names no version of its type. Field names are kept within a major version ([rules.md § Compatible changes](rules.md#compatible-changes)). A record of another version whose field was renamed doesn't give that field, so the filter's conditions on it are unknown for that record, not quietly out.

## Conditions

A condition is written in the grammar of [schema language § Conditions](schema-language.md#conditions), which rules share: it says how spaces, names and values are read. A condition's text, the condition as written with each run of whitespace outside a double-quoted value made one space, is how a selection or a check names it later.

What each condition means:

| Condition | Holds when |
|---|---|
| `a` | the field is given |
| `a = v` | the field equals `v` |
| `a in (v, w, …)` | the field is one of them |
| `a contains v` | the field is a list with `v` among its items |
| `a contains any (v, w, …)` | the field is a list with at least one of them among its items |
| `a under v` | the field is the key `v` or a key under it, in the taxonomy's tree: it equals `v` or starts with `v.`. On a list of keys, any item is ([§ Taxonomy fields](#taxonomy-fields)) |
| `a before x`, `a not_after x`, `a after x`, `a not_before x` | the field is less than `x`, less than or equal, greater, or greater or equal ([Evaluating filters § Comparisons](evaluating-filters.md#comparisons)) |
| `r -> (C, …)` | the record `r` refers to meets every `C` ([Evaluating filters § One step through a reference](evaluating-filters.md#one-step-through-a-reference)) |
| `not C` | `C` doesn't hold |
| `any_of(C, …)` | at least one `C` holds. Unlike in rules, it takes conditions, not only fields |

Values are compared as `unique` compares them in rules: numbers by value, strings by their characters, and values of different JSON types are never equal. `production = true` is out for a record whose `production` is the string `"true"`.

These meanings are normative. [Evaluating filters](evaluating-filters.md) makes each one exact, and never says otherwise.

### Paths

A path is a field of the record (`status`), a dotted path into an object (`auth.mfa`), or a path through a list (`identifiers[].system`). A step with `[]` steps into each item of a list, and the condition holds when it holds for any item. A path names fields only. It never names a list's position.

### Days and moments

- `today` is the day the filter is evaluated on, the organization's day. `today - 30 days` is thirty days before it, and `today + 2 weeks` fourteen after. Days are counted on the calendar: `today - 1 month` is the same date a month before, or that month's last day when it has no such date.
- A datetime falls on a day only in the organization's time zone. Its own offset never picks the day. So `last_seen_at before today` asks whether a system was last seen before today where the organization is.
- A field can be compared with another field of the record, or of the record a reference points to: `closed_at before opened_at + 30 days`, `disabled_at not_after person -> end_date + 1 day`.
- A filter never compares dates as text, and never reads a clock: it is handed the day.

[Evaluating filters § Comparisons](evaluating-filters.md#comparisons) is exact, down to which comparisons are unknown.

### In, out and unknown

Each condition gives a record one of three results. It is **in** when the condition holds, and **out** when it doesn't. It is **unknown** when the record doesn't give what the condition reads: a field that isn't there, a value of the wrong kind, or a reference to a record that isn't among the records. A record is in when every condition is in, out when any is out, and otherwise unknown. Each result comes with the condition that decided it: for out, the first that is out; for unknown, the first that is unknown.

- `not` swaps in and out, and leaves unknown as it is.
- `any_of` is in when any of its conditions is in, out when every one is out, and otherwise unknown.
- A bare field, such as `level`, is in when the field is given and out when it isn't. It is never unknown.

Unknown is its own result because the alternative drops records silently. A production system whose data level nobody has stated isn't outside a control's scope. It is a gap in the records, and the result should say so. A filter that wants "not given" to count as out says so: `level`, then `level in (…)`, puts a system without a level out, because the first condition is out.

[Evaluating filters § Results](evaluating-filters.md#results) is exact.

## Showing a filter

A tool that shows a filter shows its conditions as written, or in words. The words are each tool's own, but they say what [§ Conditions](#conditions) says each condition means. A tool that can't read a condition shows it as written rather than guess.

A tool shows which records a filter picks only when it has evaluated the filter as [Evaluating filters](evaluating-filters.md) says, or when it shows a [selection or a check](selections-and-checks.md), which keep what was picked. Words for a result, such as "level isn't given", never repeat the value of a field that isn't filterable ([§ Filterable fields](#filterable-fields)).

## Writing a filter

A filter is shared with everyone who holds it, so it is checked before it is written down.

- A tool that writes or publishes a filter checks it against its type ([§ Checking a filter](#checking-a-filter)), and doesn't write one that has problems.
- A tool that checks a record checks the filters it holds against the types they name, when it has their schemas, and reports each filter's problems as problems with the record.

Checking needs no evaluator. It reads the filter, the schemas and the taxonomies, and never a record.

## Filterable fields

A filter is a record that people keep and pass around. Anyone who holds the filter can read every value written in it. So a filter may write down only values that are fine to share. The results may hold more, as the records do. A list of the people a filter picks travels as personal data, just like the people records it was taken from.

A type says which of its fields a filter may compare with a value, in a list at its schema's root:

```json
"x-filterable": ["status", "production", "exposure", "level", "auth.mfa", "data_categories", "identifiers[].system"]
```

In the short form it is the document key `filterable` ([schema language § Document](schema-language.md#document)).

- **Giving** (`a`) and **following** (`->`) work on any field, since they write down no value. `emails` reads "has an email", and `person -> (…)` follows an account's person.
- **Comparing with a value** (`=`, `in`, `contains`, `under` and the comparisons) works only on a path the list names, written exactly as listed. A comparison whose right side is another field needs both fields filterable.
- Inside `->`, the type the reference points to applies its own list.
- A field that identifies a person, one whose data labels include `user.name`, `user.unique_id` or `user.contact`, or a key under one of them, can't be listed. A filter that holds `emails contains "ana@example.com"` would publish an address. Workplace facts such as a team or a start date are fine: a filter states a category or a threshold, not a person's value.
- Adding a path to the list is a compatible change. Removing one isn't, since filters may name it ([rules.md § Compatible changes](rules.md#compatible-changes)).

## Taxonomy fields

`under` reads keys from a taxonomy ([schema language § Taxonomies](schema-language.md#taxonomies)). A field says which taxonomy and list its keys come from with `taxonomy(…)`, which expands to `x-taxonomy`:

```yaml
data_categories?: taxonomy(org.example.data@1, categories)[]
```

With the example taxonomy there, `data_categories under user.financial` picks the systems that hold financial data of any kind:

| `data_categories` | Result |
|---|---|
| `[user.financial.credit_card]` | in: under `user.financial` |
| `[user.contact.email, user.financial]` | in: one item is `user.financial` itself |
| `[user.contact.email]` | out |
| not given | unknown |

- `under` works only on a list whose keys are dotted paths, each key's parent being the key without its last segment. That is what lets an evaluator decide `a under v` without the taxonomy: `a` equals `v`, or starts with `v.`.
- **Checking** needs the taxonomy: `under` on a field without `x-taxonomy` is a problem, and so is a `v` that isn't a key in its list.
- A taxonomy is named by version, so a filter means the same thing after a later version adds keys under `v`.

There is no operator for order, such as "confidential or higher". Write the list: `level in (confidential, restricted)`.

## Checking a filter

A checker takes a filter, the target type's expanded schema, the schemas of the types its `->` conditions reach, and the taxonomies its `under` conditions name. It reports each problem with the position of the condition in `where` (`null` for one about the whole filter), and a message. Messages below are fixed by the vectors, and `<path>` is written as in the condition.

| Problem | Message |
|---|---|
| No schema for the filter's `type` | `no type <type>` |
| A condition that doesn't fit the grammar, but would with spaces around a `-` (below) | `bad condition: write spaces around - in an offset` |
| Any other condition that doesn't fit the grammar | `bad condition` |
| A step of a path that isn't a field where it points | `no field <name>` |
| A `[]` step on a field that isn't a list | `<name> isn't a list` |
| A value compared with a path the type's `x-filterable` doesn't list | `<path> isn't filterable` |
| `=` or `in` with a value the field's schema can't hold, by `type`, `enum`, `const` or `pattern` | `<value> can't be <path>` |
| `contains` on a field that isn't a list | `contains needs a list: <path>` |
| `under` on a field without `x-taxonomy` | `under needs a taxonomy field: <path>` |
| `under` on a field whose taxonomy wasn't given | `no taxonomy <id>@<version>` |
| `under` with a key its taxonomy's list doesn't have | `<value> isn't in <id>@<version> <list>` |
| A comparison on a field that isn't a number, a date or a datetime | `<compare> needs numbers, dates or datetimes: <path>` |
| A comparison of a number with a date or a datetime, or an offset on a number | `<compare> compares a number with a date` |
| An offset in hours or minutes on a side that isn't a datetime | `hours and minutes need datetimes: <path>` |
| `->` on a path that doesn't end at a `ref(…)` of one kind. A list of references is written with `[]` | `-> needs a reference to one kind: <path>` |
| No schema for the kind a reference points to | `no type for <kind>` |

A field's kind is read from its expanded schema as rules read it ([schema language § The shapes](schema-language.md#the-shapes)). A date is a `$ref` to `common.date` or `"format": "date"`; a datetime is `common.datetime` or `"format": "date-time"`; a number is `"type": "integer"` or `"number"`. A path is followed through `properties`, `items`, and `$ref`s to the type's own `$defs` and `org.legiblerecords.common`.

A value outside an open list, one that `known(…)` expands to, is a warning and not a problem, since open lists grow: `<value> isn't a known <path>`.

A name takes a `-` that follows it ([schema language § Conditions](schema-language.md#conditions)), so an offset written without spaces, such as `end_date-1 day` or `today-1 day`, doesn't parse. A condition that doesn't parse gets the longer message when it would parse with a space on each side of every `-` that comes straight after a letter, a digit or `_` and straight before a digit, outside double quotes. Otherwise it gets `bad condition`. Both messages begin `bad condition`, so a reader can tell that a condition doesn't parse from that alone.

## Worked examples

Two cases from [vectors/filters.json](../vectors/filters.json), as of 2 December 2026 in `America/Los_Angeles`. The reasons are in words; the vectors give each as the position of the condition that decided it.

**Systems that need MFA** (`mfa-control-scope`):

```
status = active
production = true
exposure in (internet-facing, authenticated)
level in (confidential, restricted)
```

| System | `status` | `production` | `exposure` | `level` | Result |
|---|---|---|---|---|---|
| analytics-warehouse | active | true | authenticated | not given | unknown: level isn't given |
| billing-db-prod | active | true | internet-facing | restricted | in |
| build-runner | active | true | internal | confidential | out: exposure is internal |
| hr-suite | active | true | authenticated | confidential | in |
| legacy-ftp | retired | true | internet-facing | confidential | out: status is retired |
| marketing-site | active | true | internet-facing | public | out: level is public |
| staging-api | not given | false | authenticated | not given | out: production is false |

staging-api gives no status, but it is out, not unknown: one condition that is out decides the record, wherever it is. analytics-warehouse is the gap a control's owner needs to see.

**Accounts of people who left** (`accounts-of-people-who-left`), which follows each account's `person` reference:

```
kind = person
person -> (status = terminated, end_date before today - 1 day)
```

| Account | Its person | Result |
|---|---|---|
| aws-deploy-bot | none; `kind` is service | out: kind is service |
| github-4183920 | ana: terminated, left 20 November | in |
| jira-bo | bo: active | out: bo is active |
| mail-ed | `person:ed#profile`, a reference to part of a record | unknown: the reference has a part |
| okta-00u1a2b | ana | in, though the account is suspended: the filter doesn't ask |
| slack-u07xk | only a `person_match`, which is never followed | unknown: no person linked |
| sso-fay | fay: terminated, no end date | unknown: fay's end date isn't given |
| vpn-dee | `person:dee`, not among the records | unknown: dee's record isn't here |
| wiki-cy | cy: terminated, left 1 December | out: 1 December isn't before 1 December |

## Vectors

[vectors/filters.json](../vectors/filters.json) holds two kinds of case. The checking cases are this document's:

- **Checking:** `filter`, `schemas` (expanded bodies, the target type's and those its references reach), optionally `taxonomies` (from `<id>@<version>` to the taxonomy), and `expect`, with `problems` and `warnings`, each `condition` and `message`, in the order of the conditions.

A checker passes every checking case. The evaluation cases are [Evaluating filters](evaluating-filters.md#vectors)'.
