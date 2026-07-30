#!/usr/bin/env python3
"""Generate diagrams of temporal foreign key referential actions in PostgreSQL.

Reads scenarios.yaml, computes what each scenario's command does to both
tables, draws before/after ascii-art diagrams, converts them to PNGs with
ditaa, and writes one big markdown file with everything in it.

The referential actions are modelled after src/backend/utils/adt/ri_triggers.c
on the valid-time branch (see MODEL below); nothing is run against a real
server.

Usage:
    ./generate.py                    # everything
    ./generate.py --no-images        # skip ditaa (fast, for iterating)
    ./generate.py --only 'ON UPDATE CASCADE'
    DITAA='java -jar /path/ditaa.jar' ./generate.py
"""

from __future__ import annotations

import argparse
import os
import re
import shlex
import shutil
import subprocess
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import yaml

SCRIPT_DIR = Path(__file__).resolve().parent
DITAA_CLASS = "org.stathissideris.ascii2image.core.CommandLineConverter"


# ---------------------------------------------------------------------------
# Ranges
#
# Every valid-time bound in this project falls on a January 1st, so a range is
# just a pair of years, half-open like daterange itself: (2019, 2023) means
# [2019-01-01,2023-01-01).
# ---------------------------------------------------------------------------

Span = tuple[int, int]


def date_lit(year: int) -> str:
    return f"{year}-01-01"


def span_lit(s: Span) -> str:
    """The way Postgres would print this daterange."""
    return f"[{date_lit(s[0])},{date_lit(s[1])})"


def span_ctor(s: Span) -> str:
    return f"daterange('{date_lit(s[0])}', '{date_lit(s[1])}')"


def intersect(a: Span, b: Span) -> Span | None:
    """a * b, or None when the result is empty."""
    lo, hi = max(a[0], b[0]), min(a[1], b[1])
    return (lo, hi) if lo < hi else None


def overlaps(a: Span, b: Span) -> bool:
    return intersect(a, b) is not None


def without_portion(a: Span, b: Span) -> list[Span]:
    """a minus b: the range_minus_multi() support function.

    Taking a range out of the middle of another leaves a span on either side,
    so this returns 0, 1 or 2 spans, in order.
    """
    both = intersect(a, b)
    if both is None:
        return [a]
    out = []
    if a[0] < both[0]:
        out.append((a[0], both[0]))
    if both[1] < a[1]:
        out.append((both[1], a[1]))
    return out


def merge(spans: list[Span]) -> list[Span]:
    """range_agg(): union, with adjacent spans joined."""
    out: list[Span] = []
    for lo, hi in sorted(spans):
        if out and lo <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], hi))
        else:
            out.append((lo, hi))
    return out


def contained_by(s: Span, spans: list[Span]) -> bool:
    """s <@ range_agg(spans)."""
    return any(lo <= s[0] and s[1] <= hi for lo, hi in merge(spans))


# ---------------------------------------------------------------------------
# Rows
# ---------------------------------------------------------------------------

SAME, CHANGED, REMOVED = "same", "changed", "removed"


@dataclass
class Row:
    """A row of either table.

    `origin` is the name of the pre-command row this row descends from, so that
    a row split by FOR PORTION OF can be drawn on one line of the diagram and
    named P1a/P1b.  `kind` drives the colour: unchanged, changed, or (for the
    history a row lost) removed.
    """

    origin: str
    lo: int
    hi: int
    key: str | None  # parent.id, or child.parent_id (None means SQL NULL)
    row_id: str | None = None  # child.id; the referenced table has none
    kind: str = SAME
    name: str = ""

    @property
    def span(self) -> Span:
        return (self.lo, self.hi)

    def copy(self, **kw) -> "Row":
        d = dict(origin=self.origin, lo=self.lo, hi=self.hi, key=self.key,
                 row_id=self.row_id, kind=self.kind, name=self.name)
        d.update(kw)
        return Row(**d)

    @property
    def key_lit(self) -> str:
        return "NULL" if self.key is None else f"'{self.key}'"


def name_rows(rows: list[Row], removed: list[Row]) -> None:
    """Name surviving rows P1, or P1a/P1b/... when their origin got split."""
    groups: dict[str, list[Row]] = defaultdict(list)
    for r in rows:
        groups[r.origin].append(r)
    for origin, group in groups.items():
        group.sort(key=lambda r: r.lo)
        if len(group) == 1:
            group[0].name = origin
        else:
            for i, r in enumerate(group):
                r.name = origin + "abcdefgh"[i]
    for r in removed:
        r.name = r.origin


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


@dataclass
class Command:
    event: str  # update | delete
    target_key: str  # which referenced row: its id
    target_at: int  # ... and a year inside its valid_at
    fpo: Span | None = None
    set_key: str | None = None
    set_valid: Span | None = None


