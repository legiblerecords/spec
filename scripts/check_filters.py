"""Filters (spec/filters.md, spec/evaluating-filters.md, spec/selections-and-checks.md): a parser and
evaluator written from the prose, for check_vectors.py.

Every evaluation case in vectors/filters.json is re-evaluated here, and every checking case's
problems are checked for form. Every selection in vectors/selections.json is made, or verified,
again here. Nothing here is shared with an implementation.

LEGIBLE_VECTORS_MUTATION may name filter-* and selection-* mutations, each turning off one rule, so that
scripts/check_mutations.py can show the vectors catch its absence.
"""

import calendar
import hashlib
import json
import os
import re
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

MUTATIONS = set(filter(None, os.environ.get("LEGIBLE_VECTORS_MUTATION", "").split(",")))

NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_-]*")
NUMBER = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?")
DAY = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})")
MOMENT = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})[Tt]([0-9]{2}):([0-9]{2}):([0-9]{2})(\.[0-9]+)?([Zz]|[+-][0-9]{2}:[0-9]{2})")
REFERENCE = re.compile(r"[a-z][a-z-]*:[a-z0-9-]+")
COMPARE = ("not_after", "not_before", "before", "after")
UNITS = {"day": "days", "days": "days", "week": "weeks", "weeks": "weeks", "month": "months",
         "months": "months", "year": "years", "years": "years", "hour": "hours", "hours": "hours",
         "minute": "minutes", "minutes": "minutes"}
IN, OUT, UNKNOWN = "in", "out", "unknown"
MISSING = object()


class Bad(Exception):
    pass


# Parsing ----------------------------------------------------------------------------------

class Parser:
    def __init__(self, text):
        self.s, self.i = text, 0

    def spaces(self):
        while self.i < len(self.s) and self.s[self.i] in " \t\n\r":
            self.i += 1

    def peek(self, word):
        return self.s.startswith(word, self.i)

    def take(self, word):
        if not self.peek(word):
            raise Bad(f"expected {word}")
        self.i += len(word)

    def keyword(self, word):
        """The word, followed by a space: the space is required."""
        if self.peek(word + " "):
            self.i += len(word) + 1
            self.spaces()
            return True
        return False

    def name(self):
        m = NAME.match(self.s, self.i)
        if not m:
            raise Bad("expected a name")
        self.i = m.end()
        return m.group()

    def path(self, lists=True):
        steps = []
        while True:
            name = self.name()
            is_list = False
            if self.peek("[]"):
                if not lists:
                    raise Bad("[] in a key")
                self.i += 2
                is_list = True
            steps.append((name, is_list))
            if self.peek(".") and NAME.match(self.s, self.i + 1):
                self.i += 1
                continue
            return tuple(steps)

    def value(self):
        self.spaces()
        if self.peek('"'):
            j = self.i + 1
            while j < len(self.s) and self.s[j] != '"':
                j += 2 if self.s[j] == "\\" else 1
            if j >= len(self.s):
                raise Bad("unclosed quote")
            value = json.loads(self.s[self.i:j + 1])
            self.i = j + 1
            self.spaces()
            return value
        j = self.i
        while j < len(self.s) and self.s[j] not in ",)":
            j += 1
        text = re.sub(r"\s+", " ", self.s[self.i:j].strip())
        self.i = j
        if not text or text.startswith("'") or text == "null":
            raise Bad("bad value")
        if text in ("true", "false"):
            return text == "true"
        if NUMBER.fullmatch(text):
            return json.loads(text)
        return text

    def values(self):
        self.take("(")
        out = [self.value()]
        while self.peek(","):
            self.i += 1
            out.append(self.value())
        self.take(")")
        return out

    def conditions(self, inner):
        self.take("(")
        out = [self.condition(inner)]
        while self.peek(","):
            self.i += 1
            out.append(self.condition(inner))
        self.take(")")
        return out

    def condition(self, inner=False):
        self.spaces()
        if self.keyword("not"):
            node = ("not", self.condition(inner))
        elif self.peek("any_of("):
            self.i += len("any_of")
            node = ("any_of", self.conditions(inner))
        else:
            node = self.test(inner)
        self.spaces()
        return node

    def test(self, inner):
        path = self.path()
        at = self.i
        self.spaces()
        if self.peek("->"):
            if inner or self.s[at:self.i] != " " or not self.peek("-> "):
                raise Bad("bad ->")
            self.i += 3
            self.spaces()
            return ("follow", path, self.conditions(True))
        if self.peek("="):
            self.i += 1
            return ("eq", path, self.value())
        if self.i == at and self.i < len(self.s) and self.s[self.i] not in ",)":
            raise Bad("expected a space")
        if self.keyword("in"):
            return ("in", path, self.values())
        if self.keyword("contains"):
            if self.peek("any ") and self.s[self.i + 4:].lstrip(" ").startswith("("):
                self.i += 4
                self.spaces()
                return ("contains_any", path, self.values())
            return ("contains", path, self.value())
        if self.keyword("under"):
            return ("under", path, self.value())
        for op in COMPARE:
            if self.keyword(op):
                return ("cmp", path, op, self.operand(inner))
        return ("given", path)

    def operand(self, inner):
        self.spaces()
        if re.compile(r"today(?![A-Za-z0-9_.-])").match(self.s, self.i):
            self.i += 5
            return ("today", self.offset_())
        if self.peek('"'):
            return ("lit", literal(self.value(), quoted=True))
        m = re.compile(r"[^\s,()]+").match(self.s, self.i)
        token = m.group() if m else ""
        if token and not NAME.match(token):
            self.i = m.end()
            return ("lit", literal(token, quoted=False))
        key = self.path(lists=False)
        via = None
        at = self.i
        self.spaces()
        if self.peek("->"):
            if inner or self.s[at:self.i] != " " or not self.peek("-> "):
                raise Bad("bad ->")
            self.i += 3
            self.spaces()
            via, key = key, self.path(lists=False)
        else:
            self.i = at
        return ("field", via, key, self.offset_())

    def offset_(self):
        self.spaces()
        if not (self.peek("+") or self.peek("-")):
            return None
        sign = 1 if self.s[self.i] == "+" else -1
        self.i += 1
        self.spaces()
        m = re.compile(r"[0-9]+").match(self.s, self.i)
        if not m or len(m.group()) > 4:
            raise Bad("bad amount")
        self.i = m.end()
        if not self.peek(" "):
            raise Bad("expected a unit")
        self.spaces()
        u = re.compile(r"[a-z]+").match(self.s, self.i)
        if not u or u.group() not in UNITS:
            raise Bad("bad unit")
        self.i = u.end()
        return (sign * int(m.group()), UNITS[u.group()])


