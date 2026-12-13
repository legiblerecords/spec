# Selections and checks

Status: draft. Part of Legible Records Filters, a companion to the core spec: a tool that implements the core spec needn't implement it. Vectors: [vectors/selections.json](../vectors/selections.json) and [vectors/checks.json](../vectors/checks.json).

A selection keeps what a filter picked, as of a day. A check judges records against what is expected, as of a day. Both are made by [evaluating filters](evaluating-filters.md) at level 2, since both carry an as-of day and zone. Both are records, so a reader that implements only the core spec can still show one: it shows what the record says, and doesn't recompute it.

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
| `sample` | How a selection picked by hand was drawn from a population (§ Samples). |
| `by`, `at` | Who made it, and when: stamped ([records.md § Stamped fields](records.md#stamped-fields)). |

- Members are keys of the selection's `type`, not `kind:key` references, so a selection can travel without its members (an auditor's request for "these 12 accounts, as they were on 1 March") and still be a valid bundle.
- Readers show a selection. They don't recompute it. Anyone with the records it was made from can verify it (§ Verifying a selection).
- A selection of people or accounts holds personal data, as the records it was taken from do. Its `unknown` conditions are filters' conditions, so they follow [§ Filterable fields](filters.md#filterable-fields).

### Making a selection

A tool that keeps a filter's run as a selection writes, from the filter, the as-of day and zone, and the results:

- `type`, and `filter` as it ran. From a named filter, `filter` is the named filter's `filter`, and `filter_from` is its `$type` (`org.legiblerecords.filter`), its `id` as `key`, and its content hash as `sha256` ([records.md § Content lines](records.md#content-lines)).
- `as_of`: the day and the zone.
- `members`: each record that is in, by its key, in key order. A selection that pins what each record said gives each member its content hash as `sha256`. `members` is there even when no record is in.
- `unknown`: each record that is unknown, by its key, in key order, with the condition that decided it: its text in `where`, exactly as written there. Left out when no record is unknown.
- Records that are out aren't listed.
- `at` and `by` are stamped: `at` from the tool's clock, and `by` only when the tool authenticated who ran it ([records.md § Stamped fields](records.md#stamped-fields)).

### Samples

An auditor tests a control by sampling: from a population, such as every account active on 1 March, they draw some members and ask for evidence about each. The population is a selection made by a filter; the sample is a selection picked by hand, whose `sample` says how it was drawn:

| Field | Meaning |
|---|---|
| `method` | `random`, each member picked by chance; `systematic`, every nth from a starting point; or `judgmental`, a person's choice. An open list. |
| `population` | The selection it was drawn from, by type, key and content hash. |
| `seed` | What reproduces a random or systematic draw, the seed, or the start and interval, as the tool that drew it writes them. |
| `tool` | The tool that drew it, with its version. |

- A writer gives `sample` only on a selection without `filter`: a filter's selection isn't drawn by hand. A reader shows a selection with both as its filter made it, and shows `sample` as what it says, unchecked.
- A sample's members should be members of its `population`. A reader that holds the population shows any that aren't.
- Nothing here reproduces a draw: `seed` means something only to the tool that wrote it. It is kept so that whoever drew the sample, or their tool, can show it again.

### Verifying a selection

A selection can be verified against records: its filter is [evaluated](evaluating-filters.md) again, as of its own `as_of` day and zone, over the records given, and the results are compared with what it kept. Given the records it was made from, a selection with no findings is verified. Each difference is a finding: the key of a record of the selection's `type`, and a message. Findings are in key order, and for one key in the order of the table.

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
- A check of people or accounts holds personal data, as a selection of them does. Its reasons keep [§ Filterable fields](filters.md#filterable-fields)' rule.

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

[vectors/selections.json](../vectors/selections.json) holds two kinds of case too:

- **Making:** `filter`, or `named_filter` (an `org.legiblerecords.filter` record), `as_of`, `records`, the selection's `id`, and `pin` (whether members carry `sha256`). `expect` is the selection, without its stamped `at` and `by`.
- **Verifying:** `selection` and `records`. `expect` is the findings, each `key` and `message`.

[vectors/checks.json](../vectors/checks.json) holds three kinds of case:

- **Running:** `scope`, a list whose entries are each a `filter`, a `named_filter` or a `selection` record; `expects`, a list of filters; `as_of`; `records`; the check's `id`; optionally `of`, the record it is a check of; and `records_out`. `expect` is the check, without its stamped `at` and `by`, or `{error}` when no check is written.
- **Verifying:** `check` and `records`. `expect` is the findings, each `record` (absent for the whole check) and `message`, or `{error}` when the check can't be verified.
- **Adding up:** `check`. `expect` is the problems' messages, in order.