@dataclass
class Config:
    pk_table: str
    fk_table: str
    fk_constraint: str
    year_from: int
    year_to: int
    default_key: str
    cell: int = 12
    margin: int = 12

    def x(self, year: int) -> int:
        return self.margin + (year - self.year_from) * self.cell

    @property
    def width(self) -> int:
        return self.x(self.year_to) + 1


def command_sql(cmd: Command, cfg: Config, ambiguous: bool) -> str:
    """The statement the user ran, as they would have typed it."""
    where = f"WHERE id = '{cmd.target_key}'"
    if ambiguous:
        where += f" AND valid_at @> '{date_lit(cmd.target_at)}'::date"
    fpo = ""
    if cmd.fpo:
        fpo = (f"\n  FOR PORTION OF valid_at"
               f" FROM '{date_lit(cmd.fpo[0])}' TO '{date_lit(cmd.fpo[1])}'")
    if cmd.event == "update":
        sets = []
        if cmd.set_key is not None:
            sets.append(f"id = '{cmd.set_key}'")
        if cmd.set_valid is not None:
            sets.append(f"valid_at = {span_ctor(cmd.set_valid)}")
        return (f"UPDATE {cfg.pk_table}{fpo}\n"
                f"  SET {', '.join(sets)}\n"
                f"  {where};")
    return f"DELETE FROM {cfg.pk_table}{fpo}\n  {where};"


# ---------------------------------------------------------------------------
# MODEL
#
# What the referenced side's triggers do, transcribed from ri_triggers.c:
#
#   restrict_enforced_range()  the history the command reached: the old row's
#                              valid_at, trimmed by FOR PORTION OF if the
#                              statement had one.
#   kept_enforced_range()      the history the row kept *and* changed: with FOR
#                              PORTION OF that is the targeted history (the
#                              rest survives as temporal leftovers); without
#                              it, old.valid_at * new.valid_at.
#   lost_enforced_ranges()     the history the row lost: nothing with FOR
#                              PORTION OF, else old.valid_at minus
#                              new.valid_at, which is up to two spans.
#
#   NO ACTION    error if a referencing row's history inside the old row's
#                valid_at is no longer covered by rows that still have the old
#                key.
#   CASCADE      on delete: DELETE FOR PORTION OF the enforced range.
#                on update: DELETE FOR PORTION OF each lost span, then, only
#                if the scalar part of the key changed, UPDATE FOR PORTION OF
#                the kept range to the new key.
#   SET NULL /   UPDATE FOR PORTION OF ... SET fk = NULL/DEFAULT.  On an update
#   SET DEFAULT  that left the scalar key alone that targets only the lost
#                spans, because references to the kept history are still
#                valid; otherwise it targets the whole enforced range.
#                SET DEFAULT then re-runs the NO ACTION check.
# ---------------------------------------------------------------------------


@dataclass
class Outcome:
    fired: bool = True
    skip_reason: str = ""
    statements: list[str] = field(default_factory=list)
    error: tuple[str, str] | None = None  # (message, detail)
    pk_rows: list[Row] = field(default_factory=list)
    fk_rows: list[Row] = field(default_factory=list)
    pk_removed: list[Row] = field(default_factory=list)
    fk_removed: list[Row] = field(default_factory=list)


def delete_for_portion_of(rows: list[Row], key: str, target: Span,
                          removed: list[Row]) -> list[Row]:
    """DELETE FROM child FOR PORTION OF valid_at (target) WHERE parent_id = key"""
    out: list[Row] = []
    for r in rows:
        if r.key != key or not overlaps(r.span, target):
            out.append(r)
            continue
        for lo, hi in without_portion(r.span, target):
            out.append(r.copy(lo=lo, hi=hi))  # temporal leftovers
        gone = intersect(r.span, target)
        removed.append(r.copy(lo=gone[0], hi=gone[1], kind=REMOVED))
    return out


def update_for_portion_of(rows: list[Row], key: str, target: Span,
                          new_key: str | None) -> list[Row]:
    """UPDATE child FOR PORTION OF valid_at (target) SET parent_id = new_key
    WHERE parent_id = key"""
    out: list[Row] = []
    for r in rows:
        if r.key != key or not overlaps(r.span, target):
            out.append(r)
            continue
        for lo, hi in without_portion(r.span, target):
            out.append(r.copy(lo=lo, hi=hi))  # temporal leftovers
        hit = intersect(r.span, target)
        out.append(r.copy(lo=hit[0], hi=hit[1], key=new_key, kind=CHANGED))
    return out


