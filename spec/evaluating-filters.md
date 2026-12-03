# Evaluating filters

Status: draft. Part of Legible Records Filters, a companion to the core spec: a tool that implements the core spec needn't implement it. Vectors: the evaluation cases in [vectors/filters.json](../vectors/filters.json).

[filters.md](filters.md) says what a filter is, what its conditions mean, and how one is checked against its type. This document says exactly which records a filter picks: each record's result, in, out or unknown, and the condition that decided it. Where [filters.md](filters.md) says what a condition means in words, this document makes it exact.

A filter is written once and read the same way by every tool: a checker in JavaScript, a store that compiles it to SQL, an authorization token. The same filter, records, day and time zone give the same results everywhere. That makes the members of a set something anyone can compute and check rather than argue about. An auditor can rerun a filter on the same records and get the same answer, and two days' results can be compared.

## Levels

Evaluating has two levels, so that the part most filters use can be built without a calendar, time zones or a store of records.

- **Level 1** evaluates each record by itself, against values written in the filter. It has every test in [filters.md § Conditions](filters.md#conditions) but two: comparisons other than with a number literal, and `->`. `under` is level 1, since deciding it needs no taxonomy: `a` equals `v`, or starts with `v.`.
- **Level 2** adds the rest of [§ Comparisons](#comparisons) (with `today`, a date or datetime literal or another field, and offsets) and [§ One step through a reference](#one-step-through-a-reference).

| | Level 1 | Level 2 |
|---|---|---|
| Inputs | the filter, and the records of its type | adds the as-of day, the zone, and the records `->` reaches |
| Needs | JSON values and strings | adds calendar arithmetic, IANA time zones, and finding a record by its `kind:key` |

A condition needs level 2 when it has `->` anywhere in it, or a comparison whose operand isn't a number literal. Every other condition is level 1. A filter's level is the highest any of its conditions needs, so it is read from the filter's text alone, before any record.

An evaluator says which level it implements. Given a filter above that level, it refuses the filter (`needs level 2`) and gives no results: none, rather than some.

The level never changes a result. A number literal compared with a value that isn't a number is unknown at either level ([§ Comparisons](#comparisons)), so a filter gives the same results wherever it is accepted.

[Selections and checks](selections-and-checks.md) need level 2.

## Evaluating

An evaluator takes:

- a filter that parses, at a level it implements (a filter that doesn't parse, or that needs a higher level, is refused, not evaluated);
- the **records**: those of the filter's type, and, at level 2, any that its `->` conditions may reach, each known by its `kind:key`, as in a bundle;
- the **as-of day**, a date;
- the **zone**, an IANA time zone name, the organization's.

A level-1 filter reads neither the as-of day nor the zone, so its results don't depend on them.

It gives a result for every input record whose `$type` is the filter's `type`, whatever its version: in, out or unknown, and the position of the condition that decided it. It reads nothing else: not the type's schema, not a clock, not the network.

A record is a JSON object. When the as-of day and zone don't change, neither does any result.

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

A reader puts the reason in words from the condition and the record: "level is public", "level isn't given", "no person linked". The vectors fix which condition decides. The words are each implementation's own, but they keep [§ Filterable fields](filters.md#filterable-fields)' rule: a reason never repeats a value of a field that isn't filterable. An unknown's words say what wasn't given or couldn't be read.

## Comparisons

`before`, `not_after`, `after` and `not_before` compare a field with an operand. A comparison with a number literal is level 1; every other comparison is level 2 ([§ Levels](#levels)).

Its operand is an `operand` in the grammar of [schema language § Conditions](schema-language.md#conditions):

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

## One step through a reference

This is level 2 ([§ Levels](#levels)). `r -> (C, …)` holds when the record that `r` refers to meets every `C`. The record is found among the evaluator's inputs by its `kind:key` reference ([records.md § References](records.md#references)).

- Each of the path's values must be a `kind:key` reference to a record among the inputs. A value that isn't given is unknown, as for any test. So is a reference that has `#part`, or whose record isn't among the inputs, or a value that isn't a reference at all.
- For a reference that resolves, the result is the conditions' results joined as all of them, on the record it points to.
- A list of references is written with `[]`, as any path into a list is: `approvers[] -> (status = active)` is in when any approver's record is active.
- Only `ref(…)` fields are followed, written `kind:key`. An `externalRef` is never followed, because following it would mean fetching, and a filter never fetches. A `personMatch` is never followed either: a match is a reader's judgement, not a link. An account that names its person only by a match is unknown, which, for a control about people who have left, is a finding in its own right.
- There is one step, never two. `inner` conditions can't contain `->`.

## Vectors

[vectors/filters.json](../vectors/filters.json) holds the evaluation cases: `filter`, `level` (the filter's level, 1 or 2), `as_of` (`day` and `zone`), `records` (an object from `kind:key` to record), and `expect`, a result for every record of the filter's type, in key order: `record` (its `kind:key`), `result`, and `condition`, the position in `where` of the condition that decided it, for out and unknown.

An evaluator passes every case at or below its level, and refuses every case above it. The file's checking cases are the core spec's ([filters.md § Vectors](filters.md#vectors)).
