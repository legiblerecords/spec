# Rules for published types

Status: draft.

These rules keep records written today readable by tools written later, and the reverse.

## The published subset

A published type's expanded schema doesn't use:

- `else`, `dependentSchemas` or `dependentRequired`;
- `if`, `then`, `not` or `oneOf`, other than inside a rule member;
- `anyOf`, other than inside a rule member or for a value that may be null;
- `allOf`, other than inside a rule member, or to hold rule members and nothing else;
- `additionalProperties: false`, at any level: readers must accept fields they don't know;
- `x-stamp`, other than on a property, with the value `actor`, `author` or `at` ([records.md § Stamped fields](records.md#stamped-fields));
- `x-filterable`, other than on the body, as a list of distinct paths that each lead to a property, through `properties`, `items` and `$ref`s to the type's own `$defs` and `org.legiblerecords.common` ([filters.md § Filterable fields](filters.md#filterable-fields)). No path may lead to a property whose `x-data` holds `user.name`, `user.unique_id` or `user.contact`, or a label within one of them;
- `x-taxonomy`, other than as `taxonomy(…)` expands it, with `"type": "string"` or `["string", "null"]` ([schema language § Type expressions](schema-language.md#type-expressions)).

A **rule member** is an entry of an `allOf` list that has an `x-rule` and is exactly what that rule expands to ([schema language § Rules](schema-language.md#rules)): its other keywords are the rule's expansion and nothing more. Checking the subset includes checking each rule member against its rule.

A type with variants uses an explicit `kind` field, with optional fields for each kind, rather than `oneOf`.

Use `enum` only for a set that will never grow. Use `known(…)` for everything else.

## Numbers, dates and units

- Put the unit in the field name or its description: `loss` with a record-level `currency`, `events_per_year`, `one_in_years`.
- Probabilities are numbers from 0 to 1.
- Dates without a time are `string(date)`; moments are `string(date-time)` with an offset.
- A date is a calendar day and has no time zone. A moment falls on a day only in a stated zone, so a type that counts days from a moment says whose days they are. A moment's offset is how it was written, not where the organization is, and isn't used to choose the day.
- Money is in units of one ISO 4217 currency named once in the record.

## Compatible changes

Within a major version, a new schema may only:

- add an optional field;
- add a value to a `known(…)` list;
- relax a constraint: a wider range, a longer maximum, allowing null;
- remove a rule;
- mark a field stamped (add `x-stamp`): writers already fill it, and a reader of the old version reads it the same way;
- add a path to `x-filterable`;
- add `x-taxonomy` to a field that already holds that taxonomy's keys, written to its pattern;
- change descriptions and examples.

Anything else needs a new major version: removing or renaming a field, making a field required, narrowing a range, changing a field's type, adding a rule, turning a `known(…)` list into an `enum`, removing or changing a field's stamp, removing a path from `x-filterable`, or removing or changing a field's `x-taxonomy`.

Rules are compared by their `x-rule` text: a rule whose text changes is one rule removed and another added.

A change in what a field *means* is not a new version but a new type.

## Lenses

A new major version should ship with a lens from the previous one when the change can be written as a sequence of these operations, from [Cambria](https://inkandswitch.com/cambria):

| Operation | Does |
|---|---|
| rename | renames a field |
| add, remove | adds or removes a field, with a default for the other direction |
| hoist, plunge | moves a field out of or into a nested object |
| wrap, head | turns a value into a one-item list, or a list into its first item |
| convert | maps values, such as `"open"` to `true` |

Each lens has fixtures for both directions. A change that can't be written this way, such as one that needs a statistical fit, gets a documented one-way conversion instead.

## Conformance

Every published type ships with fixtures: records that a conforming reader must accept and records it must reject, each named for the reason. An implementation may say it supports a type only if it passes that type's fixtures.