def apply_to_referenced(pk: list[Row], cmd: Command, removed: list[Row]
                        ) -> tuple[Row, Row | None, list[Row], bool]:
    """Run the user's statement against the referenced table.

    Returns the old row, the new row (None for a delete), the resulting rows
    (including any temporal leftovers FOR PORTION OF inserted), and whether the
    statement touched the row at all.
    """
    old = next(r for r in pk
               if r.key == cmd.target_key and r.lo <= cmd.target_at < r.hi)
    others = [r for r in pk if r is not old]

    if cmd.fpo:
        hit = intersect(old.span, cmd.fpo)
        if hit is None:
            # FOR PORTION OF adds an overlaps qual, so nothing matched.
            return old, None, list(pk), False
        leftovers = [old.copy(lo=lo, hi=hi)
                     for lo, hi in without_portion(old.span, cmd.fpo)]
        if cmd.event == "delete":
            removed.append(old.copy(lo=hit[0], hi=hit[1], kind=REMOVED))
            return old, None, others + leftovers, True
        new_key = cmd.set_key if cmd.set_key is not None else old.key
        new = old.copy(lo=hit[0], hi=hit[1], key=new_key,
                       kind=CHANGED if new_key != old.key else SAME)
        return old, new, others + leftovers + [new], True

    if cmd.event == "delete":
        removed.append(old.copy(kind=REMOVED))
        return old, None, others, True

    new_key = cmd.set_key if cmd.set_key is not None else old.key
    new_span = cmd.set_valid if cmd.set_valid is not None else old.span
    for lo, hi in without_portion(old.span, new_span):
        removed.append(old.copy(lo=lo, hi=hi, kind=REMOVED))
    new = old.copy(lo=new_span[0], hi=new_span[1], key=new_key, kind=CHANGED)
    return old, new, others + [new], True


def simulate(pk: list[Row], fk: list[Row], cmd: Command, action: str,
             cfg: Config) -> Outcome:
    out = Outcome()
    pk_removed: list[Row] = []
    old, new, pk_after, matched = apply_to_referenced(pk, cmd, pk_removed)
    fk_after = [r.copy() for r in fk]

    # Would AfterTriggerSaveEvent() even queue the RI trigger?
    # RI_FKey_pk_upd_check_required() skips it when no key column changed.
    if not matched:
        out.fired = False
        out.skip_reason = ("The FOR PORTION OF target does not overlap the"
                           f" row, so no row was {cmd.event}d at all.")
    elif cmd.event == "update":
        if new.key == old.key and new.span == old.span:
            out.fired = False
            out.skip_reason = ("Neither the scalar part of the key nor"
                               " valid_at changed, so"
                               " RI_FKey_pk_upd_check_required() skips the"
                               " trigger.")

    if not out.fired:
        out.pk_rows, out.fk_rows = pk_after, fk_after
        out.pk_removed, out.fk_removed = pk_removed, []
        finish(out)
        return out

    # The history the command reached, and how the old row's duration split.
    if cmd.fpo:
        enforced = intersect(old.span, cmd.fpo)
        kept = enforced
        lost: list[Span] = []  # leftovers preserve everything else
    else:
        enforced = old.span
        if new is None:
            kept, lost = None, [old.span]
        else:
            kept = intersect(old.span, new.span)
            lost = without_portion(old.span, new.span)

    scalar_changed = new is not None and new.key != old.key

    if action == "no-action":
        out.statements.append(no_action_probe(cfg, old))
        coverage = [r.span for r in pk_after if r.key == old.key]
        for r in fk:
            if r.key != old.key or not overlaps(r.span, old.span):
                continue
            still_needed = intersect(r.span, old.span)
            if not contained_by(still_needed, coverage):
                out.error = (
                    f'update or delete on table "{cfg.pk_table}" violates'
                    f' foreign key constraint "{cfg.fk_constraint}" on table'
                    f' "{cfg.fk_table}"',
                    f"Key (id, valid_at)=({old.key}, {span_lit(old.span)}) is"
                    f' still referenced from table "{cfg.fk_table}".')
                break

    elif action == "cascade":
        if cmd.event == "delete":
            fk_removed: list[Row] = []
            fk_after = delete_for_portion_of(fk_after, old.key, enforced,
                                             fk_removed)
            out.statements.append(cascade_delete_sql(cfg, old, enforced))
            out.fk_removed = fk_removed
        else:
            fk_removed = []
            # The deletes must come first, or they would no longer match the
            # rows the update just re-keyed.
            for span in lost:
                fk_after = delete_for_portion_of(fk_after, old.key, span,
                                                 fk_removed)
                out.statements.append(cascade_delete_sql(cfg, old, span))
            out.fk_removed = fk_removed
            if scalar_changed and kept is not None:
                fk_after = update_for_portion_of(fk_after, old.key, kept,
                                                 new.key)
                out.statements.append(cascade_update_sql(cfg, old, new, kept))

    elif action in ("set-null", "set-default"):
        value = "NULL" if action == "set-null" else "DEFAULT"
        new_key = None if action == "set-null" else cfg.default_key
        if cmd.event == "update" and not scalar_changed:
            targets = lost
        else:
            targets = [enforced]
        for span in targets:
            fk_after = update_for_portion_of(fk_after, old.key, span, new_key)
            out.statements.append(set_sql(cfg, old, span, value))
        if action == "set-default":
            # tri_set() finishes by re-running the NO ACTION trigger.
            out.statements.append(no_action_probe(cfg, old))
            coverage = [r.span for r in pk_after if r.key == old.key]
            for r in fk_after:
                if r.key != old.key or not overlaps(r.span, old.span):
                    continue
                if not contained_by(intersect(r.span, old.span), coverage):
                    out.error = (
                        f'update or delete on table "{cfg.pk_table}" violates'
                        f' foreign key constraint "{cfg.fk_constraint}" on'
                        f' table "{cfg.fk_table}"',
                        f"Key (id, valid_at)=({old.key},"
                        f" {span_lit(old.span)}) is still referenced from"
                        f' table "{cfg.fk_table}".')
                    break
    else:
        raise ValueError(f"unknown action {action!r}")

    # Whatever we did to the referencing table has to satisfy the constraint
    # itself: the RI check trigger fires on every row we touched.
    if out.error is None:
        coverage_by_key: dict[str, list[Span]] = defaultdict(list)
        for r in pk_after:
            coverage_by_key[r.key].append(r.span)
        for r in fk_after:
            if r.kind != CHANGED or r.key is None:
                continue
            if not contained_by(r.span, coverage_by_key.get(r.key, [])):
                out.error = (
                    f'insert or update on table "{cfg.fk_table}" violates'
                    f' foreign key constraint "{cfg.fk_constraint}"',
                    f"Key (parent_id, valid_at)=({r.key},"
                    f" {span_lit(r.span)}) is not present in table"
                    f' "{cfg.pk_table}".')
                break

    if out.error is not None:
        # The statement, and everything its triggers did, rolls back.
        out.pk_rows = [r.copy() for r in pk]
        out.fk_rows = [r.copy() for r in fk]
        out.pk_removed, out.fk_removed = [], []
    else:
        out.pk_rows, out.fk_rows = pk_after, fk_after
        out.pk_removed = pk_removed
    finish(out)
    return out


