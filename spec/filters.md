# Filters

Status: draft. Vectors: [vectors/filters.json](../vectors/filters.json), and for selections and checks [vectors/selections.json](../vectors/selections.json) and [vectors/checks.json](../vectors/checks.json).

A **filter** picks records of one type: a type and a list of conditions, each a statement about one record's fields. A record is **in** when every condition holds, **out** when one doesn't, and **unknown** when the record doesn't say enough to decide. Each result comes with the condition that decided it.

A filter is written once and read the same way by every tool: a checker in JavaScript, a store that compiles it to SQL, an authorization token. The same filter, records, day and time zone give the same results everywhere. That makes the members of a set something anyone can compute and check rather than argue about. An auditor can rerun a filter on the same records and get the same answer, and two days' results can be compared.

A filter's conditions extend the conditions in [rules](schema-language.md#rules). They add comparisons with a day, tests on lists, a test on taxonomy keys, and one step through a reference.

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

```
condition = "not" condition
          | "any_of(" condition ("," condition)* ")"
          | path "->" "(" inner ("," inner)* ")"
          | test
inner     = "not" inner
          | "any_of(" inner ("," inner)* ")"
          | test
test      = path "=" value
          | path "in" "(" value ("," value)* ")"
          | path "contains" "any" "(" value ("," value)* ")"
          | path "contains" value
          | path "under" value
          | path compare operand
          | path
compare   = "before" | "not_after" | "after" | "not_before"
path      = step ("." step)*
step      = name ["[]"]
name      = [A-Za-z_][A-Za-z0-9_-]*
```