def level(node):
    """evaluating-filters.md § Levels: 2 for -> anywhere, or a comparison whose operand isn't a number literal."""
    kind = node[0]
    if kind == "not":
        return level(node[1])
    if kind == "any_of":
        return max(level(n) for n in node[1])
    if kind == "follow":
        return 2
    if kind == "cmp":
        op = node[3]
        number = op[0] == "lit" and isinstance(op[1], (int, float)) and not isinstance(op[1], bool)
        return 1 if number else 2
    return 1


def literal(value, quoted):
    if not quoted and isinstance(value, str) and NUMBER.fullmatch(value):
        return json.loads(value)
    if isinstance(value, str) and (read_day(value) or read_moment(value)):
        return value
    raise Bad("bad literal")


def parse(text):
    p = Parser(text)
    node = p.condition()
    if p.i != len(p.s):
        raise Bad("trailing text")
    return node


# Reading values ---------------------------------------------------------------------------

def read_day(text):
    m = DAY.fullmatch(text) if isinstance(text, str) else None
    if not m:
        return None
    try:
        return date(int(m[1]), int(m[2]), int(m[3]))
    except ValueError:
        return None


def read_moment(text):
    m = MOMENT.fullmatch(text) if isinstance(text, str) else None
    if not m:
        return None
    try:
        zone = timezone.utc if m[8] in "Zz" else timezone(
            (1 if m[8][0] == "+" else -1) * timedelta(hours=int(m[8][1:3]), minutes=int(m[8][4:6])))
        micro = int((m[7] or ".0")[1:7].ljust(6, "0"))
        return datetime(int(m[1]), int(m[2]), int(m[3]), int(m[4]), int(m[5]), int(m[6]), micro, zone)
    except ValueError:
        return None