def finish(out: Outcome) -> None:
    name_rows(out.pk_rows, out.pk_removed)
    name_rows(out.fk_rows, out.fk_removed)
    out.pk_rows.sort(key=lambda r: (r.lo, r.name))
    out.fk_rows.sort(key=lambda r: (r.lo, r.name))


# --- the statements the triggers run -----------------------------------------
#
# The real queries are prepared with parameters ($1 for the key, $n for the
# FOR PORTION OF target); values are inlined here so the diagrams read.


def no_action_probe(cfg: Config, old: Row) -> str:
    return (
        f"SELECT 1 FROM ONLY {cfg.fk_table} x\n"
        f"  WHERE '{old.key}' = x.parent_id"
        f" AND '{span_lit(old.span)}' && x.valid_at\n"
        f"    AND NOT coalesce((x.valid_at * '{span_lit(old.span)}') <@ (\n"
        f"      SELECT pg_catalog.range_agg(r) FROM (\n"
        f"        SELECT y.valid_at r FROM ONLY {cfg.pk_table} y\n"
        f"        WHERE '{old.key}' = y.id"
        f" AND '{span_lit(old.span)}' && y.valid_at\n"
        f"        FOR KEY SHARE OF y) y2), false)\n"
        f"  FOR KEY SHARE OF x;")


def cascade_delete_sql(cfg: Config, old: Row, target: Span) -> str:
    return (f"DELETE FROM ONLY {cfg.fk_table}\n"
            f"  FOR PORTION OF valid_at ('{span_lit(target)}')\n"
            f"  WHERE '{old.key}' = parent_id;")


def cascade_update_sql(cfg: Config, old: Row, new: Row, target: Span) -> str:
    return (f"UPDATE ONLY {cfg.fk_table}\n"
            f"  FOR PORTION OF valid_at ('{span_lit(target)}')\n"
            f"  SET parent_id = '{new.key}'\n"
            f"  WHERE '{old.key}' = parent_id;")


def set_sql(cfg: Config, old: Row, target: Span, value: str) -> str:
    return (f"UPDATE ONLY {cfg.fk_table}\n"
            f"  FOR PORTION OF valid_at ('{span_lit(target)}')\n"
            f"  SET parent_id = {value}\n"
            f"  WHERE '{old.key}' = parent_id;")


# ---------------------------------------------------------------------------
# Ascii art
# ---------------------------------------------------------------------------

COLOR = {SAME: "cFFF", CHANGED: "cFF9", REMOVED: "cF99"}


@dataclass
class Seg:
    lo: int
    hi: int
    label: str
    value: str
    kind: str
    order: int = 0  # which pre-command row this came from, for lane order


class Canvas:
    def __init__(self) -> None:
        self.lines: list[list[str]] = []

    def put(self, row: int, col: int, text: str) -> None:
        while len(self.lines) <= row:
            self.lines.append([])
        line = self.lines[row]
        while len(line) < col + len(text):
            line.append(" ")
        for i, ch in enumerate(text):
            line[col + i] = ch

    def blank(self, n: int = 1) -> None:
        for _ in range(n):
            self.lines.append([])

    @property
    def height(self) -> int:
        return len(self.lines)

    def render(self) -> str:
        return "\n".join("".join(l).rstrip() for l in self.lines) + "\n"


