#!/usr/bin/env python3
"""Check generate.py's model of the referential actions against a real server.

For every scenario in scenarios.yaml this builds the two tables, inserts the
pre-conditions, runs the command, and compares what came back with what the
model predicted -- both the resulting rows and, when the command fails, the
error message and detail.

Needs a PostgreSQL with temporal foreign key actions, i.e. the valid-time
branch, and a psql that can reach it:

    PSQL='psql -h /tmp/pgfk -U claude -d postgres' ./verify.py
"""

from __future__ import annotations

import argparse
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

from generate import (Config, Scenario, command_sql, date_lit, load, simulate,
                      span_ctor)

ACTION_SQL = {
    "no-action": "NO ACTION",
    "cascade": "CASCADE",
    "set-null": "SET NULL",
    "set-default": "SET DEFAULT",
}


def setup_sql(scn: Scenario, cfg: Config) -> str:
    action = ACTION_SQL[scn.action]
    on_update = action if scn.event == "update" else "NO ACTION"
    on_delete = action if scn.event == "delete" else "NO ACTION"
    lines = [
        "BEGIN;",
        f"DROP TABLE IF EXISTS {cfg.fk_table}, {cfg.pk_table};",
        f"CREATE TABLE {cfg.pk_table} (",
        "  id int4range,",
        "  valid_at daterange,",
        f"  CONSTRAINT {cfg.pk_table}_pk"
        " PRIMARY KEY (id, valid_at WITHOUT OVERLAPS));",
        f"CREATE TABLE {cfg.fk_table} (",
        "  id int4range,",
        "  valid_at daterange,",
        f"  parent_id int4range DEFAULT '{cfg.default_key}',",
        f"  CONSTRAINT {cfg.fk_table}_pk"
        " PRIMARY KEY (id, valid_at WITHOUT OVERLAPS),",
        f"  CONSTRAINT {cfg.fk_constraint}"
        " FOREIGN KEY (parent_id, PERIOD valid_at)",
        f"    REFERENCES {cfg.pk_table} (id, PERIOD valid_at)",
        f"    ON UPDATE {on_update} ON DELETE {on_delete});",
    ]
    for r in scn.pk:
        lines.append(f"INSERT INTO {cfg.pk_table} (id, valid_at) VALUES "
                     f"('{r.key}', {span_ctor(r.span)});")
    for r in scn.fk:
        parent = "NULL" if r.key is None else f"'{r.key}'"
        lines.append(f"INSERT INTO {cfg.fk_table} (id, valid_at, parent_id) "
                     f"VALUES ('{r.row_id}', {span_ctor(r.span)}, {parent});")
    return "\n".join(lines)


def script_for(scn: Scenario, cfg: Config) -> str:
    dump = []
    for table, cols in ((cfg.pk_table, "id::text, valid_at::text"),
                        (cfg.fk_table,
                         "id::text, valid_at::text,"
                         " coalesce(parent_id::text, '(null)')")):
        dump.append(f"\\echo ---{table}---")
        # Tab-separated: none of these values can contain a tab, and unlike
        # csv it does not quote the commas inside every range literal.
        dump.append(f"COPY (SELECT {cols} FROM {table} "
                    f"ORDER BY 1, 2) TO STDOUT;")
    return "\n".join([
        setup_sql(scn, cfg),
        "\\echo ---ran---",
        command_sql(scn.cmd, cfg, scn.ambiguous),
        *dump,
        "ROLLBACK;",
        "",
    ])


def expected(scn: Scenario, cfg: Config) -> tuple[list[str], list[str]]:
    """The model's prediction, in the same shape psql prints."""
    out = simulate(scn.pk, scn.fk, scn.cmd, scn.action, cfg)
    pk = sorted(f"{r.key}\t[{date_lit(r.lo)},{date_lit(r.hi)})"
                for r in out.pk_rows)
    fk = sorted(f"{r.row_id}\t[{date_lit(r.lo)},{date_lit(r.hi)})\t"
                f"{r.key if r.key is not None else '(null)'}"
                for r in out.fk_rows)
    return pk, fk


def parse_output(text: str) -> tuple[list[str], list[str]]:
    pk: list[str] = []
    fk: list[str] = []
    bucket = None
    for line in text.splitlines():
        if line.startswith("---") and line.endswith("---"):
            name = line.strip("-")
            bucket = {"ran": None, "parent": pk, "child": fk}.get(name, bucket)
            continue
        if bucket is not None and line.strip():
            bucket.append(line)
    return sorted(pk), sorted(fk)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenarios", type=Path,
                    default=Path(__file__).resolve().parent / "scenarios.yaml")
    ap.add_argument("--psql", default=os.environ.get("PSQL", "psql"))
    ap.add_argument("--only")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    cfg, _doc, sections = load(args.scenarios, args.only)
    scenarios = [s for sec in sections for sub in sec.children
                 for ss in sub.children for s in ss.scenarios]
    psql = shlex.split(args.psql) + ["-X", "-q", "-v", "ON_ERROR_STOP=1"]

    ok = mismatched = 0
    for scn in scenarios:
        with tempfile.NamedTemporaryFile("w", suffix=".sql",
                                         delete=False) as fh:
            fh.write(script_for(scn, cfg))
            path = fh.name
        proc = subprocess.run(psql + ["-f", path], capture_output=True,
                              text=True)
        os.unlink(path)

        out = simulate(scn.pk, scn.fk, scn.cmd, scn.action, cfg)
        problems = []
        if proc.returncode != 0:
            err = [l for l in proc.stderr.splitlines()
                   if l.startswith(("psql:", "ERROR:", "DETAIL:"))]
            got_msg = next((l.split("ERROR:  ", 1)[1] for l in err
                            if "ERROR:  " in l), "")
            got_detail = next((l.split("DETAIL:  ", 1)[1] for l in err
                               if "DETAIL:  " in l), "")
            if out.error is None:
                problems.append("server raised an error, the model did not:\n"
                                + "\n".join(err))
            else:
                if got_msg != out.error[0]:
                    problems.append(f"message differs:\n  server: {got_msg}\n"
                                    f"  model:  {out.error[0]}")
                if got_detail != out.error[1]:
                    problems.append(f"detail differs:\n  server: {got_detail}\n"
                                    f"  model:  {out.error[1]}")
        else:
            if out.error is not None:
                problems.append("the model expected an error, the server "
                                f"raised none:\n  {out.error[0]}")
            else:
                want_pk, want_fk = expected(scn, cfg)
                got_pk, got_fk = parse_output(proc.stdout)
                for table, want, got in ((cfg.pk_table, want_pk, got_pk),
                                         (cfg.fk_table, want_fk, got_fk)):
                    if want != got:
                        problems.append(
                            f"{table} rows differ:\n"
                            + "\n".join(f"  server: {r}" for r in got)
                            + "\n"
                            + "\n".join(f"  model:  {r}" for r in want))
        if problems:
            mismatched += 1
            print(f"MISMATCH {scn.slug}")
            print("  " + command_sql(scn.cmd, cfg, scn.ambiguous)
                  .replace("\n", "\n  "))
            for p in problems:
                print("  " + p.replace("\n", "\n  "))
            print()
        else:
            ok += 1
            if args.verbose:
                print(f"ok {scn.slug}")

    print(f"{ok} scenario(s) match the server, {mismatched} do not")
    return 1 if mismatched else 0


if __name__ == "__main__":
    sys.exit(main())