def kind_of(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return ("num", value)
    if read_day(value):
        return ("day", read_day(value))
    if read_moment(value):
        return ("moment", read_moment(value))
    return None


def day_in(moment, zone):
    if "filter-moment-day-utc" in MUTATIONS:
        return moment.astimezone(timezone.utc).date()
    return moment.astimezone(ZoneInfo(zone)).date()


def shift_day(day, amount, unit):
    if unit == "days":
        return day + timedelta(days=amount)
    if unit == "weeks":
        return day + timedelta(days=7 * amount)
    months = amount if unit == "months" else 12 * amount
    if "filter-month-days" in MUTATIONS:
        return day + timedelta(days=30 * months)
    total = day.year * 12 + day.month - 1 + months
    y, m = divmod(total, 12)
    m += 1
    if not 1 <= y <= 9999:
        raise OverflowError
    return date(y, m, min(day.day, calendar.monthrange(y, m)[1]))


def json_equal(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        if "filter-number-bool" in MUTATIONS:
            return a == b
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(json_equal(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(json_equal(a[k], b[k]) for k in a)
    return type(a) is type(b) and a == b


def given(value):
    if value is MISSING or value is None or value == []:
        return False
    if isinstance(value, str) and value == "" and "filter-given-empty-string" not in MUTATIONS:
        return False
    return True


def walk(record, path):
    current = [record]
    for name, is_list in path:
        nxt = []
        for value in current:
            if not isinstance(value, dict) or name not in value:
                nxt.append(MISSING)
                continue
            child = value[name]
            if is_list:
                if isinstance(child, list) and child:
                    nxt.extend(child)
                else:
                    nxt.append(MISSING)
            else:
                nxt.append(child)
        current = nxt
    return current


# Evaluating -------------------------------------------------------------------------------

def all_of(results):
    if "filter-first-unknown-wins" in MUTATIONS:
        for r in results:
            if r != IN:
                return r
        return IN
    if OUT in results:
        return OUT
    return UNKNOWN if UNKNOWN in results else IN


def any_of(results):
    if IN in results:
        return IN
    return UNKNOWN if UNKNOWN in results else OUT


def swap(result):
    if result == UNKNOWN and "filter-not-unknown" in MUTATIONS:
        return IN
    return {IN: OUT, OUT: IN, UNKNOWN: UNKNOWN}[result]


def missing_result():
    return OUT if "filter-missing-is-out" in MUTATIONS else UNKNOWN


class Context:
    def __init__(self, records, day, zone):
        self.records, self.today, self.zone = records, day, zone

    def target(self, value):
        if not isinstance(value, str) or not REFERENCE.fullmatch(value) or value not in self.records:
            return None
        return self.records[value]


def per_value(record, path, test):
    results = []
    for value in walk(record, path):
        results.append(test(value) if given(value) else missing_result())
    return any_of(results)


def evaluate(node, record, ctx):
    op = node[0]
    if op == "not":
        return swap(evaluate(node[1], record, ctx))
    if op == "any_of":
        return any_of([evaluate(n, record, ctx) for n in node[1]])
    if op == "given":
        return IN if any(given(v) for v in walk(record, node[1])) else OUT
    if op == "follow":
        def follow(value):
            target = ctx.target(value)
            if target is None:
                return OUT if "filter-follow-missing-out" in MUTATIONS else UNKNOWN
            return all_of([evaluate(n, target, ctx) for n in node[2]])
        return per_value(record, node[1], follow)
    if op == "eq":
        return per_value(record, node[1], lambda v: IN if json_equal(v, node[2]) else OUT)
    if op == "in":
        return per_value(record, node[1], lambda v: IN if any(json_equal(v, w) for w in node[2]) else OUT)
    if op in ("contains", "contains_any"):
        wanted = [node[2]] if op == "contains" else node[2]

        def contains(v):
            if not isinstance(v, list):
                return UNKNOWN
            return IN if any(json_equal(item, w) for item in v for w in wanted) else OUT
        return per_value(record, node[1], contains)
    if op == "under":
        key = node[2]

        def one(v):
            if not isinstance(v, str) or not isinstance(key, str):
                return UNKNOWN
            if "filter-under-prefix" in MUTATIONS:
                return IN if v.startswith(key) else OUT
            return IN if v == key or v.startswith(key + ".") else OUT

        def under(v):
            return any_of([one(item) for item in v]) if isinstance(v, list) else one(v)
        return per_value(record, node[1], under)
    if op == "cmp":
        right = operand(node[3], record, ctx)
        if right is MISSING:
            return UNKNOWN
        return per_value(record, node[1], lambda v: compare(v, node[2], right, ctx))
    raise AssertionError(op)


def operand(node, record, ctx):
    """(kind, value, offset) for the right side, or MISSING when it isn't given or can't be read."""
    if node[0] == "today":
        return ("day", ctx.today, node[1])
    if node[0] == "lit":
        return kind_of(node[1]) + (None,)
    _, via, key, offset = node
    source = record
    if via is not None:
        [ref] = walk(record, via)
        source = ctx.target(ref) if given(ref) else None
        if source is None:
            return MISSING
    [value] = walk(source, key)
    if not given(value):
        return MISSING
    k = kind_of(value)
    return MISSING if k is None else k + (offset,)


def compare(value, op, right, ctx):
    left = kind_of(value)
    if left is None:
        return UNKNOWN
    (lk, lv), (rk, rv, offset) = left, right
    try:
        if offset and offset[1] in ("hours", "minutes"):
            if lk != "moment" or rk != "moment":
                return UNKNOWN
            rv = rv + timedelta(**{offset[1]: offset[0]})
        elif offset:
            if "num" in (lk, rk):
                return UNKNOWN
            if lk == rk == "moment" and offset[1] == "days" and "filter-offset-moments" in MUTATIONS:
                rv = rv + timedelta(days=offset[0])
            else:
                if lk == "moment":
                    lk, lv = "day", day_in(lv, ctx.zone)
                if rk == "moment":
                    rk, rv = "day", day_in(rv, ctx.zone)
                rv = shift_day(rv, *offset)
        else:
            if (lk == "num") != (rk == "num"):
                return UNKNOWN
            if {lk, rk} == {"day", "moment"}:
                lv = day_in(lv, ctx.zone) if lk == "moment" else lv
                rv = day_in(rv, ctx.zone) if rk == "moment" else rv
    except (OverflowError, ValueError):
        return UNKNOWN
    holds = {"before": lv < rv, "not_after": lv <= rv, "after": lv > rv, "not_before": lv >= rv}[op]
    return IN if holds else OUT


def evaluate_filter(flt, records, day, zone):
    """Each record of the filter's type, in key order: (kind:key, result, position or None)."""
    nodes = [parse(text) for text in flt.get("where", [])]
    ctx = Context(records, day, zone)
    out = []
    for ref in sorted(records):
        record = records[ref]
        if record.get("$type") != flt["type"]:
            continue
        results = [evaluate(n, record, ctx) for n in nodes]
        result = all_of(results)
        position = None if result == IN else results.index(result)
        out.append((ref, result, position))
    return out


# Checking the vectors ---------------------------------------------------------------------

_P = r"[A-Za-z_][A-Za-z0-9_-]*(?:\[\])?(?:\.[A-Za-z_][A-Za-z0-9_-]*(?:\[\])?)*"
_C = r"(?:before|not_after|after|not_before)"
PROBLEMS = [re.compile(t) for t in (
    r"no type [a-z0-9.-]+", r"bad condition", r"bad condition: write spaces around - in an offset", rf"no field {_P}", rf"{_P} isn't a list",
    rf"{_P} isn't filterable", rf".+ can't be {_P}", rf"contains needs a list: {_P}",
    rf"under needs a taxonomy field: {_P}", r"no taxonomy [a-z0-9.-]+@[0-9]+", r".+ isn't in [a-z0-9.-]+@[0-9]+ [a-z_][a-z0-9_]*",
    rf"{_C} needs numbers, dates or datetimes: {_P}", rf"{_C} compares a number with a date",
    rf"hours and minutes need datetimes: {_P}", rf"-> needs a reference to one kind: {_P}",
    r"no type for [a-z][a-z-]*")]
WARNINGS = [re.compile(rf".+ isn't a known {_P}")]


SPACES = "bad condition: write spaces around - in an offset"


def spaced(text):
    """filters.md § Checking a filter: a space on each side of every - straight after a letter, a
    digit or _ and straight before a digit, outside double quotes."""
    out, quoted, i = [], False, 0
    while i < len(text):
        ch = text[i]
        if quoted and ch == "\\":
            out.append(text[i:i + 2])
            i += 2
            continue
        if ch == '"':
            quoted = not quoted
        if (not quoted and ch == "-" and i > 0 and re.match(r"[A-Za-z0-9_]", text[i - 1])
                and i + 1 < len(text) and text[i + 1].isdigit()):
            out.append(" - ")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def parses(text):
    try:
        parse(text)
        return True
    except Bad:
        return False


def check_filters(path, problems):
    data = json.loads(path.read_text())
    if not isinstance(data.get("description"), str):
        problems.append(f"{path.name}: no description")
    names, seen = set(), {IN: 0, OUT: 0, UNKNOWN: 0}
    for i, case in enumerate(data["cases"]):
        where = f"{path.name} case {i} ({case.get('name')})"
        name = case.get("name")
        if not name or name in names:
            problems.append(f"{where}: missing or duplicate name")
        names.add(name)
        flt = case.get("filter")
        if not isinstance(flt, dict) or not isinstance(flt.get("type"), str):
            problems.append(f"{where}: no filter")
            continue
        if "records" in case:
            if set(case) != {"name", "level", "filter", "as_of", "records", "expect"}:
                problems.append(f"{where}: an evaluation case has name, level, filter, as_of, records and expect")
                continue
            try:
                want_level = max([level(parse(text)) for text in flt.get("where", [])], default=1)
            except Bad as err:
                problems.append(f"{where}: a condition doesn't parse ({err})")
                continue
            if case["level"] != want_level:
                problems.append(f"{where}: level is {case['level']!r}, its conditions need {want_level}")
            as_of = case["as_of"]
            day = read_day(as_of.get("day"))
            if day is None:
                problems.append(f"{where}: as_of.day isn't a day")
                continue
            try:
                got = evaluate_filter(flt, case["records"], day, as_of["zone"])
            except Bad as err:
                problems.append(f"{where}: a condition doesn't parse ({err})")
                continue
            want = [(e.get("record"), e.get("result"), e.get("condition")) for e in case["expect"]]
            for e in case["expect"]:
                seen[e.get("result")] = seen.get(e.get("result"), 0) + 1
                if (e.get("result") == IN) != ("condition" not in e):
                    problems.append(f"{where}: {e.get('record')} needs a condition when, and only when, it isn't in")
            if got != want:
                for g, w in zip(got + [None] * len(want), want + [None] * len(got)):
                    if g != w:
                        problems.append(f"{where}: expected {w}, the re-check gives {g}")
                        break
        elif "schemas" in case:
            if set(case) - {"name", "filter", "schemas", "taxonomies", "expect"} or "expect" not in case:
                problems.append(f"{where}: a checking case has name, filter, schemas, taxonomies and expect")
                continue
            expect = case["expect"]
            if set(expect) != {"problems", "warnings"}:
                problems.append(f"{where}: expect has problems and warnings")
                continue
            count = len(flt.get("where", []))
            for kind, templates in (("problems", PROBLEMS), ("warnings", WARNINGS)):
                last = -1
                for p in expect[kind]:
                    c = p.get("condition")
                    if set(p) != {"condition", "message"} or not (c is None or isinstance(c, int) and 0 <= c < count):
                        problems.append(f"{where}: a {kind[:-1]} needs condition, null or a position in where, and message")
                        continue
                    if (c if c is not None else -1) < last:
                        problems.append(f"{where}: {kind} out of order")
                    last = c if c is not None else -1
                    if not any(t.fullmatch(p["message"]) for t in templates):
                        problems.append(f"{where}: message {p['message']!r} fits no template")
                    if c is not None:
                        try:
                            parse(flt["where"][c])
                            parsed = True
                        except Bad:
                            parsed = False
                        if parsed == p["message"].startswith("bad condition"):
                            problems.append(f"{where}: condition {c} {'parses' if parsed else 'does not parse'}, against {p['message']!r}")
                        elif not parsed:
                            want = SPACES if parses(spaced(flt["where"][c])) else "bad condition"
                            if p["message"] != want:
                                problems.append(f"{where}: condition {c} should give {want!r}, not {p['message']!r}")
        else:
            problems.append(f"{where}: neither records nor schemas")
    if not all(seen.values()):
        problems.append(f"{path.name}: needs records that are in, out and unknown")
    levels = {c.get("level") for c in data["cases"] if "records" in c}
    if levels != {1, 2}:
        problems.append(f"{path.name}: needs evaluation cases at level 1 and level 2")
    return len(data["cases"])


# Selections -------------------------------------------------------------------------------

SELECTION_CASE = {"making": {"name", "filter", "named_filter", "as_of", "records", "id", "pin", "expect"},
                  "verifying": {"name", "selection", "records", "expect"}}


def content_hash(record):
    from check_vectors import canonical, without_provenance
    if "selection-pin-provenance" not in MUTATIONS:
        record = without_provenance(record)
    return hashlib.sha256(canonical(record).encode("utf-8")).hexdigest()


def results_by_key(flt, records, day, zone):
    """For each record of the filter's type, by key: (result, condition text or None)."""
    out = {}
    for ref, result, position in evaluate_filter(flt, records, day, zone):
        text = None if position is None else flt["where"][position]
        if text and "selection-condition-normalized" in MUTATIONS:
            text = " ".join(text.split())
        out[ref.split(":", 1)[1]] = (result, text)
    return out


def make_selection(case):
    """selections-and-checks.md § Making a selection, without the stamped at and by."""
    named = case.get("named_filter")
    flt = named["filter"] if named else case["filter"]
    as_of = case["as_of"]
    results = results_by_key(flt, case["records"], read_day(as_of["day"]), as_of["zone"])
    by_key = {ref.split(":", 1)[1]: r for ref, r in case["records"].items() if r.get("$type") == flt["type"]}
    selection = {"$type": "org.legiblerecords.selection", "version": 1, "id": case["id"], "type": flt["type"],
                 "filter": flt}
    if named:
        selection["filter_from"] = {"type": named["$type"], "key": named["id"], "sha256": content_hash(named)}
    selection["as_of"] = as_of
    members = []
    for key in sorted(k for k, (result, _) in results.items() if result == IN):
        member = {"key": key}
        if case["pin"]:
            member["sha256"] = content_hash(by_key[key])
        members.append(member)
    selection["members"] = members
    unknown = [{"key": key, "condition": condition} for key, (result, condition) in sorted(results.items())
               if result == UNKNOWN]
    if unknown or "selection-empty-unknown" in MUTATIONS:
        selection["unknown"] = unknown
    return selection


def verify_selection(selection, records):
    """selections-and-checks.md § Verifying a selection: [(key, message)]."""
    type_ = selection["type"]
    present = {ref.split(":", 1)[1]: r for ref, r in records.items() if r.get("$type") == type_}
    before = {m["key"]: ("in", None) for m in selection["members"]}
    before.update({u["key"]: ("unknown", u["condition"]) for u in selection.get("unknown", [])})
    pins = {m["key"]: m["sha256"] for m in selection["members"] if "sha256" in m}
    now = {}
    if "filter" in selection:
        as_of = selection["as_of"]
        now = results_by_key(selection["filter"], records, read_day(as_of["day"]), as_of["zone"])
    findings = []
    for key in sorted(set(before) | set(present)):
        if key not in present:
            findings.append((key, "no record"))
            continue
        if key in pins and content_hash(present[key]) != pins[key]:
            findings.append((key, "changed since it was selected"))
        if key not in now:
            continue
        was, was_condition = before.get(key, ("wasn't selected", None))
        result, condition = now[key]
        if was == "wasn't selected" and (result == OUT or "selection-new-unknown" in MUTATIONS):
            continue
        if was != result:
            before_text = was if was == "wasn't selected" else f"was {was}"
            findings.append((key, f"{before_text}, is {result}"))
        elif result == UNKNOWN and condition != was_condition and "selection-verify-condition" not in MUTATIONS:
            findings.append((key, f"unknown at another condition: {condition}"))
    return findings


def check_selections(path, problems):
    from check_fixtures import load_registry
    from jsonschema import Draft202012Validator, FormatChecker
    root = path.parent.parent
    schema = json.loads((root / "schemas" / "org.legiblerecords.selection" / "v1.json").read_text())
    validator = Draft202012Validator(schema, registry=load_registry(), format_checker=FormatChecker())
    data = json.loads(path.read_text())
    if not isinstance(data.get("description"), str):
        problems.append(f"{path.name}: no description")
    names, messages = set(), set()
    for i, case in enumerate(data["cases"]):
        where = f"{path.name} case {i} ({case.get('name')})"
        name = case.get("name")
        if not name or name in names:
            problems.append(f"{where}: missing or duplicate name")
        names.add(name)
        kind = "verifying" if "selection" in case else "making"
        one_filter = kind == "verifying" or ("filter" in case) != ("named_filter" in case)
        if not set(case) <= SELECTION_CASE[kind] or "expect" not in case or not one_filter:
            problems.append(f"{where}: a {kind} case has {', '.join(sorted(SELECTION_CASE[kind]))}")
            continue
        if kind == "making":
            for error in validator.iter_errors({**case["expect"], "at": "2026-12-02T00:00:00Z"}):
                problems.append(f"{where}: the expected selection isn't valid: {error.message}")
            got = make_selection(case)
            if got != case["expect"]:
                problems.append(f"{where}: expected {json.dumps(case['expect'])}, the re-check gives {json.dumps(got)}")
        else:
            for error in validator.iter_errors(case["selection"]):
                problems.append(f"{where}: the selection isn't valid: {error.message}")
            want = [(f.get("key"), f.get("message")) for f in case["expect"]]
            messages.update(m.split(":")[0] if m.startswith("unknown at") else m for _, m in want)
            got = verify_selection(case["selection"], case["records"])
            if got != want:
                problems.append(f"{where}: expected {want}, the re-check gives {got}")
    needed = {"no record", "changed since it was selected", "unknown at another condition", "was in, is out",
              "was in, is unknown", "was unknown, is in", "was unknown, is out", "wasn't selected, is in",
              "wasn't selected, is unknown"}
    if needed - messages:
        problems.append(f"{path.name}: no case for {sorted(needed - messages)}")
    return len(data["cases"])


# Checks (selections-and-checks.md § Checks) -------------------------------------------------------------

CHECK_CASE = {"running": {"name", "scope", "expects", "as_of", "records", "id", "of", "records_out", "expect"},
              "verifying": {"name", "check", "records", "expect"},
              "adding up": {"name", "check", "expect"}}
MET = {IN: "yes", OUT: "no", UNKNOWN: "unknown"}
COUNTS = ("in", "out", "unknown", "met", "not_met", "met_unknown", "excepted")


def entry_type(entry, selections):
    """The type of the records a scope entry picks: its filter's, or its selection's."""
    if "filter" in entry:
        return entry["filter"]["type"]
    return selections[(entry["selection"]["type"], entry["selection"]["key"])]["type"]


def entry_results(entry, records, day, zone, selections):
    """Each record of the entry's type, by kind:key: (result, condition or None)."""
    if "filter" in entry:
        flt = entry["filter"]
        return {ref: (result, None if pos is None else flt["where"][pos])
                for ref, result, pos in evaluate_filter(flt, records, day, zone)}
    selection = selections[(entry["selection"]["type"], entry["selection"]["key"])]
    members = {m["key"] for m in selection["members"]}
    unknown = {u["key"]: u["condition"] for u in selection.get("unknown", [])}
    out = {}
    for ref in sorted(records):
        if records[ref].get("$type") != selection["type"]:
            continue
        key = ref.split(":", 1)[1]
        out[ref] = (IN, None) if key in members else (UNKNOWN, unknown[key]) if key in unknown else (OUT, None)
    return out


def judge(scope, records, day, zone, selections):
    """Each record of the scope's types, by kind:key: its row, as § Running a check writes it."""
    applies = [entry_results(e, records, day, zone, selections) for e in scope]
    expects = [[entry_results({"filter": f}, records, day, zone, selections) for f in e.get("expects", [])]
               for e in scope]
    rows = {}
    for ref in sorted({ref for results in applies for ref in results}):
        here = [(i, applies[i][ref]) for i in range(len(scope)) if ref in applies[i]]
        row = {"record": ref}
        ins = [i for i, (result, _) in here if result == IN]
        unknowns = [(i, c) for i, (result, c) in here if result == UNKNOWN]
        if ins:
            row["applies"] = IN
            judged = [(i, results[ref]) for i in ins for results in expects[i]]
            met = all_of([result for _, (result, _) in judged])
            row["met"] = MET[met]
            if met != IN:
                i, (_, condition) = next(x for x in judged if x[1][0] == met)
                row["scope"], row["reason"] = i, {"condition": condition}
        elif unknowns and "check-unknown-is-out" not in MUTATIONS:
            row["applies"] = UNKNOWN
            row["scope"], row["reason"] = unknowns[0][0], {"condition": unknowns[0][1]}
        else:
            row["applies"] = OUT
            i, (_, condition) = here[0]
            row["scope"] = i
            if condition is not None:
                row["reason"] = {"condition": condition}
        rows[ref] = row
    return rows


def outcome_of(rows, findings):
    judged = [r for r in rows if r["applies"] == IN] + list(findings)
    if any(j["met"] == "no" and ("excepted_by" not in j or "check-excepted-not-met" in MUTATIONS) for j in judged):
        return "not_met"
    if any(r["applies"] == UNKNOWN for r in rows) or any(j["met"] == "unknown" for j in judged):
        return "unknown"
    return "met"


def counts_of(rows, out):
    counts = {"in": sum(r["applies"] == IN for r in rows), "out": out,
              "unknown": sum(r["applies"] == UNKNOWN for r in rows),
              "met": sum(r.get("met") == "yes" for r in rows), "not_met": sum(r.get("met") == "no" for r in rows),
              "met_unknown": sum(r.get("met") == "unknown" for r in rows),
              "excepted": sum("excepted_by" in r for r in rows)}
    if "check-unknown-counts-met" in MUTATIONS:
        counts["met"] += counts["met_unknown"]
    return counts


def earliest(rows, findings):
    days = [read_day(j["changes_on"]) for j in list(rows) + list(findings) if "changes_on" in j]
    return min(days).isoformat() if days else None


def pin(record):
    return {"type": record["$type"], "key": record["id"], "sha256": content_hash(record)}


def run_check(case):
    """selections-and-checks.md § Running a check, without the stamped at and by; or {error} when no check is written."""
    as_of = case["as_of"]
    scope, selections = [], {}
    for given in case["scope"]:
        if "selection" in given:
            sel = given["selection"]
            selections[(sel["$type"], sel["id"])] = sel
            scope.append({"selection": pin(sel)})
        elif "named_filter" in given:
            scope.append({"filter": given["named_filter"]["filter"], "filter_from": pin(given["named_filter"])})
        else:
            scope.append({"filter": given["filter"]})
    types = [entry_type(e, selections) for e in scope]
    for flt in case["expects"]:
        if flt["type"] not in types:
            return {"error": f"no scope entry is of {flt['type']}"}
        for entry, type_ in zip(scope, types):
            if type_ == flt["type"]:
                entry.setdefault("expects", []).append(flt)
                if "check-expects-first-entry" in MUTATIONS:
                    break
    rows = judge(scope, case["records"], read_day(as_of["day"]), as_of["zone"], selections)
    listing_out = case.get("records_out", False)
    listed = [r for r in rows.values() if r["applies"] != OUT or listing_out]
    check = {"$type": "org.legiblerecords.check", "version": 1, "id": case["id"]}
    if "of" in case:
        check["of"] = pin(case["of"])
    check.update({"as_of": as_of, "scope": scope, "judged_by": {"conditions": True}, "records": listed,
                  "counts": counts_of(listed, sum(r["applies"] == OUT for r in rows.values())),
                  "outcome": outcome_of(listed, [])})
    if listing_out:
        check["records_out"] = True
    return check


def add_up_problems(check):
    """selections-and-checks.md § What must add up: the messages, in the table's order."""
    rows, findings, scope = check["records"], check.get("findings", []), check["scope"]
    listing_out = check.get("records_out") is True
    problems = []
    refs = [r["record"] for r in rows]
    if refs != sorted(refs) or len(set(refs)) != len(refs):
        problems.append("records aren't in kind:key order")
    problems += [f"{r['record']} is out, and records_out isn't set" for r in rows
                 if r["applies"] == OUT and not listing_out]
    problems += [f"{r['record']}: scope {r['scope']} is past the last entry" for r in rows
                 if r.get("scope", 0) >= len(scope) and "check-scope-bound" not in MUTATIONS]
    for i, entry in enumerate(scope):
        if "filter" in entry:
            problems += [f"scope {i}: expects {j} is a filter of {f['type']}, not {entry['filter']['type']}"
                         for j, f in enumerate(entry.get("expects", [])) if f["type"] != entry["filter"]["type"]]
    want = counts_of(rows, sum(r["applies"] == OUT for r in rows))
    for name in COUNTS:
        if name == "out" and not listing_out:
            continue
        if check["counts"][name] != want[name]:
            problems.append(f"counts.{name} is {check['counts'][name]}, the records give {want[name]}")
    outcome = outcome_of(rows, findings)
    if check["outcome"] != outcome:
        problems.append(f"outcome is {check['outcome']}, the records give {outcome}")
    first = earliest(rows, findings)
    if check.get("changes_on") != first:
        problems.append(f"changes_on is {check.get('changes_on', 'none')}, the records give {first or 'none'}")
    return problems


def verify_check(check, records):
    """selections-and-checks.md § Verifying a check: [(kind:key or None, message)]."""
    if not check["judged_by"].get("conditions"):
        raise Bad("a check judged by a program or a producer can't be verified by conditions")
    selections = {}
    for entry in check["scope"]:
        if "selection" in entry:
            ref = entry["selection"]
            found = [r for r in records.values() if r.get("$type") == ref["type"] and r.get("id") == ref["key"]]
            if not found or content_hash(found[0]) != ref["sha256"]:
                raise Bad(f"selection {ref['key']} isn't among the records as the check pinned it")
            selections[(ref["type"], ref["key"])] = found[0]
    as_of = check["as_of"]
    now = judge(check["scope"], records, read_day(as_of["day"]), as_of["zone"], selections)
    before = {r["record"]: r for r in check["records"]}
    findings, rows = [], []
    for ref in sorted(set(before) | {ref for ref, row in now.items() if row["applies"] != OUT}):
        if ref not in now:
            findings.append((ref, "no record"))
            continue
        was, row = before.get(ref, {"applies": OUT}), now[ref]
        if "excepted_by" in was and row.get("met") == "no":
            row = dict(row, excepted_by=was["excepted_by"])
        rows.append(row)
        same = was["applies"] == row["applies"] and was.get("met") == row.get("met")
        if was["applies"] != row["applies"]:
            findings.append((ref, f"was {was['applies']}, is {row['applies']}"))
        elif was.get("met") != row.get("met"):
            findings.append((ref, f"met was {was['met']}, is {row['met']}"))
        elif same and row.get("met") != "yes" and ref in before and "check-verify-condition" not in MUTATIONS \
                and was.get("reason", {}).get("condition") != row.get("reason", {}).get("condition"):
            findings.append((ref, f"at another condition: {row.get('reason', {}).get('condition')}"))
    outcome = outcome_of(rows, check.get("findings", []))
    if outcome != check["outcome"]:
        findings.append((None, f"outcome was {check['outcome']}, is {outcome}"))
    return findings


VERIFY_SHAPES = {"no record": r"no record", "was in, is out": r"was in, is out",
                "was in, is unknown": r"was in, is unknown", "was out, is in": r"was out, is in",
                "was unknown, is in": r"was unknown, is in", "met was yes, is no": r"met was yes, is no",
                "met was no, is yes": r"met was no, is yes", "met was yes, is unknown": r"met was yes, is unknown",
                "at another condition": r"at another condition: .+", "outcome was": r"outcome was \w+, is \w+",
                "can't verify a producer's": r"a check judged by .*", "selection changed": r"selection .* pinned it"}
ADD_UP_SHAPES = {"order": r"records aren't .*", "records_out": r".+ is out, and records_out isn't set",
                 "scope": r".+: scope \d+ is past the last entry", "expects": r"scope \d+: expects \d+ is .*",
                 **{f"counts.{n}": rf"counts\.{n} is .*" for n in COUNTS},
                 "outcome": r"outcome is .*", "changes_on": r"changes_on is .*"}


def check_checks(path, problems):
    from check_fixtures import load_registry
    from jsonschema import Draft202012Validator, FormatChecker
    root = path.parent.parent
    schema = json.loads((root / "schemas" / "org.legiblerecords.check" / "v1.json").read_text())
    validator = Draft202012Validator(schema, registry=load_registry(), format_checker=FormatChecker())
    data = json.loads(path.read_text())
    if not isinstance(data.get("description"), str):
        problems.append(f"{path.name}: no description")
    names, seen = set(), []
    for i, case in enumerate(data["cases"]):
        where = f"{path.name} case {i} ({case.get('name')})"
        name = case.get("name")
        if not name or name in names:
            problems.append(f"{where}: missing or duplicate name")
        names.add(name)
        kind = "running" if "scope" in case else "verifying" if "records" in case else "adding up"
        if not set(case) <= CHECK_CASE[kind] or "expect" not in case:
            problems.append(f"{where}: a {kind} case has {', '.join(sorted(CHECK_CASE[kind]))}")
            continue
        if kind == "running":
            if "error" not in case["expect"]:
                for error in validator.iter_errors({**case["expect"], "at": "2026-12-02T00:00:00Z"}):
                    problems.append(f"{where}: the expected check isn't valid: {error.message}")
                if add_up_problems(case["expect"]):
                    problems.append(f"{where}: the expected check doesn't add up: {add_up_problems(case['expect'])}")
            got = run_check(case)
            if got != case["expect"]:
                problems.append(f"{where}: expected {json.dumps(case['expect'])}, the re-check gives {json.dumps(got)}")
            continue
        for error in validator.iter_errors(case["check"]):
            problems.append(f"{where}: the check isn't valid: {error.message}")
        if kind == "verifying":
            want = case["expect"]
            want = [want["error"]] if isinstance(want, dict) else [(f.get("record"), f["message"]) for f in want]
            try:
                got = verify_check(case["check"], case["records"])
            except Bad as e:
                got = [str(e)]
            seen += [m if isinstance(m, str) else m[1] for m in want]
        else:
            want, got = case["expect"], add_up_problems(case["check"])
            seen += want
        if got != want:
            problems.append(f"{where}: expected {want}, the re-check gives {got}")
    for label, shape in {**VERIFY_SHAPES, **ADD_UP_SHAPES}.items():
        if not any(re.fullmatch(shape, m) for m in seen):
            problems.append(f"{path.name}: no case for {label}")
    return len(data["cases"])