def lanes_for(segs: list[Seg]) -> list[list[Seg]]:
    """Pack segments onto as few lines as possible; they may share a wall.

    Ordering by the row a segment descends from, rather than by time, keeps a
    row on the same line in the before and after diagrams: a span the row lost
    at its start would otherwise sort ahead of an untouched row and swap the
    two lines round.
    """
    lanes: list[list[Seg]] = []
    for s in sorted(segs, key=lambda s: (s.order, s.lo, s.hi)):
        for lane in lanes:
            if all(s.lo >= t.hi or s.hi <= t.lo for t in lane):
                lane.append(s)
                break
        else:
            lanes.append([s])
    return lanes


def draw_segs(canvas: Canvas, segs: list[Seg], cfg: Config,
              label: str = "") -> None:
    for i, lane in enumerate(lanes_for(segs)):
        top = canvas.height
        if i == 0 and label:
            # In the left margin rather than on a line of its own: a heading
            # would cost two lines per table in every diagram.
            canvas.put(top + 1, 0, label)
        for s in lane:
            left, right = cfg.x(s.lo), cfg.x(s.hi)
            inner = right - left - 1
            border = "+" + "-" * (right - left - 1) + "+"
            canvas.put(top, left, border)
            canvas.put(top + 3, left, border)
            for i, text in enumerate((s.label, s.value)):
                canvas.put(top + 1 + i, left, "|")
                canvas.put(top + 1 + i, right, "|")
                canvas.put(top + 1 + i, left + 1,
                           f" {text}"[:inner].ljust(inner))
            # ditaa takes the fill colour from a tag anywhere inside the box,
            # and strips it from the text, so tuck it against the right wall.
            canvas.put(top + 1, right - 5, COLOR[s.kind])
        canvas.blank()


def draw_panel(pk: list[Seg], fk: list[Seg], cfg: Config) -> str:
    """One state of both tables, as a diagram of its own."""
    canvas = Canvas()
    for year in range(cfg.year_from, cfg.year_to + 1):
        canvas.put(0, max(0, cfg.x(year) - 2), str(year))
    canvas.blank()
    draw_segs(canvas, pk, cfg, cfg.pk_table)
    canvas.blank()
    draw_segs(canvas, fk, cfg, cfg.fk_table)
    return canvas.render()


def origin_order(row: Row) -> int:
    """P0/P1/C1 -> 0/1/1.  Rows are numbered as they appear in the scenario."""
    digits = re.sub(r"\D", "", row.origin)
    return int(digits) if digits else 0


def segs_for(rows: list[Row], removed: list[Row]) -> list[Seg]:
    return [Seg(r.lo, r.hi, r.name, r.key or "NULL", r.kind, origin_order(r))
            for r in rows] + \
           [Seg(r.lo, r.hi, r.name, "gone", REMOVED, origin_order(r))
            for r in removed]


def draw(scn: "Scenario", out: Outcome, cfg: Config) -> tuple[str, str]:
    """The before and after diagrams, which the markdown labels and captions."""
    return (draw_panel(segs_for(scn.pk, []), segs_for(scn.fk, []), cfg),
            draw_panel(segs_for(out.pk_rows, out.pk_removed),
                       segs_for(out.fk_rows, out.fk_removed), cfg))


# ---------------------------------------------------------------------------
# Reading scenarios.yaml
# ---------------------------------------------------------------------------


@dataclass
class Scenario:
    slug: str
    title: str
    note: str
    pk: list[Row]
    fk: list[Row]
    cmd: Command
    action: str
    event: str
    ambiguous: bool


def parse_span(v, what: str) -> Span:
    if not (isinstance(v, list) and len(v) == 2):
        raise ValueError(f"{what}: expected [from, to], got {v!r}")
    return (int(v[0]), int(v[1]))


def build_rows(spec: dict, cfg: Config, action: str) -> tuple[list[Row], list[Row]]:
    pk = []
    for i, r in enumerate(spec["pk"], start=1):
        lo, hi = parse_span(r["valid_at"], "pk.valid_at")
        pk.append(Row(origin=f"P{i}", lo=lo, hi=hi, key=str(r["id"])))
    fk = []
    for i, r in enumerate(spec["fk"], start=1):
        lo, hi = parse_span(r["valid_at"], "fk.valid_at")
        parent = r.get("parent_id")
        fk.append(Row(origin=f"C{i}", lo=lo, hi=hi,
                      key=None if parent is None else str(parent),
                      row_id=str(r["id"])))
    if action == "set-default":
        # SET DEFAULT needs somewhere for the default to point.  Give every
        # scenario a referenced row for it that covers the whole timeline.
        pk.insert(0, Row(origin="P0", lo=cfg.year_from, hi=cfg.year_to,
                         key=cfg.default_key))
        for i, r in enumerate(pk):
            r.origin = f"P{i}"
    for r in pk + fk:
        r.name = r.origin
    return pk, fk