`inner` is a condition inside `->`. It may not step through another reference, on either side of a comparison. Operands are in [§ Comparisons](#comparisons).

Spaces may separate tokens, but may not come before `(` after `any_of`, or before `[]`. `not`, `in`, `contains`, `any`, `under` and the four comparisons are separated from what follows them by a space, and so is an offset's amount from its unit: `1 day`, not `1day`. `->` has a space on each side.

A name takes every character it can. A `-` straight after a name is part of it, so `started_on-1 day` names a field `started_on-1` and doesn't parse: write `started_on - 1 day`. The same goes for `today`: `today-1 day` doesn't parse either.

Two words aren't names where they stand alone. `not` followed by a space always begins `not C`, so a field named `not` can only be tested for being given, as the condition `not`. An operand that is exactly `today` is the as-of day, so a field named `today` can't be on the right of a comparison. `not.a`, `today_review` and `today.x` are paths as usual.

A **value** is read as in rules, the way `enum`'s values are: a value in double quotes is a JSON string, a JSON number is a number, a value starting with `'` or the word `null` is a problem, and anything else is the string as written, trimmed. One thing is added: `true` and `false` are booleans. Write `"true"` for the word. A value ends at a `,` or `)` outside double quotes, or at the end of the condition. `contains any` followed by `(` is the list form, so write `contains "any"` to look for the word.

A condition's **text** is formed as a rule's text is: each run of whitespace outside a double-quoted value becomes one space, and the ends are trimmed.

| Condition | Holds when |
|---|---|
| `a` | the field is given |
| `a = v` | the field equals `v` |
| `a in (v, w, …)` | the field is one of them |
| `a contains v` | the field is a list with `v` among its items |
| `a contains any (v, w, …)` | the field is a list with at least one of them among its items |
| `a under v` | the field is the key `v` or a key under it, in the taxonomy's tree: it equals `v` or starts with `v.`. On a list of keys, any item is ([§ Taxonomy fields](#taxonomy-fields)) |
| `a before x`, `a not_after x`, `a after x`, `a not_before x` | the field is less than `x`, less than or equal, greater, or greater or equal ([§ Comparisons](#comparisons)) |
| `r -> (C, …)` | the record `r` refers to meets every `C` ([§ One step through a reference](#one-step-through-a-reference)) |
| `not C` | `C` doesn't hold |
| `any_of(C, …)` | at least one `C` holds. Unlike in rules, it takes conditions, not only fields |

Values are compared as `unique` compares them in rules: numbers by value, strings by their characters, and values of different JSON types are never equal. `production = true` is out for a record whose `production` is the string `"true"`.

### Paths

A path is a field of the record (`status`), a dotted path into an object (`auth.mfa`), or a path through a list (`identifiers[].system`). A step with `[]` steps into each item of a list, and the condition holds when it holds for any item. A path names fields only. It never names a list's position.

## Comparisons

`before`, `not_after`, `after` and `not_before` compare a field with an operand:

```
operand = "today" [offset]
        | literal
        | key [offset]
        | key "->" key [offset]
offset  = ("+" | "-") amount unit
unit    = "day" | "days" | "week" | "weeks" | "month" | "months"
        | "year" | "years" | "hour" | "hours" | "minute" | "minutes"
key     = name ("." name)*
```

- `today` is the **as-of day**, the organization's day the filter is evaluated on ([§ Evaluating](#evaluating)). `today - 30 days` and `today + 2 weeks` are days relative to it.
- A **literal** is a number (`7.5`), a date (`2026-12-01`) or a datetime (`2026-12-01T09:00:00Z`). A date or a datetime may be in double quotes.
- Anything else is another field of the same record. With `->`, it is a field of the record a reference points to, one step away: `disabled_at not_after person -> end_date + 1 day`. A field on the right has no `[]`, since it must be one value.
- `amount` is a whole number from 0 to 9999, written in digits.

Each side is read as a number, a day or a moment, from its value, not from the type's schema:

- a JSON number is a number;
- a string in the form `YYYY-MM-DD`, naming a date that exists, is a day;
- a string in RFC 3339's `date-time` form, with `Z` or an offset, is a moment;
- `today` is a day.

The two sides are then compared this way:

| Sides | With no offset, or one in days to years | With an offset in hours or minutes |
|---|---|---|
| two numbers | with no offset, compared as numbers; with one, unknown | unknown |
| two days | compared as days | unknown |
| a day and a moment | the moment becomes a day, and they compare as days | unknown |
| two moments | with no offset, compared as moments; with an offset in days to years, both become days first | compared as moments |
| anything else | unknown | unknown |

- **A moment becomes a day** only in the organization's zone, as the [time zone rule](rules.md#numbers-dates-and-units) requires: the day on which that moment falls in the as-of zone. A moment's own offset is never used to pick the day.
- **Day offsets count on the calendar.** A day is one day, a week seven. A month is the same date in the month that many months away, or that month's last day when it has no such date: 31 March minus 1 month is 28 February, or 29 in a leap year. A year is twelve months. A day outside the years 0001 to 9999 makes the condition unknown.
- **Hours and minutes** are only for two moments, which are then compared as moments: `closed_at before opened_at + 4 hours`.
- So `closed_at before opened_at + 30 days`, with both datetimes, compares the organization's days: closed on a day before the 30th day after the day it was opened.

That is all the arithmetic there is: one side, plus or minus one fixed amount, compared with another. A filter never compares dates as text, and never reads a clock: it is handed the day.

There are no periods, such as "this quarter" or "the last fiscal year". A rolling `today - 3 months` is close to "quarterly". But an auditor who reads "quarterly" usually means calendar or fiscal quarters, and those need the organization's fiscal year.

## Results

Every condition gives a record one of three results: **in** when it holds, **out** when it doesn't, and **unknown** when the record doesn't give what the condition reads.

### Given

A value is **given** when it is present and isn't `null`, an empty list or an empty string. Unlike in rules, this is read from the value alone, never from the schema. So an evaluator needs only the filter and the records.

### Each condition

A path gives its values: for a path without `[]`, the one value at its end. For a path with `[]`, the value at its end under each item of each list it steps into. A value is missing when a step isn't there, isn't an object, or (for `[]`) isn't a list with at least one item.

- `a` is in when any of the path's values is given. Otherwise it is out. It is never unknown.
- Every other test reads each of the path's values. A value that isn't given is unknown. A given value is in or out by the test, or unknown when the test can't read it: `contains` on a value that isn't a list, `under` on a value that isn't a string or a list (an item of the list that isn't a string is unknown, and the items are joined as `any_of` joins them), or a comparison the table in [§ Comparisons](#comparisons) leaves unknown. A comparison whose right side isn't given is unknown too.
- The path's results are joined as `any_of` joins them. The test is in when it is in for any value, out when it is out for every value, and unknown otherwise.

### Joining results

This is Kleene's three-valued logic, which SQL also uses:

- **All of them** (the filter's `where`, and the conditions inside `->`): out if any is out; otherwise unknown if any is unknown; otherwise in.
- **`any_of`**: in if any is in; otherwise unknown if any is unknown; otherwise out.
- **`not`**: in and out swap; unknown stays unknown.

Unknown is its own result because the alternative drops records silently. A production system whose data level nobody has stated isn't outside a control's scope. It is a gap in the records, and the result should say so. A filter that wants "not given" to count as out says so: `level`, then `level in (…)`, makes a record without a level out, because the first condition is out.

### The reason

Each record's result says which condition of `where` decided it, by position:

- **out:** the first condition that is out;
- **unknown:** the first condition that is unknown, there being none out;
- **in:** every condition, so none is named.

A reader puts the reason in words from the condition and the record: "level is public", "level isn't given", "no person linked". The vectors fix which condition decides. The words are each implementation's own, but they keep [§ Filterable fields](#filterable-fields)' rule: a reason never repeats a value of a field that isn't filterable. An unknown's words say what wasn't given or couldn't be read.

## One step through a reference

`r -> (C, …)` holds when the record that `r` refers to meets every `C`. The record is found among the evaluator's inputs by its `kind:key` reference ([records.md § References](records.md#references)).

- Each of the path's values must be a `kind:key` reference to a record among the inputs. A value that isn't given is unknown, as for any test. So is a reference that has `#part`, or whose record isn't among the inputs, or a value that isn't a reference at all.
- For a reference that resolves, the result is the conditions' results joined as all of them, on the record it points to.
- A list of references is written with `[]`, as any path into a list is: `approvers[] -> (status = active)` is in when any approver's record is active.
- Only `ref(…)` fields are followed, written `kind:key`. An `externalRef` is never followed, because following it would mean fetching, and a filter never fetches. A `personMatch` is never followed either: a match is a reader's judgement, not a link. An account that names its person only by a match is unknown, which, for a control about people who have left, is a finding in its own right.
- There is one step, never two. `inner` conditions can't contain `->`.

## Evaluating

An evaluator takes:

- a filter that parses (a filter that doesn't parse is refused, not evaluated);
- the **records**: those of the filter's type, and any that its `->` conditions may reach, each known by its `kind:key`, as in a bundle;
- the **as-of day**, a date;
- the **zone**, an IANA time zone name, the organization's.

It gives a result for every input record whose `$type` is the filter's `type`, whatever its version: in, out or unknown, and the position of the condition that decided it. It reads nothing else: not the type's schema, not a clock, not the network.

A record is a JSON object. When the as-of day and zone don't change, neither does any result.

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

`under` reads keys from a taxonomy. A **taxonomy** is a JSON document with an `id`, a `version`, and one or more named lists of entries, each with a `key`. Here is a small data taxonomy with one list, `categories`:

```json
{
  "id": "org.example.data",
  "version": 1,
  "categories": [
    { "key": "user", "name": "Data about people" },
    { "key": "user.contact", "name": "Contact details" },
    { "key": "user.contact.email", "name": "Email address" },
    { "key": "user.financial", "name": "Financial data" },
    { "key": "user.financial.credit_card", "name": "Card number" }
  ]
}
```

A field says which taxonomy and list its keys come from with the short form `taxonomy(<id>@<version>, <list>)`, which expands to `x-taxonomy` ([schema language § Type expressions](schema-language.md#type-expressions)):

```yaml
data_categories?: taxonomy(org.example.data@1, categories)[]
```

The keys form a tree: a key is **under** another when it starts with that key and a `.`, so `user.financial.credit_card` is under `user.financial`, and both are under `user`. Being under says nothing about order: no key is higher or lower than another.

Then `data_categories under user.financial` picks the systems that hold financial data of any kind:

| `data_categories` | Result |
|---|---|
| `[user.financial.credit_card]` | in: under `user.financial` |
| `[user.contact.email, user.financial]` | in: one item is `user.financial` itself |
| `[user.contact.email]` | out |
| not given | unknown |

- Legible Records doesn't define any taxonomy. Types say which they use.
- `under` works only on a list whose keys are dotted paths, each key's parent being the key without its last segment. That is what lets an evaluator decide `a under v` without the taxonomy: `a` equals `v`, or starts with `v.`.
- **Checking** needs the taxonomy: `under` on a field without `x-taxonomy` is a problem, and so is a `v` that isn't a key in its list.
- A taxonomy is named by version, so a filter means the same thing after a later version adds keys under `v`. A type that wants the new keys names the new version.

There is no operator for order, such as "confidential or higher". Write the list: `level in (confidential, restricted)`.

## Checking a filter

A checker takes a filter, the target type's expanded schema, the schemas of the types its `->` conditions reach, and the taxonomies its `under` conditions name. It reports each problem with the position of the condition in `where` (`null` for one about the whole filter), and a message. Messages below are fixed by the vectors, and `<path>` is written as in the condition.

| Problem | Message |
|---|---|
| No schema for the filter's `type` | `no type <type>` |
| A condition that doesn't fit the grammar | `bad condition` |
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

## Named filters and selections

A filter that runs is often worth keeping with what it picked. Two types in this namespace do that.

**[`org.legiblerecords.filter`](../schemas/org.legiblerecords.filter/v1.yaml)** names a filter: `id`, `title`, `description` and `filter`.

**[`org.legiblerecords.selection`](../schemas/org.legiblerecords.selection/v1.yaml)** is a set of records of one type, as of a day:

| Field | Meaning |
|---|---|
| `id` | The selection's key. |
| `type` | The members' `$type`. |
| `filter` | The filter that picked them, copied, even when it came from a named filter. Absent for a list someone picked by hand. |
| `filter_from` | The named filter it came from, by type, key and content hash. A named filter can change later, and the selection says what actually ran. |
| `as_of` | The `day` and `zone` it was evaluated on. Required with `filter`. |
| `members` | The records that were in, each by `key`, and by `sha256` when the selection pins what each record said. |
| `unknown` | The records the filter couldn't decide, each with the `condition` that left it unknown, as written. |
| `reason` | Why it was made, in a sentence. |
| `by`, `at` | Who made it, and when: stamped ([records.md § Stamped fields](records.md#stamped-fields)). |

- Members are keys of the selection's `type`, not `kind:key` references, so a selection can travel without its members (an auditor's request for "these 12 accounts, as they were on 1 March") and still be a valid bundle.
- Readers show a selection. They don't recompute it. Anyone with the records it was made from can verify it (§ Verifying a selection).
- A selection of people or accounts holds personal data, as the records it was taken from do. Its `unknown` conditions are filters' conditions, so they follow [§ Filterable fields](#filterable-fields).

### Making a selection

A tool that keeps a filter's run as a selection writes, from the filter, the as-of day and zone, and the results:

- `type`, and `filter` as it ran. From a named filter, `filter` is the named filter's `filter`, and `filter_from` is its `$type` (`org.legiblerecords.filter`), its `id` as `key`, and its content hash as `sha256` ([records.md § Content lines](records.md#content-lines)).
- `as_of`: the day and the zone.
- `members`: each record that is in, by its key, in key order. A selection that pins what each record said gives each member its content hash as `sha256`. `members` is there even when no record is in.
- `unknown`: each record that is unknown, by its key, in key order, with the condition that decided it: its text in `where`, exactly as written there. Left out when no record is unknown.
- Records that are out aren't listed.
- `at` and `by` are stamped: `at` from the tool's clock, and `by` only when the tool authenticated who ran it ([records.md § Stamped fields](records.md#stamped-fields)).

### Verifying a selection

A selection can be verified against records: its filter is evaluated again, as of its own `as_of` day and zone, over the records given, and the results are compared with what it kept. Given the records it was made from, a selection with no findings is verified. Each difference is a finding: the key of a record of the selection's `type`, and a message. Findings are in key order, and for one key in the order of the table.

| Finding | Message |
|---|---|
| A member or an unknown record that isn't among the records | `no record` |
| A member with `sha256` whose content hash is now different | `changed since it was selected` |
| A record whose result is different now. Before is `in` for a member, `unknown` for an unknown record, and `wasn't selected` for any other record of the type | `was in, is out`, `wasn't selected, is in`, and so on |
| An unknown record that is unknown now by another condition | `unknown at another condition: <condition>` |

- A record that isn't among the records has no result now, so `no record` is its only finding.
- A selection made by hand has no filter to run again: only `no record` and `changed since it was selected` apply.
- A finding isn't an error in the selection. It says the records have changed since, or that the selection was made from other records. The selection still says what was picked on its day.

## Checks

A **check** is one judgement over records, as of a day: what was looked at, whether each record it covered met what was expected, and the outcome. It is to a filter what a selection is, plus a judgement. A control, a policy statement or a contract clause says what it covers and what it expects; a check says what the records showed on a day. It isn't an assessment, a sign-off or an attestation. Those can cite checks as evidence.

**[`org.legiblerecords.check`](../schemas/org.legiblerecords.check/v1.yaml)**:

| Field | Meaning |
|---|---|
| `id` | The check's key. |
| `of` | What it is a check of, such as a control, by type, key and content hash. |
| `as_of` | The `day` and `zone` it was judged on. |
| `scope` | What was looked at. Each entry is a `filter`, copied as it ran (with `filter_from` when it came from a named filter), or a `selection`, by type, key and content hash. Each entry may carry `expects`: filters of the entry's type, copied as they ran, that its records must meet. |
| `judged_by` | How the records were judged: `conditions` when each entry's `expects` judged them, so anyone with the records can verify the check; a `program`, which anyone holding it can run again; or a `producer`, whose code only it runs. |
| `records` | Each record in or unknown, and, with `records_out`, each record out, as `kind:key`, in that order. Each has `applies` (`in`, `out` or `unknown`); for one that is in, `met` (`yes`, `no` or `unknown`); and, for any but in and met, a `reason`: the `condition` that decided it, as written, and the `scope` entry it is in. It may have `excepted_by`, an exception that covers it not being met, and `changes_on`, the first day its result could change with these records. |
| `findings` | Judgements about the records together, such as "7 admins; the limit is 5": the records it is `about`, whether it is `met`, and its `text`. |
| `counts` | `in`, `out`, `unknown`, and of those in, `met`, `not_met`, `met_unknown` and `excepted`. |
| `outcome` | `met`, `not_met` or `unknown` (below). |
| `changes_on` | The earliest `changes_on` of its records and findings. |
| `reason` | Why it was made, in a sentence. |
| `by`, `at` | Stamped ([records.md § Stamped fields](records.md#stamped-fields)). |

- A record is covered when any scope entry picks it. Records are `kind:key` and not references a bundle resolves, so a check can travel without its records.
- Readers show a check. They don't recompute it. A check judged by `conditions` can be verified by anyone with the records (§ Verifying a check); one judged by a `program` by anyone holding it; one judged by a `producer` only there. A reader says which.
- `reason.condition` is a condition's text, so a reader can put it in its own words. `reason.text` is the producer's words, which a program gives in place of a condition.
- A check of people or accounts holds personal data, as a selection of them does. Its reasons keep [§ Filterable fields](#filterable-fields)' rule.

### The outcome

One rule, whoever judged the records:

1. `not_met` when a record that is in, or a finding, has `met` `no` and no `excepted_by`;
2. otherwise `unknown` when a record's `applies` is `unknown`, or a record or a finding has `met` `unknown`;
3. otherwise `met`.

An unknown counts against a clean outcome, as in a filter: a record whose data level nobody has stated is a gap in the records, not a pass.

### What must add up

A check's `counts`, `outcome` and `changes_on` follow from its rows, and a reader checks that they do. Each disagreement is a problem, with the message in the table, in the order of the table:

| Problem | Message |
|---|---|
| `records` isn't in `kind:key` order | `records aren't in kind:key order` |
| A record that is out, without `records_out` | `<record> is out, and records_out isn't set` |
| A record's `scope` past the last entry | `<record>: scope <n> is past the last entry` |
| An `expects` filter of another type than its entry's filter | `scope <i>: expects <j> is a filter of <type>, not <type>` |
| A count that isn't what the rows give: `in`, `unknown`, `met`, `not_met`, `met_unknown` and `excepted` count the rows (`excepted`, those with `excepted_by`); `out` counts the rows that are out when `records_out` is set, and is at least zero otherwise | `counts.<name> is <n>, the records give <m>` |
| An outcome the rule above doesn't give | `outcome is <x>, the records give <y>` |
| A `changes_on` that isn't the earliest of the rows', or one given when no row has one, or none given when one does | `changes_on is <x>, the records give <y>`, with `none` for absent |

### Running a check

A tool that runs a check judges records by conditions, and writes the check from the scope (filters, named filters and selections), the `expects` filters, the records, the as-of day and zone, and, when it is a check of something, that record:

- Each `expects` filter goes to every scope entry of its type: a filter's `type`, or a selection's. One whose type no entry has is an error, `no scope entry is of <type>`, and no check is written.
- `scope`: each entry, as for a selection's filter (`filter`, and `filter_from` from a named filter), or a selection as `selection`: its `$type`, its `id` as `key`, and its content hash as `sha256`. Then its `expects`, in the order given, left out when it has none.
- `judged_by`: `{conditions: true}`.
- `of`: the record's `$type`, its `id` as `key`, and its content hash as `sha256`.
- For each entry, each record of its type gets a result: a filter's, as of the day and zone; or, for a selection, `in` when it is a member, `unknown` with the selection's condition when it is among its `unknown`, and `out` otherwise.
- **`applies`**: `in` when any entry is in; otherwise `unknown` when any is unknown; otherwise `out`. For unknown, `scope` and `reason.condition` are the first unknown entry's, in scope order. For out, they are the first entry's of the record's type, and `reason` is left out when that entry is a selection.
- **`met`**, for a record that is in: every `expects` filter of every entry it is in, in scope order and then `expects` order, is evaluated as of the day and zone. `yes` when every one is in; `no` when one is out; otherwise `unknown`. For `no`, `scope` and `reason.condition` are the first filter's that is out; for `unknown`, the first's that is unknown. An entry with no `expects` adds nothing: a record in only such entries meets it.
- `records`: each record in or unknown, in `kind:key` order, and the ones out only when the tool is asked to list them, with `records_out: true`. A tool writes no `reason.text`, `excepted_by` or `changes_on` from conditions alone; a producer that knows its exceptions or its days may add them, and then the counts and outcome follow.
- `counts`, `outcome` and, when a row has one, `changes_on`, as § What must add up gives them. `out` counts every record of the scope's types that is out, listed or not.
- `at` and `by` are stamped, as for a selection.

### Verifying a check

A check judged by `conditions` can be verified against records: it is run again from its own `scope`, `expects`, day and zone, over the records given, and compared with what it says. Given the records it was made from, a check with no findings is verified. A selection in its scope is looked up among the records by its type and key; one that isn't there, or whose content hash is different, means the check can't be verified: `selection <key> isn't among the records as the check pinned it`. A check judged by a `program` or a `producer` can't be verified by conditions: `a check judged by a program or a producer can't be verified by conditions`.

Each difference is a finding, a record's `kind:key` and a message, in `kind:key` order, and for one record in the order of the table. A finding about the whole check comes last, with no record.

| Finding | Message |
|---|---|
| A listed record that isn't among the records | `no record` |
| A record whose `applies` is different now. Before is what the check lists, or `out` for a record it doesn't | `was in, is unknown`, `was out, is in`, and so on |
| A record in before and now whose `met` is different | `met was yes, is no`, and so on |
| A record whose result is the same, unknown, out and listed, or in and not met or met unknown, but decided by another condition now | `at another condition: <condition>` |
| An outcome that is different now. A record's `excepted_by` is kept while it is still not met, and findings are kept as they are | `outcome was met, is not_met`, and so on |

A finding isn't an error in the check. It says the records have changed since, or that the check was made from other records.

## Vectors

[vectors/filters.json](../vectors/filters.json) holds two kinds of case:

- **Evaluation:** `filter`, `as_of` (`day` and `zone`), `records` (an object from `kind:key` to record), and `expect`, a result for every record of the filter's type, in key order: `record` (its `kind:key`), `result`, and `condition`, the position in `where` of the condition that decided it, for out and unknown.
- **Checking:** `filter`, `schemas` (expanded bodies, the target type's and those its references reach), optionally `taxonomies` (from `<id>@<version>` to the taxonomy), and `expect`, with `problems` and `warnings`, each `condition` and `message`, in the order of the conditions.

Every implementation passes the evaluation cases. A checker passes the checking cases.

[vectors/selections.json](../vectors/selections.json) holds two kinds of case too:

- **Making:** `filter`, or `named_filter` (an `org.legiblerecords.filter` record), `as_of`, `records`, the selection's `id`, and `pin` (whether members carry `sha256`). `expect` is the selection, without its stamped `at` and `by`.
- **Verifying:** `selection` and `records`. `expect` is the findings, each `key` and `message`.

[vectors/checks.json](../vectors/checks.json) holds three kinds of case:

- **Running:** `scope`, a list whose entries are each a `filter`, a `named_filter` or a `selection` record; `expects`, a list of filters; `as_of`; `records`; the check's `id`; optionally `of`, the record it is a check of; and `records_out`. `expect` is the check, without its stamped `at` and `by`, or `{error}` when no check is written.
- **Verifying:** `check` and `records`. `expect` is the findings, each `record` (absent for the whole check) and `message`, or `{error}` when the check can't be verified.
- **Adding up:** `check`. `expect` is the problems' messages, in order.