def validate(scn: Scenario, cfg: Config) -> None:
    def check_bounds(rows, what):
        for r in rows:
            if not (cfg.year_from <= r.lo < r.hi <= cfg.year_to):
                raise ValueError(f"{scn.slug}: {what} {r.origin} span "
                                 f"{r.span} outside the timeline")

    check_bounds(scn.pk, "referenced row")
    check_bounds(scn.fk, "referencing row")

    for rows, what, keyed in ((scn.pk, "referenced", True),
                              (scn.fk, "referencing", False)):
        seen: dict[str, list[Span]] = defaultdict(list)
        for r in rows:
            k = r.key if keyed else r.row_id
            for other in seen[k]:
                if overlaps(r.span, other):
                    raise ValueError(f"{scn.slug}: two {what} rows with the "
                                     f"same id overlap: {other} {r.span}")
            seen[k].append(r.span)

    # The pre-state has to be a legal database, or the diagram is a lie.
    coverage: dict[str, list[Span]] = defaultdict(list)
    for r in scn.pk:
        coverage[r.key].append(r.span)
    for r in scn.fk:
        if r.key is not None and not contained_by(r.span, coverage.get(r.key, [])):
            raise ValueError(f"{scn.slug}: referencing row {r.origin} "
                             f"{span_lit(r.span)} -> {r.key} is not covered "
                             f"by the referenced table")

    if not any(r.key == scn.cmd.target_key and r.lo <= scn.cmd.target_at < r.hi
               for r in scn.pk):
        raise ValueError(f"{scn.slug}: no referenced row with id "
                         f"{scn.cmd.target_key} at {scn.cmd.target_at}")

    if scn.cmd.fpo and scn.cmd.set_valid:
        raise ValueError(f"{scn.slug}: a FOR PORTION OF update cannot SET "
                         f"valid_at (Postgres raises 'cannot update column "
                         f'"valid_at" because it is used in FOR PORTION OF\')')
    if scn.event == "update" and not (scn.cmd.set_key or scn.cmd.set_valid):
        raise ValueError(f"{scn.slug}: an update scenario must SET something")
    if scn.event == "delete" and (scn.cmd.set_key or scn.cmd.set_valid):
        raise ValueError(f"{scn.slug}: a delete scenario cannot SET anything")


def slugify(text: str, used: set[str]) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    base, n = s, 1
    while s in used:
        n += 1
        s = f"{base}-{n}"
    used.add(s)
    return s


@dataclass
class Node:
    """A section, subsection or subsubsection of the document."""
    title: str
    slug: str
    intro: str
    level: int
    children: list["Node"] = field(default_factory=list)
    scenarios: list[Scenario] = field(default_factory=list)


def load(path: Path, only: str | None) -> tuple[Config, dict, list[Node]]:
    doc = yaml.safe_load(path.read_text())
    c = doc["config"]
    cfg = Config(pk_table=c["pk_table"], fk_table=c["fk_table"],
                 fk_constraint=c["fk_constraint"],
                 year_from=c["timeline"][0], year_to=c["timeline"][1],
                 default_key=str(c["default_parent_id"]),
                 cell=c.get("cell", 12), margin=c.get("margin", 12))
    arrangements = doc["arrangements"]
    used_slugs: set[str] = set()
    sections: list[Node] = []

    for sec in doc["sections"]:
        if only and only.lower() not in sec["title"].lower():
            continue
        action, event = sec["action"], sec["event"]
        node = Node(sec["title"], slugify(sec["title"], used_slugs),
                    sec.get("intro", ""), 2)
        for sub in sec["subsections"]:
            subnode = Node(sub["title"],
                           slugify(f"{sec['title']} {sub['title']}", used_slugs),
                           sub.get("intro", ""), 3)
            defaults = sub.get("defaults", {}) or {}
            for subsub in sub["subsubsections"]:
                arr = arrangements[subsub["arrangement"]]
                ss = Node(arr["title"],
                          slugify(f"{sec['title']} {sub['title']} "
                                  f"{subsub['arrangement']}", used_slugs),
                          subsub.get("intro", arr.get("intro", "")), 4)
                for raw in subsub["scenarios"]:
                    spec = dict(defaults)
                    spec.update(raw)
                    pk, fk = build_rows(arr, cfg, action)
                    target = spec.get("target", arr["target"])
                    cmd = Command(
                        event=event,
                        target_key=str(target["id"]),
                        target_at=int(target["at"]),
                        fpo=parse_span(spec["fpo"], "fpo") if spec.get("fpo") else None,
                        set_key=None if spec.get("set_id") is None else str(spec["set_id"]),
                        set_valid=parse_span(spec["set_valid"], "set_valid")
                        if spec.get("set_valid") else None,
                    )
                    ambiguous = sum(1 for r in pk if r.key == cmd.target_key) > 1
                    scn = Scenario(
                        slug=slugify(f"{sec['title']} {sub['title']} "
                                     f"{subsub['arrangement']} {spec['title']}",
                                     used_slugs),
                        title=spec["title"], note=spec.get("note", ""),
                        pk=pk, fk=fk, cmd=cmd, action=action, event=event,
                        ambiguous=ambiguous)
                    validate(scn, cfg)
                    ss.scenarios.append(scn)
                subnode.children.append(ss)
            node.children.append(subnode)
        sections.append(node)
    return cfg, doc, sections


# ---------------------------------------------------------------------------
# ditaa
# ---------------------------------------------------------------------------


def find_ditaa(explicit: str | None) -> list[str] | None:
    if explicit:
        return shlex.split(explicit)
    if os.environ.get("DITAA"):
        return shlex.split(os.environ["DITAA"])
    for base in (SCRIPT_DIR / "vendor", Path("/usr/share/ditaa")):
        jar = base / "ditaa.jar"
        if jar.exists():
            cp = [str(jar)]
            for libs in (base / "lib", Path("/usr/share/java")):
                if libs.is_dir():
                    cp.append(str(libs / "*"))
            return ["java", "-cp", os.pathsep.join(cp), DITAA_CLASS]
    exe = shutil.which("ditaa")
    if exe:
        return [exe]
    return None


def run_ditaa(cmd: list[str], txt: Path, png: Path) -> str | None:
    proc = subprocess.run(cmd + [str(txt), str(png), "-o", "-S", "-E"],
                          capture_output=True, text=True)
    if proc.returncode != 0 or not png.exists():
        return (proc.stderr or proc.stdout).strip()
    return None


# ---------------------------------------------------------------------------
# Markdown
# ---------------------------------------------------------------------------


def rows_table(rows: list[Row], cfg: Config, is_pk: bool) -> str:
    if not rows:
        return "_(no rows)_\n"
    if is_pk:
        head = "| id | valid_at |\n|---|---|\n"
        body = "".join(f"| `{r.key}` | `{span_lit(r.span)}` |\n" for r in rows)
    else:
        head = "| id | valid_at | parent_id |\n|---|---|---|\n"
        body = "".join(
            f"| `{r.row_id}` | `{span_lit(r.span)}` | "
            f"{'NULL' if r.key is None else f'`{r.key}`'} |\n" for r in rows)
    return head + body


def scenario_md(scn: Scenario, out: Outcome, cfg: Config,
                arts: tuple[str, str], images: tuple[str | None, str | None]
                ) -> str:
    md = [f"##### {scn.title}\n"]
    if scn.note:
        md.append(scn.note.strip() + "\n")
    md.append("```sql\n" + command_sql(scn.cmd, cfg, scn.ambiguous) + "\n```\n")
    if out.error:
        after_caption = "**After** — unchanged, the statement rolled back"
    elif not out.fired:
        after_caption = "**After** — unchanged"
    else:
        after_caption = "**After**"
    for caption, image in (("**Before**", images[0]),
                           (after_caption, images[1])):
        if image:
            md.append(f"{caption}\n")
            md.append(f"![{scn.title}]({image})\n")
    if out.error:
        md.append("Result: **error**, and the whole statement rolls back.\n")
        md.append(f"```text\nERROR:  {out.error[0]}\n"
                  f"DETAIL:  {out.error[1]}\n```\n")
    elif not out.fired:
        md.append(f"Result: the referential action never runs. {out.skip_reason}\n")
    if out.statements:
        if all(s.startswith("SELECT") for s in out.statements):
            label = "The trigger checks"
        elif len(out.statements) == 1:
            label = "The trigger runs"
        else:
            label = f"The trigger runs {len(out.statements)} statements"
        md.append(f"{label}:\n")
        md.append("```sql\n" + "\n\n".join(out.statements) + "\n```\n")
    md.append("<details>\n<summary>Resulting rows</summary>\n")
    md.append(f"\n`{cfg.pk_table}`:\n\n" + rows_table(out.pk_rows, cfg, True))
    md.append(f"\n`{cfg.fk_table}`:\n\n" + rows_table(out.fk_rows, cfg, False))
    md.append("\n</details>\n")
    # Tagged `text` so a renderer that guesses at unlabelled blocks does not
    # syntax-highlight the ascii art.
    md.append("<details>\n<summary>Diagram source</summary>\n")
    for caption, art in (("Before", arts[0]), ("After", arts[1])):
        md.append(f"\n{caption}:\n\n```text\n" + art + "```\n")
    md.append("\n</details>\n")
    return "\n".join(md)


def toc(sections: list[Node]) -> str:
    out = ["## Contents\n"]
    for sec in sections:
        out.append(f"- [{sec.title}](#{sec.slug})")
        for sub in sec.children:
            out.append(f"  - [{sub.title}](#{sub.slug})")
    return "\n".join(out) + "\n"


Rendered = tuple[Outcome, tuple[str, str], tuple[str | None, str | None]]


def build_markdown(doc: dict, cfg: Config, sections: list[Node],
                   results: dict[str, Rendered]) -> str:
    md = [f"# {doc['doc']['title']}\n", doc["doc"]["intro"].strip() + "\n",
          toc(sections)]
    for sec in sections:
        md.append(f"\n<a id=\"{sec.slug}\"></a>\n\n## {sec.title}\n")
        if sec.intro:
            md.append(sec.intro.strip() + "\n")
        for sub in sec.children:
            md.append(f"\n<a id=\"{sub.slug}\"></a>\n\n### {sub.title}\n")
            if sub.intro:
                md.append(sub.intro.strip() + "\n")
            for ss in sub.children:
                md.append(f"\n#### {ss.title}\n")
                if ss.intro:
                    md.append(ss.intro.strip() + "\n")
                for scn in ss.scenarios:
                    outcome, arts, images = results[scn.slug]
                    md.append(scenario_md(scn, outcome, cfg, arts, images))
    return "\n".join(md)


# ---------------------------------------------------------------------------


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scenarios", type=Path, default=SCRIPT_DIR / "scenarios.yaml")
    ap.add_argument("--out", type=Path, default=SCRIPT_DIR / "temporal-fk-actions.md")
    ap.add_argument("--diagrams", type=Path, default=SCRIPT_DIR / "diagrams")
    ap.add_argument("--ditaa", help="command that runs ditaa (also $DITAA)")
    ap.add_argument("--no-images", action="store_true",
                    help="never run ditaa; keep whatever PNGs are there")
    ap.add_argument("--force-images", action="store_true",
                    help="re-render every PNG, not just the changed ones")
    ap.add_argument("--only", help="only sections whose title contains this")
    ap.add_argument("--jobs", type=int, default=min(8, (os.cpu_count() or 2)))
    args = ap.parse_args()

    cfg, doc, sections = load(args.scenarios, args.only)
    args.diagrams.mkdir(parents=True, exist_ok=True)

    scenarios = [s for sec in sections for sub in sec.children
                 for ss in sub.children for s in ss.scenarios]
    print(f"{len(scenarios)} scenarios in {len(sections)} sections")

    ditaa = None
    if not args.no_images:
        ditaa = find_ditaa(args.ditaa)
        if ditaa is None:
            print("warning: ditaa not found, writing ascii art only.\n"
                  "         install it (apt install ditaa) or set $DITAA.",
                  file=sys.stderr)

    results: dict[str, Rendered] = {}
    jobs: list[tuple[Path, Path]] = []
    keep: set[str] = set()
    reused = 0

    def prepare(art: str, slug: str) -> str | None:
        """Write one diagram's art, queue ditaa for it, return its image path.

        ditaa is the slow part, so art that has not changed keeps the PNG it
        already has.  Editing prose in scenarios.yaml then costs nothing.
        """
        nonlocal reused
        txt = args.diagrams / f"{slug}.txt"
        png = args.diagrams / f"{slug}.png"
        keep.update((txt.name, png.name))
        current = png.exists() and txt.exists() and txt.read_text() == art
        txt.write_text(art)
        render = ditaa is not None and (args.force_images or not current)
        if render:
            jobs.append((txt, png))
        else:
            reused += png.exists()
        return (f"{args.diagrams.name}/{png.name}"
                if render or png.exists() else None)

    for scn in scenarios:
        outcome = simulate(scn.pk, scn.fk, scn.cmd, scn.action, cfg)
        arts = draw(scn, outcome, cfg)
        images = (prepare(arts[0], f"{scn.slug}-before"),
                  prepare(arts[1], f"{scn.slug}-after"))
        results[scn.slug] = (outcome, arts, images)

    if not args.only:
        stale = [f for f in args.diagrams.iterdir()
                 if f.suffix in (".txt", ".png") and f.name not in keep]
        for f in stale:
            f.unlink()
        if stale:
            print(f"removed {len(stale)} file(s) no scenario claims")

    if reused:
        print(f"{reused} diagram(s) unchanged, reusing their PNGs")
    if jobs:
        print(f"rendering {len(jobs)} diagrams with ditaa "
              f"({args.jobs} at a time)...")
        failures = 0
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            for i, err in enumerate(
                    pool.map(lambda j: run_ditaa(ditaa, *j), jobs), start=1):
                if err:
                    failures += 1
                    print(f"  ditaa failed: {err}", file=sys.stderr)
                if i % 25 == 0:
                    print(f"  {i}/{len(jobs)}")
        if failures:
            print(f"{failures} diagram(s) failed", file=sys.stderr)

    args.out.write_text(build_markdown(doc, cfg, sections, results))
    print(f"wrote {args.out}")
    errors = sum(1 for o, _, _ in results.values() if o.error)
    quiet = sum(1 for o, _, _ in results.values() if not o.fired)
    print(f"  {errors} scenario(s) raise an error, "
          f"{quiet} never fire the trigger")
    return 0


if __name__ == "__main__":
    sys.exit(main())
