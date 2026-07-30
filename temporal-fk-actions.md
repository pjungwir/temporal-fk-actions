# Temporal foreign key referential actions in PostgreSQL

Every scenario on this page shows one command run against a temporal
foreign key: a diagram of what both tables held before it, and another of
what they hold once the constraint's referential action has done its work.

```sql
CREATE TABLE parent (
  id int4range,
  valid_at daterange,
  CONSTRAINT parent_pk PRIMARY KEY (id, valid_at WITHOUT OVERLAPS)
);

CREATE TABLE child (
  id int4range,
  valid_at daterange,
  parent_id int4range DEFAULT '[0,1)',
  CONSTRAINT child_pk PRIMARY KEY (id, valid_at WITHOUT OVERLAPS),
  CONSTRAINT child_fk FOREIGN KEY (parent_id, PERIOD valid_at)
    REFERENCES parent (id, PERIOD valid_at)
    ON UPDATE <action> ON DELETE <action>
);
```

### How to read the diagrams

Time runs left to right, one column per year, and the year labels mark
January 1st. Each box is one table row, drawn across its `valid_at`. The
name in the left margin says which table the rows beside and below it
belong to: `parent` first, then `child`.

Inside a box, the first line names the row (`P1` for a `parent` row, `C1`
for a `child` row; `P1a` and `P1b` are the two rows a split left behind).
The second line is the row's key: `parent.id` for the referenced table,
`parent_id` for the referencing table.

| Colour | Meaning |
|---|---|
| white | the row is untouched |
| yellow | the row's key or valid time changed |
| red, `gone` | that history is no longer in the table |

Boxes drawn on one line are separate rows that happen not to overlap; the
referenced table's primary key is `(id, valid_at WITHOUT OVERLAPS)`, so two
rows with the same `id` never do.

The `SET DEFAULT` scenarios start with an extra referenced row `P0` for
`parent_id`'s default of `[0,1)` to point at. Without it the action would
only trade one violation for another.

### Where the behaviour comes from

The outcomes are computed by a model of the referenced side's triggers
rather than by running each command, so that a scenario can be described
instead of scripted. The model is a transcription of `ri_triggers.c` on the
`valid-time` branch — `RI_FKey_period_cascade_del`,
`RI_FKey_period_cascade_upd`, `tri_set` and `ri_restrict` — and of the three
functions that decide which history an action applies to:

- **the enforced range** (`restrict_enforced_range`): the history the
  command reached, which is the old row's `valid_at` trimmed by the
  statement's `FOR PORTION OF` if it had one.
- **the kept range** (`kept_enforced_range`): the history the row kept and
  changed. With `FOR PORTION OF` that is the targeted history, because
  everything outside it survives as temporal leftovers; without it, it is
  `old.valid_at * new.valid_at`.
- **the lost ranges** (`lost_enforced_ranges`): the history the row lost,
  which is nothing at all with `FOR PORTION OF`, and otherwise
  `old.valid_at` minus `new.valid_at` — up to two spans, since removing a
  range from the middle of another leaves one on either side.

Each action then reduces to a `FOR PORTION OF` statement against the
referencing table; only the target bounds differ.

- `NO ACTION` runs no statement. It errors when a referencing row's history
  inside the old row's `valid_at` is no longer covered by rows that still
  carry the old key. Coverage is checked against `range_agg` of the
  surviving rows, so a row that has been split, shortened at one end, or
  replaced by a neighbour can still satisfy the reference.
- `CASCADE` on delete deletes the enforced range from the referencing rows.
  On update it deletes each lost span, and then, only if the scalar part of
  the key changed, cascades the new key over the kept range. The two
  statements target disjoint history, so their order does not matter.
- `SET NULL` and `SET DEFAULT` null out (or default out) the enforced
  range, except on an update that left the scalar key alone: there they
  touch only the lost spans, since references to the kept history are still
  valid. `SET DEFAULT` finishes by re-running the `NO ACTION` check, as it
  has always done for non-temporal foreign keys.

The statements shown under each diagram are the ones the triggers build.
The real ones are prepared with parameters (`$1` for the key, `$n` for the
`FOR PORTION OF` target) and are shown here with the values inlined.

Every scenario on this page has been replayed against a server built from
that branch and agrees with it — the resulting rows, and where a command
fails, the error message and its detail. `verify.py` does that, and is the
thing to run first if a diagram looks wrong.

Temporal `CASCADE`, `SET NULL` and `SET DEFAULT` all need `FOR PORTION OF`
to express themselves, which is why they arrived with it. Multiranges
behave exactly as the ranges here do, with one difference: a multirange
column can hold a discontiguous value, so where a range column has to leave
two rows behind, a multirange column leaves one.

## Contents

- [ON UPDATE NO ACTION](#on-update-no-action)
  - [Commands using FOR PORTION OF](#on-update-no-action-commands-using-for-portion-of)
  - [Commands not using FOR PORTION OF, changing only the id](#on-update-no-action-commands-not-using-for-portion-of-changing-only-the-id)
  - [Commands not using FOR PORTION OF, changing only valid_at](#on-update-no-action-commands-not-using-for-portion-of-changing-only-valid-at)
  - [Commands not using FOR PORTION OF, changing both the id and valid_at](#on-update-no-action-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at)
- [ON UPDATE CASCADE](#on-update-cascade)
  - [Commands using FOR PORTION OF](#on-update-cascade-commands-using-for-portion-of)
  - [Commands not using FOR PORTION OF, changing only the id](#on-update-cascade-commands-not-using-for-portion-of-changing-only-the-id)
  - [Commands not using FOR PORTION OF, changing only valid_at](#on-update-cascade-commands-not-using-for-portion-of-changing-only-valid-at)
  - [Commands not using FOR PORTION OF, changing both the id and valid_at](#on-update-cascade-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at)
- [ON UPDATE SET NULL](#on-update-set-null)
  - [Commands using FOR PORTION OF](#on-update-set-null-commands-using-for-portion-of)
  - [Commands not using FOR PORTION OF, changing only the id](#on-update-set-null-commands-not-using-for-portion-of-changing-only-the-id)
  - [Commands not using FOR PORTION OF, changing only valid_at](#on-update-set-null-commands-not-using-for-portion-of-changing-only-valid-at)
  - [Commands not using FOR PORTION OF, changing both the id and valid_at](#on-update-set-null-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at)
- [ON UPDATE SET DEFAULT](#on-update-set-default)
  - [Commands using FOR PORTION OF](#on-update-set-default-commands-using-for-portion-of)
  - [Commands not using FOR PORTION OF, changing only the id](#on-update-set-default-commands-not-using-for-portion-of-changing-only-the-id)
  - [Commands not using FOR PORTION OF, changing only valid_at](#on-update-set-default-commands-not-using-for-portion-of-changing-only-valid-at)
  - [Commands not using FOR PORTION OF, changing both the id and valid_at](#on-update-set-default-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at)
- [ON DELETE NO ACTION](#on-delete-no-action)
  - [Commands using FOR PORTION OF](#on-delete-no-action-commands-using-for-portion-of)
  - [Commands not using FOR PORTION OF](#on-delete-no-action-commands-not-using-for-portion-of)
- [ON DELETE CASCADE](#on-delete-cascade)
  - [Commands using FOR PORTION OF](#on-delete-cascade-commands-using-for-portion-of)
  - [Commands not using FOR PORTION OF](#on-delete-cascade-commands-not-using-for-portion-of)
- [ON DELETE SET NULL](#on-delete-set-null)
  - [Commands using FOR PORTION OF](#on-delete-set-null-commands-using-for-portion-of)
  - [Commands not using FOR PORTION OF](#on-delete-set-null-commands-not-using-for-portion-of)
- [ON DELETE SET DEFAULT](#on-delete-set-default)
  - [Commands using FOR PORTION OF](#on-delete-set-default-commands-using-for-portion-of)
  - [Commands not using FOR PORTION OF](#on-delete-set-default-commands-not-using-for-portion-of)


<a id="on-update-no-action"></a>

## ON UPDATE NO ACTION

`NO ACTION` changes nothing in the referencing table; it only asks
whether the update left the references satisfied, and raises an error if
it did not. For a temporal foreign key that question is narrower than it
looks. A referencing row is only checked over its overlap with the row
that changed — history beyond it is somebody else's problem — and the
check is satisfied by `range_agg` of every surviving row that still has
the old key. So a referenced row can be split, shortened, or superseded
by a neighbour and the reference can still stand.

The whole check is one query, which also looks for replacement rows,
unlike the non-temporal case where that is a separate lookup.


<a id="on-update-no-action-commands-using-for-portion-of"></a>

### Commands using FOR PORTION OF

`FOR PORTION OF` updates the targeted slice of the row and re-inserts
the rest as temporal leftovers, so the referenced row loses no history
at all: whatever the command did not target is still there, still under
the old key. The action therefore applies to the targeted history and
nothing else — the enforced range is `old.valid_at *` the target.

A `FOR PORTION OF` update cannot `SET` the range column (Postgres
raises `cannot update column "valid_at" because it is used in FOR
PORTION OF`), so these commands only set `id`.


#### The referencing row's valid time matches the referenced row's

The simplest arrangement: one referenced row, one referencing row, the
same `valid_at`.

##### The portion covers the whole referenced row

Targeting the row's entire duration leaves no leftovers, so
this behaves like a plain update that changed only the id.

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2019-01-01' TO '2023-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the whole referenced row](diagrams/on-update-no-action-commands-using-for-portion-of-exact-the-portion-covers-the-whole-referenced-row-before.png)

**After** — unchanged, the statement rolled back

![The portion covers the whole referenced row](diagrams/on-update-no-action-commands-using-for-portion-of-exact-the-portion-covers-the-whole-referenced-row-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2019-01-01,2023-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2023-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2023-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2023-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


</details>

##### The portion covers the middle of the referenced row

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2022-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the middle of the referenced row](diagrams/on-update-no-action-commands-using-for-portion-of-exact-the-portion-covers-the-middle-of-the-referenced-row-before.png)

**After** — unchanged, the statement rolled back

![The portion covers the middle of the referenced row](diagrams/on-update-no-action-commands-using-for-portion-of-exact-the-portion-covers-the-middle-of-the-referenced-row-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2019-01-01,2023-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2023-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2023-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2023-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


</details>

##### The portion covers the start of the referenced row

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2019-01-01' TO '2021-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the start of the referenced row](diagrams/on-update-no-action-commands-using-for-portion-of-exact-the-portion-covers-the-start-of-the-referenced-row-before.png)

**After** — unchanged, the statement rolled back

![The portion covers the start of the referenced row](diagrams/on-update-no-action-commands-using-for-portion-of-exact-the-portion-covers-the-start-of-the-referenced-row-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2019-01-01,2023-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2023-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2023-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2023-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


</details>

##### The portion misses the referenced row entirely

`FOR PORTION OF` adds an overlaps qualification to the scan, so
no row matches and nothing happens.

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2024-01-01' TO '2025-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion misses the referenced row entirely](diagrams/on-update-no-action-commands-using-for-portion-of-exact-the-portion-misses-the-referenced-row-entirely-before.png)

**After** — unchanged

![The portion misses the referenced row entirely](diagrams/on-update-no-action-commands-using-for-portion-of-exact-the-portion-misses-the-referenced-row-entirely-after.png)

Result: the referential action never runs. The FOR PORTION OF target does not overlap the row, so no row was updated at all.

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


</details>


#### The referencing row's valid time is inside the referenced row's

The referenced row has history to spare on both sides, so a command can
reach history nobody references.

##### The portion covers the whole referencing row

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2023-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the whole referencing row](diagrams/on-update-no-action-commands-using-for-portion-of-fk-inside-the-portion-covers-the-whole-referencing-row-before.png)

**After** — unchanged, the statement rolled back

![The portion covers the whole referencing row](diagrams/on-update-no-action-commands-using-for-portion-of-fk-inside-the-portion-covers-the-whole-referencing-row-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2018-01-01,2025-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


</details>

##### The portion covers the start of the referencing row

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2019-01-01' TO '2021-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the start of the referencing row](diagrams/on-update-no-action-commands-using-for-portion-of-fk-inside-the-portion-covers-the-start-of-the-referencing-row-before.png)

**After** — unchanged, the statement rolled back

![The portion covers the start of the referencing row](diagrams/on-update-no-action-commands-using-for-portion-of-fk-inside-the-portion-covers-the-start-of-the-referencing-row-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2018-01-01,2025-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


</details>

##### The portion misses the referencing row

The referenced row is updated, but over history nobody
references.

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2023-01-01' TO '2025-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion misses the referencing row](diagrams/on-update-no-action-commands-using-for-portion-of-fk-inside-the-portion-misses-the-referencing-row-before.png)

**After**

![The portion misses the referencing row](diagrams/on-update-no-action-commands-using-for-portion-of-fk-inside-the-portion-misses-the-referencing-row-after.png)

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2023-01-01)` |
| `[2,3)` | `[2023-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------+-----------------------+
parent      | P1a                                                  cFFF | P1b              cFF9 |
            | [1,2)                                                     | [2,3)                 |
            +-----------------------------------------------------------+-----------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


</details>


#### The referencing row starts with the referenced row and ends earlier

Only the referenced row's later history is unreferenced, which makes the
two ends behave differently.

##### The portion covers the end of the referencing row

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2022-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the end of the referencing row](diagrams/on-update-no-action-commands-using-for-portion-of-fk-leading-the-portion-covers-the-end-of-the-referencing-row-before.png)

**After** — unchanged, the statement rolled back

![The portion covers the end of the referencing row](diagrams/on-update-no-action-commands-using-for-portion-of-fk-leading-the-portion-covers-the-end-of-the-referencing-row-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2019-01-01,2024-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2024-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2024-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2024-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFFF |
                        | [1,2)                 |
                        +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFFF |
                        | [1,2)                 |
                        +-----------------------+

```


</details>


#### The referencing row starts later and ends with the referenced row

The mirror image of the previous arrangement.

##### The portion covers the start of the referencing row

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2023-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the start of the referencing row](diagrams/on-update-no-action-commands-using-for-portion-of-fk-trailing-the-portion-covers-the-start-of-the-referencing-row-before.png)

**After** — unchanged, the statement rolled back

![The portion covers the start of the referencing row](diagrams/on-update-no-action-commands-using-for-portion-of-fk-trailing-the-portion-covers-the-start-of-the-referencing-row-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2019-01-01,2024-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2024-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2024-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2024-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2022-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFFF |
                                                            | [1,2)                 |
                                                            +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFFF |
                                                            | [1,2)                 |
                                                            +-----------------------+

```


</details>


#### The referencing row spans two adjacent referenced rows

`P1` and `P2` share an `id`, so together they satisfy `C1`, and the
command only touches `P1`. This is the arrangement where a referencing
row can survive losing its half of the coverage — or fail to.

##### The portion covers the end of the first referenced row

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2021-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)' AND valid_at @> '2020-01-01'::date;
```

**Before**

![The portion covers the end of the first referenced row](diagrams/on-update-no-action-commands-using-for-portion-of-fk-spans-two-pk-the-portion-covers-the-end-of-the-first-referenced-row-before.png)

**After** — unchanged, the statement rolled back

![The portion covers the end of the first referenced row](diagrams/on-update-no-action-commands-using-for-portion-of-fk-spans-two-pk-the-portion-covers-the-end-of-the-first-referenced-row-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2019-01-01,2021-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2021-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2021-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2021-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2021-01-01)` |
| `[1,2)` | `[2021-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------+-----------------------------------+
parent                  | P1               cFFF | P2                           cFFF |
                        | [1,2)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------------------------------------------+
child                   | C1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------+-----------------------------------+
parent                  | P1               cFFF | P2                           cFFF |
                        | [1,2)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------------------------------------------+
child                   | C1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+

```


</details>


#### Two referencing rows share one referenced row

Referential actions are statements against the referencing table, not
per-row fixups, so one command can reach several referencing rows and
the gap between them.

##### The portion reaches both referencing rows and the gap

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2023-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion reaches both referencing rows and the gap](diagrams/on-update-no-action-commands-using-for-portion-of-two-fk-rows-the-portion-reaches-both-referencing-rows-and-the-gap-before.png)

**After** — unchanged, the statement rolled back

![The portion reaches both referencing rows and the gap](diagrams/on-update-no-action-commands-using-for-portion-of-two-fk-rows-the-portion-reaches-both-referencing-rows-and-the-gap-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2018-01-01,2025-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | `[1,2)` |
| `[11,12)` | `[2022-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFFF |           | C2               cFFF |
                        | [1,2)                 |           | [1,2)                 |
                        +-----------------------+           +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFFF |           | C2               cFFF |
                        | [1,2)                 |           | [1,2)                 |
                        +-----------------------+           +-----------------------+

```


</details>


<a id="on-update-no-action-commands-not-using-for-portion-of-changing-only-the-id"></a>

### Commands not using FOR PORTION OF, changing only the id

Without `FOR PORTION OF` the row keeps its whole duration but trades
its scalar key for a new one, so every referencing row that overlaps it
is affected over the whole overlap. There are no lost ranges.


#### The referencing row's valid time matches the referenced row's

The simplest arrangement: one referenced row, one referencing row, the
same `valid_at`.

##### The id changes

```sql
UPDATE parent
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The id changes](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-the-id-exact-the-id-changes-before.png)

**After** — unchanged, the statement rolled back

![The id changes](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-the-id-exact-the-id-changes-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2019-01-01,2023-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2023-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2023-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2023-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


</details>


#### The referencing row's valid time is inside the referenced row's

The referenced row has history to spare on both sides, so a command can
reach history nobody references.

##### The id changes

```sql
UPDATE parent
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The id changes](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-the-id-fk-inside-the-id-changes-before.png)

**After** — unchanged, the statement rolled back

![The id changes](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-the-id-fk-inside-the-id-changes-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2018-01-01,2025-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


</details>


#### The referencing row starts with the referenced row and ends earlier

Only the referenced row's later history is unreferenced, which makes the
two ends behave differently.

##### The id changes

```sql
UPDATE parent
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The id changes](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-the-id-fk-leading-the-id-changes-before.png)

**After** — unchanged, the statement rolled back

![The id changes](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-the-id-fk-leading-the-id-changes-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2019-01-01,2024-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2024-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2024-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2024-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFFF |
                        | [1,2)                 |
                        +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFFF |
                        | [1,2)                 |
                        +-----------------------+

```


</details>


#### The referencing row starts later and ends with the referenced row

The mirror image of the previous arrangement.

##### The id changes

```sql
UPDATE parent
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The id changes](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-the-id-fk-trailing-the-id-changes-before.png)

**After** — unchanged, the statement rolled back

![The id changes](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-the-id-fk-trailing-the-id-changes-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2019-01-01,2024-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2024-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2024-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2024-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2022-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFFF |
                                                            | [1,2)                 |
                                                            +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFFF |
                                                            | [1,2)                 |
                                                            +-----------------------+

```


</details>


#### The referencing row spans two adjacent referenced rows

`P1` and `P2` share an `id`, so together they satisfy `C1`, and the
command only touches `P1`. This is the arrangement where a referencing
row can survive losing its half of the coverage — or fail to.

##### The id changes

```sql
UPDATE parent
  SET id = '[2,3)'
  WHERE id = '[1,2)' AND valid_at @> '2020-01-01'::date;
```

**Before**

![The id changes](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-the-id-fk-spans-two-pk-the-id-changes-before.png)

**After** — unchanged, the statement rolled back

![The id changes](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-the-id-fk-spans-two-pk-the-id-changes-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2019-01-01,2021-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2021-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2021-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2021-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2021-01-01)` |
| `[1,2)` | `[2021-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------+-----------------------------------+
parent                  | P1               cFFF | P2                           cFFF |
                        | [1,2)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------------------------------------------+
child                   | C1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------+-----------------------------------+
parent                  | P1               cFFF | P2                           cFFF |
                        | [1,2)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------------------------------------------+
child                   | C1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+

```


</details>


#### Two referencing rows share one referenced row

Referential actions are statements against the referencing table, not
per-row fixups, so one command can reach several referencing rows and
the gap between them.

##### The id changes

```sql
UPDATE parent
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The id changes](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-the-id-two-fk-rows-the-id-changes-before.png)

**After** — unchanged, the statement rolled back

![The id changes](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-the-id-two-fk-rows-the-id-changes-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2018-01-01,2025-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | `[1,2)` |
| `[11,12)` | `[2022-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFFF |           | C2               cFFF |
                        | [1,2)                 |           | [1,2)                 |
                        +-----------------------+           +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFFF |           | C2               cFFF |
                        | [1,2)                 |           | [1,2)                 |
                        +-----------------------+           +-----------------------+

```


</details>


<a id="on-update-no-action-commands-not-using-for-portion-of-changing-only-valid-at"></a>

### Commands not using FOR PORTION OF, changing only valid_at

Here the scalar part of the key is untouched, so referencing rows still
agree with the referenced row wherever it kept its history. Only the
history it *lost* needs attention — and since a shortened range can
lose a span at either end, there can be two of them.

Growing the range loses nothing, so it needs no attention at all.


#### The referencing row's valid time matches the referenced row's

The simplest arrangement: one referenced row, one referencing row, the
same `valid_at`.

##### valid_at loses its start

```sql
UPDATE parent
  SET valid_at = daterange('2020-01-01', '2023-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at loses its start](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-loses-its-start-before.png)

**After** — unchanged, the statement rolled back

![valid_at loses its start](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-loses-its-start-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2019-01-01,2023-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2023-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2023-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2023-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


</details>

##### valid_at loses its end

```sql
UPDATE parent
  SET valid_at = daterange('2019-01-01', '2022-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at loses its end](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-loses-its-end-before.png)

**After** — unchanged, the statement rolled back

![valid_at loses its end](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-loses-its-end-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2019-01-01,2023-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2023-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2023-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2023-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


</details>

##### valid_at loses both ends

Two lost spans, so the action runs twice.

```sql
UPDATE parent
  SET valid_at = daterange('2020-01-01', '2022-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at loses both ends](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-loses-both-ends-before.png)

**After** — unchanged, the statement rolled back

![valid_at loses both ends](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-loses-both-ends-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2019-01-01,2023-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2023-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2023-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2023-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


</details>

##### valid_at grows

```sql
UPDATE parent
  SET valid_at = daterange('2018-01-01', '2025-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at grows](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-grows-before.png)

**After**

![valid_at grows](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-grows-after.png)

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2023-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2023-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2023-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFF9 |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


</details>

##### valid_at moves to a disjoint span

Nothing is kept, so the whole old duration is lost.

```sql
UPDATE parent
  SET valid_at = daterange('2024-01-01', '2025-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at moves to a disjoint span](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-moves-to-a-disjoint-span-before.png)

**After** — unchanged, the statement rolled back

![valid_at moves to a disjoint span](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-moves-to-a-disjoint-span-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2019-01-01,2023-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2023-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2023-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2023-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


</details>


#### The referencing row's valid time is inside the referenced row's

The referenced row has history to spare on both sides, so a command can
reach history nobody references.

##### valid_at shrinks to just cover the referencing row

```sql
UPDATE parent
  SET valid_at = daterange('2020-01-01', '2023-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at shrinks to just cover the referencing row](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-valid-at-fk-inside-valid-at-shrinks-to-just-cover-the-referencing-row-before.png)

**After**

![valid_at shrinks to just cover the referencing row](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-valid-at-fk-inside-valid-at-shrinks-to-just-cover-the-referencing-row-after.png)

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2020-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------+-----------------------------------+-----------------------+
parent      | P1               cF99 | P1                           cFF9 | P1               cF99 |
            | gone                  | [1,2)                             | gone                  |
            +-----------------------+-----------------------------------+-----------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


</details>

##### valid_at shrinks into the referencing row

```sql
UPDATE parent
  SET valid_at = daterange('2021-01-01', '2023-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at shrinks into the referencing row](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-valid-at-fk-inside-valid-at-shrinks-into-the-referencing-row-before.png)

**After** — unchanged, the statement rolled back

![valid_at shrinks into the referencing row](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-valid-at-fk-inside-valid-at-shrinks-into-the-referencing-row-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2018-01-01,2025-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


</details>


#### The referencing row starts with the referenced row and ends earlier

Only the referenced row's later history is unreferenced, which makes the
two ends behave differently.

##### valid_at loses its start

```sql
UPDATE parent
  SET valid_at = daterange('2020-01-01', '2024-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at loses its start](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-valid-at-fk-leading-valid-at-loses-its-start-before.png)

**After** — unchanged, the statement rolled back

![valid_at loses its start](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-valid-at-fk-leading-valid-at-loses-its-start-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2019-01-01,2024-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2024-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2024-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2024-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFFF |
                        | [1,2)                 |
                        +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFFF |
                        | [1,2)                 |
                        +-----------------------+

```


</details>


#### The referencing row starts later and ends with the referenced row

The mirror image of the previous arrangement.

##### valid_at loses its end

```sql
UPDATE parent
  SET valid_at = daterange('2019-01-01', '2023-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at loses its end](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-valid-at-fk-trailing-valid-at-loses-its-end-before.png)

**After** — unchanged, the statement rolled back

![valid_at loses its end](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-valid-at-fk-trailing-valid-at-loses-its-end-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2019-01-01,2024-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2024-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2024-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2024-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2022-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFFF |
                                                            | [1,2)                 |
                                                            +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFFF |
                                                            | [1,2)                 |
                                                            +-----------------------+

```


</details>


#### The referencing row spans two adjacent referenced rows

`P1` and `P2` share an `id`, so together they satisfy `C1`, and the
command only touches `P1`. This is the arrangement where a referencing
row can survive losing its half of the coverage — or fail to.

##### The first referenced row loses its end

```sql
UPDATE parent
  SET valid_at = daterange('2019-01-01', '2020-01-01')
  WHERE id = '[1,2)' AND valid_at @> '2020-01-01'::date;
```

**Before**

![The first referenced row loses its end](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-valid-at-fk-spans-two-pk-the-first-referenced-row-loses-its-end-before.png)

**After** — unchanged, the statement rolled back

![The first referenced row loses its end](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-valid-at-fk-spans-two-pk-the-first-referenced-row-loses-its-end-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2019-01-01,2021-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2021-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2021-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2021-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2021-01-01)` |
| `[1,2)` | `[2021-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------+-----------------------------------+
parent                  | P1               cFFF | P2                           cFFF |
                        | [1,2)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------------------------------------------+
child                   | C1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------+-----------------------------------+
parent                  | P1               cFFF | P2                           cFFF |
                        | [1,2)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------------------------------------------+
child                   | C1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+

```


</details>


#### Two referencing rows share one referenced row

Referential actions are statements against the referencing table, not
per-row fixups, so one command can reach several referencing rows and
the gap between them.

##### valid_at shrinks into the gap between the referencing rows

```sql
UPDATE parent
  SET valid_at = daterange('2021-01-01', '2022-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at shrinks into the gap between the referencing rows](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-valid-at-two-fk-rows-valid-at-shrinks-into-the-gap-between-the-referencing-rows-before.png)

**After** — unchanged, the statement rolled back

![valid_at shrinks into the gap between the referencing rows](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-only-valid-at-two-fk-rows-valid-at-shrinks-into-the-gap-between-the-referencing-rows-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2018-01-01,2025-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | `[1,2)` |
| `[11,12)` | `[2022-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFFF |           | C2               cFFF |
                        | [1,2)                 |           | [1,2)                 |
                        +-----------------------+           +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFFF |           | C2               cFFF |
                        | [1,2)                 |           | [1,2)                 |
                        +-----------------------+           +-----------------------+

```


</details>


<a id="on-update-no-action-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at"></a>

### Commands not using FOR PORTION OF, changing both the id and valid_at

The two halves of the old duration need opposite treatment. The history
the row lost is gone under any key, and the history it kept now carries
a different scalar key. Because the scalar key did change, both halves
get the same treatment from `SET NULL` and `SET DEFAULT`, so those can
target the old duration in one statement; `CASCADE` still has to split
the work, deleting the lost spans and cascading over the kept range.


#### The referencing row's valid time matches the referenced row's

The simplest arrangement: one referenced row, one referencing row, the
same `valid_at`.

##### The id changes and valid_at loses its end

```sql
UPDATE parent
  SET id = '[2,3)', valid_at = daterange('2019-01-01', '2022-01-01')
  WHERE id = '[1,2)';
```

**Before**

![The id changes and valid_at loses its end](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-exact-the-id-changes-and-valid-at-loses-its-end-before.png)

**After** — unchanged, the statement rolled back

![The id changes and valid_at loses its end](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-exact-the-id-changes-and-valid-at-loses-its-end-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2019-01-01,2023-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2023-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2023-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2023-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


</details>

##### The id changes and valid_at loses both ends

```sql
UPDATE parent
  SET id = '[2,3)', valid_at = daterange('2020-01-01', '2022-01-01')
  WHERE id = '[1,2)';
```

**Before**

![The id changes and valid_at loses both ends](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-exact-the-id-changes-and-valid-at-loses-both-ends-before.png)

**After** — unchanged, the statement rolled back

![The id changes and valid_at loses both ends](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-exact-the-id-changes-and-valid-at-loses-both-ends-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2019-01-01,2023-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2023-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2023-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2023-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


</details>

##### The id changes and valid_at moves to a disjoint span

```sql
UPDATE parent
  SET id = '[2,3)', valid_at = daterange('2024-01-01', '2025-01-01')
  WHERE id = '[1,2)';
```

**Before**

![The id changes and valid_at moves to a disjoint span](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-exact-the-id-changes-and-valid-at-moves-to-a-disjoint-span-before.png)

**After** — unchanged, the statement rolled back

![The id changes and valid_at moves to a disjoint span](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-exact-the-id-changes-and-valid-at-moves-to-a-disjoint-span-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2019-01-01,2023-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2023-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2023-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2023-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


</details>


#### The referencing row's valid time is inside the referenced row's

The referenced row has history to spare on both sides, so a command can
reach history nobody references.

##### The id changes and valid_at shrinks into the referencing row

```sql
UPDATE parent
  SET id = '[2,3)', valid_at = daterange('2021-01-01', '2023-01-01')
  WHERE id = '[1,2)';
```

**Before**

![The id changes and valid_at shrinks into the referencing row](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-fk-inside-the-id-changes-and-valid-at-shrinks-into-the-referencing-row-before.png)

**After** — unchanged, the statement rolled back

![The id changes and valid_at shrinks into the referencing row](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-fk-inside-the-id-changes-and-valid-at-shrinks-into-the-referencing-row-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2018-01-01,2025-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


</details>


#### The referencing row starts with the referenced row and ends earlier

Only the referenced row's later history is unreferenced, which makes the
two ends behave differently.

##### The id changes and valid_at loses its start

```sql
UPDATE parent
  SET id = '[2,3)', valid_at = daterange('2020-01-01', '2024-01-01')
  WHERE id = '[1,2)';
```

**Before**

![The id changes and valid_at loses its start](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-fk-leading-the-id-changes-and-valid-at-loses-its-start-before.png)

**After** — unchanged, the statement rolled back

![The id changes and valid_at loses its start](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-fk-leading-the-id-changes-and-valid-at-loses-its-start-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2019-01-01,2024-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2024-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2024-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2024-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFFF |
                        | [1,2)                 |
                        +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFFF |
                        | [1,2)                 |
                        +-----------------------+

```


</details>


#### The referencing row starts later and ends with the referenced row

The mirror image of the previous arrangement.

##### The id changes and valid_at loses its end

```sql
UPDATE parent
  SET id = '[2,3)', valid_at = daterange('2019-01-01', '2023-01-01')
  WHERE id = '[1,2)';
```

**Before**

![The id changes and valid_at loses its end](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-fk-trailing-the-id-changes-and-valid-at-loses-its-end-before.png)

**After** — unchanged, the statement rolled back

![The id changes and valid_at loses its end](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-fk-trailing-the-id-changes-and-valid-at-loses-its-end-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2019-01-01,2024-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2024-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2024-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2024-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2022-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFFF |
                                                            | [1,2)                 |
                                                            +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFFF |
                                                            | [1,2)                 |
                                                            +-----------------------+

```


</details>


#### The referencing row spans two adjacent referenced rows

`P1` and `P2` share an `id`, so together they satisfy `C1`, and the
command only touches `P1`. This is the arrangement where a referencing
row can survive losing its half of the coverage — or fail to.

##### The id changes and the first referenced row loses its end

```sql
UPDATE parent
  SET id = '[2,3)', valid_at = daterange('2019-01-01', '2020-01-01')
  WHERE id = '[1,2)' AND valid_at @> '2020-01-01'::date;
```

**Before**

![The id changes and the first referenced row loses its end](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-fk-spans-two-pk-the-id-changes-and-the-first-referenced-row-loses-its-end-before.png)

**After** — unchanged, the statement rolled back

![The id changes and the first referenced row loses its end](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-fk-spans-two-pk-the-id-changes-and-the-first-referenced-row-loses-its-end-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2019-01-01,2021-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2021-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2021-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2021-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2021-01-01)` |
| `[1,2)` | `[2021-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------+-----------------------------------+
parent                  | P1               cFFF | P2                           cFFF |
                        | [1,2)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------------------------------------------+
child                   | C1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------+-----------------------------------+
parent                  | P1               cFFF | P2                           cFFF |
                        | [1,2)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------------------------------------------+
child                   | C1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+

```


</details>


#### Two referencing rows share one referenced row

Referential actions are statements against the referencing table, not
per-row fixups, so one command can reach several referencing rows and
the gap between them.

##### The id changes and valid_at shrinks into the gap

```sql
UPDATE parent
  SET id = '[2,3)', valid_at = daterange('2021-01-01', '2022-01-01')
  WHERE id = '[1,2)';
```

**Before**

![The id changes and valid_at shrinks into the gap](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-two-fk-rows-the-id-changes-and-valid-at-shrinks-into-the-gap-before.png)

**After** — unchanged, the statement rolled back

![The id changes and valid_at shrinks into the gap](diagrams/on-update-no-action-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-two-fk-rows-the-id-changes-and-valid-at-shrinks-into-the-gap-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2018-01-01,2025-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | `[1,2)` |
| `[11,12)` | `[2022-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFFF |           | C2               cFFF |
                        | [1,2)                 |           | [1,2)                 |
                        +-----------------------+           +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFFF |           | C2               cFFF |
                        | [1,2)                 |           | [1,2)                 |
                        +-----------------------+           +-----------------------+

```


</details>


<a id="on-update-cascade"></a>

## ON UPDATE CASCADE

`CASCADE` has to do two different things at once on an update, because
the old duration splits in two. The history the row lost is deleted from
the referencing rows; the history it kept has the new key cascaded onto
it. The two statements target disjoint history — the lost spans and the
kept range cannot overlap — and both select on the old key, so the order
they run in does not change the result.

Cascading to the kept history is only needed when the scalar part of the
key changed: otherwise the referencing rows already agree with the
referenced row there, and the cascade would write back the same values it
found.


<a id="on-update-cascade-commands-using-for-portion-of"></a>

### Commands using FOR PORTION OF

`FOR PORTION OF` updates the targeted slice of the row and re-inserts
the rest as temporal leftovers, so the referenced row loses no history
at all: whatever the command did not target is still there, still under
the old key. The action therefore applies to the targeted history and
nothing else — the enforced range is `old.valid_at *` the target.

A `FOR PORTION OF` update cannot `SET` the range column (Postgres
raises `cannot update column "valid_at" because it is used in FOR
PORTION OF`), so these commands only set `id`.


#### The referencing row's valid time matches the referenced row's

The simplest arrangement: one referenced row, one referencing row, the
same `valid_at`.

##### The portion covers the whole referenced row

Targeting the row's entire duration leaves no leftovers, so
this behaves like a plain update that changed only the id.

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2019-01-01' TO '2023-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the whole referenced row](diagrams/on-update-cascade-commands-using-for-portion-of-exact-the-portion-covers-the-whole-referenced-row-before.png)

**After**

![The portion covers the whole referenced row](diagrams/on-update-cascade-commands-using-for-portion-of-exact-the-portion-covers-the-whole-referenced-row-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2023-01-01)')
  SET parent_id = '[2,3)'
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[2,3)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[2,3)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFF9 |
                        | [2,3)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFF9 |
                        | [2,3)                                         |
                        +-----------------------------------------------+

```


</details>

##### The portion covers the middle of the referenced row

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2022-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the middle of the referenced row](diagrams/on-update-cascade-commands-using-for-portion-of-exact-the-portion-covers-the-middle-of-the-referenced-row-before.png)

**After**

![The portion covers the middle of the referenced row](diagrams/on-update-cascade-commands-using-for-portion-of-exact-the-portion-covers-the-middle-of-the-referenced-row-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2022-01-01)')
  SET parent_id = '[2,3)'
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2020-01-01)` |
| `[2,3)` | `[2020-01-01,2022-01-01)` |
| `[1,2)` | `[2022-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | `[1,2)` |
| `[10,11)` | `[2020-01-01,2022-01-01)` | `[2,3)` |
| `[10,11)` | `[2022-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------+-----------------------+-----------+
parent                  | P1a  cFFF | P1b              cFF9 | P1c  cFFF |
                        | [1,2)     | [2,3)                 | [1,2)     |
                        +-----------+-----------------------+-----------+


                        +-----------+-----------------------+-----------+
child                   | C1a  cFFF | C1b              cFF9 | C1c  cFFF |
                        | [1,2)     | [2,3)                 | [1,2)     |
                        +-----------+-----------------------+-----------+

```


</details>

##### The portion covers the start of the referenced row

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2019-01-01' TO '2021-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the start of the referenced row](diagrams/on-update-cascade-commands-using-for-portion-of-exact-the-portion-covers-the-start-of-the-referenced-row-before.png)

**After**

![The portion covers the start of the referenced row](diagrams/on-update-cascade-commands-using-for-portion-of-exact-the-portion-covers-the-start-of-the-referenced-row-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2021-01-01)')
  SET parent_id = '[2,3)'
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[2,3)` | `[2019-01-01,2021-01-01)` |
| `[1,2)` | `[2021-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | `[2,3)` |
| `[10,11)` | `[2021-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------+-----------------------+
parent                  | P1a              cFF9 | P1b              cFFF |
                        | [2,3)                 | [1,2)                 |
                        +-----------------------+-----------------------+


                        +-----------------------+-----------------------+
child                   | C1a              cFF9 | C1b              cFFF |
                        | [2,3)                 | [1,2)                 |
                        +-----------------------+-----------------------+

```


</details>

##### The portion misses the referenced row entirely

`FOR PORTION OF` adds an overlaps qualification to the scan, so
no row matches and nothing happens.

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2024-01-01' TO '2025-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion misses the referenced row entirely](diagrams/on-update-cascade-commands-using-for-portion-of-exact-the-portion-misses-the-referenced-row-entirely-before.png)

**After** — unchanged

![The portion misses the referenced row entirely](diagrams/on-update-cascade-commands-using-for-portion-of-exact-the-portion-misses-the-referenced-row-entirely-after.png)

Result: the referential action never runs. The FOR PORTION OF target does not overlap the row, so no row was updated at all.

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


</details>


#### The referencing row's valid time is inside the referenced row's

The referenced row has history to spare on both sides, so a command can
reach history nobody references.

##### The portion covers the whole referencing row

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2023-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the whole referencing row](diagrams/on-update-cascade-commands-using-for-portion-of-fk-inside-the-portion-covers-the-whole-referencing-row-before.png)

**After**

![The portion covers the whole referencing row](diagrams/on-update-cascade-commands-using-for-portion-of-fk-inside-the-portion-covers-the-whole-referencing-row-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2023-01-01)')
  SET parent_id = '[2,3)'
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2020-01-01)` |
| `[2,3)` | `[2020-01-01,2023-01-01)` |
| `[1,2)` | `[2023-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2023-01-01)` | `[2,3)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------+-----------------------------------+-----------------------+
parent      | P1a              cFFF | P1b                          cFF9 | P1c              cFFF |
            | [1,2)                 | [2,3)                             | [1,2)                 |
            +-----------------------+-----------------------------------+-----------------------+


                                    +-----------------------------------+
child                               | C1                           cFF9 |
                                    | [2,3)                             |
                                    +-----------------------------------+

```


</details>

##### The portion covers the start of the referencing row

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2019-01-01' TO '2021-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the start of the referencing row](diagrams/on-update-cascade-commands-using-for-portion-of-fk-inside-the-portion-covers-the-start-of-the-referencing-row-before.png)

**After**

![The portion covers the start of the referencing row](diagrams/on-update-cascade-commands-using-for-portion-of-fk-inside-the-portion-covers-the-start-of-the-referencing-row-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2021-01-01)')
  SET parent_id = '[2,3)'
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2019-01-01)` |
| `[2,3)` | `[2019-01-01,2021-01-01)` |
| `[1,2)` | `[2021-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2021-01-01)` | `[2,3)` |
| `[10,11)` | `[2021-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------+-----------------------+-----------------------------------------------+
parent      | P1a  cFFF | P1b              cFF9 | P1c                                      cFFF |
            | [1,2)     | [2,3)                 | [1,2)                                         |
            +-----------+-----------------------+-----------------------------------------------+


                                    +-----------+-----------------------+
child                               | C1a  cFF9 | C1b              cFFF |
                                    | [2,3)     | [1,2)                 |
                                    +-----------+-----------------------+

```


</details>

##### The portion misses the referencing row

The referenced row is updated, but over history nobody
references.

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2023-01-01' TO '2025-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion misses the referencing row](diagrams/on-update-cascade-commands-using-for-portion-of-fk-inside-the-portion-misses-the-referencing-row-before.png)

**After**

![The portion misses the referencing row](diagrams/on-update-cascade-commands-using-for-portion-of-fk-inside-the-portion-misses-the-referencing-row-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2023-01-01,2025-01-01)')
  SET parent_id = '[2,3)'
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2023-01-01)` |
| `[2,3)` | `[2023-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------+-----------------------+
parent      | P1a                                                  cFFF | P1b              cFF9 |
            | [1,2)                                                     | [2,3)                 |
            +-----------------------------------------------------------+-----------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


</details>


#### The referencing row starts with the referenced row and ends earlier

Only the referenced row's later history is unreferenced, which makes the
two ends behave differently.

##### The portion covers the end of the referencing row

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2022-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the end of the referencing row](diagrams/on-update-cascade-commands-using-for-portion-of-fk-leading-the-portion-covers-the-end-of-the-referencing-row-before.png)

**After**

![The portion covers the end of the referencing row](diagrams/on-update-cascade-commands-using-for-portion-of-fk-leading-the-portion-covers-the-end-of-the-referencing-row-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2022-01-01)')
  SET parent_id = '[2,3)'
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2020-01-01)` |
| `[2,3)` | `[2020-01-01,2022-01-01)` |
| `[1,2)` | `[2022-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | `[1,2)` |
| `[10,11)` | `[2020-01-01,2021-01-01)` | `[2,3)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFFF |
                        | [1,2)                 |
                        +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------+-----------------------+-----------------------+
parent                  | P1a  cFFF | P1b              cFF9 | P1c              cFFF |
                        | [1,2)     | [2,3)                 | [1,2)                 |
                        +-----------+-----------------------+-----------------------+


                        +-----------+-----------+
child                   | C1a  cFFF | C1b  cFF9 |
                        | [1,2)     | [2,3)     |
                        +-----------+-----------+

```


</details>


#### The referencing row starts later and ends with the referenced row

The mirror image of the previous arrangement.

##### The portion covers the start of the referencing row

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2023-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the start of the referencing row](diagrams/on-update-cascade-commands-using-for-portion-of-fk-trailing-the-portion-covers-the-start-of-the-referencing-row-before.png)

**After**

![The portion covers the start of the referencing row](diagrams/on-update-cascade-commands-using-for-portion-of-fk-trailing-the-portion-covers-the-start-of-the-referencing-row-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2023-01-01)')
  SET parent_id = '[2,3)'
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2020-01-01)` |
| `[2,3)` | `[2020-01-01,2023-01-01)` |
| `[1,2)` | `[2023-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2022-01-01,2023-01-01)` | `[2,3)` |
| `[10,11)` | `[2023-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFFF |
                                                            | [1,2)                 |
                                                            +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------+-----------------------------------+-----------+
parent                  | P1a  cFFF | P1b                          cFF9 | P1c  cFFF |
                        | [1,2)     | [2,3)                             | [1,2)     |
                        +-----------+-----------------------------------+-----------+


                                                            +-----------+-----------+
child                                                       | C1a  cFF9 | C1b  cFFF |
                                                            | [2,3)     | [1,2)     |
                                                            +-----------+-----------+

```


</details>


#### The referencing row spans two adjacent referenced rows

`P1` and `P2` share an `id`, so together they satisfy `C1`, and the
command only touches `P1`. This is the arrangement where a referencing
row can survive losing its half of the coverage — or fail to.

##### The portion covers the end of the first referenced row

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2021-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)' AND valid_at @> '2020-01-01'::date;
```

**Before**

![The portion covers the end of the first referenced row](diagrams/on-update-cascade-commands-using-for-portion-of-fk-spans-two-pk-the-portion-covers-the-end-of-the-first-referenced-row-before.png)

**After**

![The portion covers the end of the first referenced row](diagrams/on-update-cascade-commands-using-for-portion-of-fk-spans-two-pk-the-portion-covers-the-end-of-the-first-referenced-row-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2021-01-01)')
  SET parent_id = '[2,3)'
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2020-01-01)` |
| `[2,3)` | `[2020-01-01,2021-01-01)` |
| `[1,2)` | `[2021-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | `[1,2)` |
| `[10,11)` | `[2020-01-01,2021-01-01)` | `[2,3)` |
| `[10,11)` | `[2021-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------+-----------------------------------+
parent                  | P1               cFFF | P2                           cFFF |
                        | [1,2)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------------------------------------------+
child                   | C1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------+-----------+-----------------------------------+
parent                  | P1a  cFFF | P1b  cFF9 | P2                           cFFF |
                        | [1,2)     | [2,3)     | [1,2)                             |
                        +-----------+-----------+-----------------------------------+


                        +-----------+-----------+-----------------------------------+
child                   | C1a  cFFF | C1b  cFF9 | C1c                          cFFF |
                        | [1,2)     | [2,3)     | [1,2)                             |
                        +-----------+-----------+-----------------------------------+

```


</details>


#### Two referencing rows share one referenced row

Referential actions are statements against the referencing table, not
per-row fixups, so one command can reach several referencing rows and
the gap between them.

##### The portion reaches both referencing rows and the gap

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2023-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion reaches both referencing rows and the gap](diagrams/on-update-cascade-commands-using-for-portion-of-two-fk-rows-the-portion-reaches-both-referencing-rows-and-the-gap-before.png)

**After**

![The portion reaches both referencing rows and the gap](diagrams/on-update-cascade-commands-using-for-portion-of-two-fk-rows-the-portion-reaches-both-referencing-rows-and-the-gap-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2023-01-01)')
  SET parent_id = '[2,3)'
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2020-01-01)` |
| `[2,3)` | `[2020-01-01,2023-01-01)` |
| `[1,2)` | `[2023-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | `[1,2)` |
| `[10,11)` | `[2020-01-01,2021-01-01)` | `[2,3)` |
| `[11,12)` | `[2022-01-01,2023-01-01)` | `[2,3)` |
| `[11,12)` | `[2023-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFFF |           | C2               cFFF |
                        | [1,2)                 |           | [1,2)                 |
                        +-----------------------+           +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------+-----------------------------------+-----------------------+
parent      | P1a              cFFF | P1b                          cFF9 | P1c              cFFF |
            | [1,2)                 | [2,3)                             | [1,2)                 |
            +-----------------------+-----------------------------------+-----------------------+


                        +-----------+-----------+           +-----------+-----------+
child                   | C1a  cFFF | C1b  cFF9 |           | C2a  cFF9 | C2b  cFFF |
                        | [1,2)     | [2,3)     |           | [2,3)     | [1,2)     |
                        +-----------+-----------+           +-----------+-----------+

```


</details>


<a id="on-update-cascade-commands-not-using-for-portion-of-changing-only-the-id"></a>

### Commands not using FOR PORTION OF, changing only the id

Without `FOR PORTION OF` the row keeps its whole duration but trades
its scalar key for a new one, so every referencing row that overlaps it
is affected over the whole overlap. There are no lost ranges.


#### The referencing row's valid time matches the referenced row's

The simplest arrangement: one referenced row, one referencing row, the
same `valid_at`.

##### The id changes

```sql
UPDATE parent
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The id changes](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-the-id-exact-the-id-changes-before.png)

**After**

![The id changes](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-the-id-exact-the-id-changes-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2023-01-01)')
  SET parent_id = '[2,3)'
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[2,3)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[2,3)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFF9 |
                        | [2,3)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFF9 |
                        | [2,3)                                         |
                        +-----------------------------------------------+

```


</details>


#### The referencing row's valid time is inside the referenced row's

The referenced row has history to spare on both sides, so a command can
reach history nobody references.

##### The id changes

```sql
UPDATE parent
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The id changes](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-the-id-fk-inside-the-id-changes-before.png)

**After**

![The id changes](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-the-id-fk-inside-the-id-changes-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2018-01-01,2025-01-01)')
  SET parent_id = '[2,3)'
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[2,3)` | `[2018-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2023-01-01)` | `[2,3)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFF9 |
            | [2,3)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFF9 |
                                    | [2,3)                             |
                                    +-----------------------------------+

```


</details>


#### The referencing row starts with the referenced row and ends earlier

Only the referenced row's later history is unreferenced, which makes the
two ends behave differently.

##### The id changes

```sql
UPDATE parent
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The id changes](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-the-id-fk-leading-the-id-changes-before.png)

**After**

![The id changes](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-the-id-fk-leading-the-id-changes-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2024-01-01)')
  SET parent_id = '[2,3)'
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[2,3)` | `[2019-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | `[2,3)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFFF |
                        | [1,2)                 |
                        +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFF9 |
                        | [2,3)                                                     |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFF9 |
                        | [2,3)                 |
                        +-----------------------+

```


</details>


#### The referencing row starts later and ends with the referenced row

The mirror image of the previous arrangement.

##### The id changes

```sql
UPDATE parent
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The id changes](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-the-id-fk-trailing-the-id-changes-before.png)

**After**

![The id changes](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-the-id-fk-trailing-the-id-changes-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2024-01-01)')
  SET parent_id = '[2,3)'
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[2,3)` | `[2019-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2022-01-01,2024-01-01)` | `[2,3)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFFF |
                                                            | [1,2)                 |
                                                            +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFF9 |
                        | [2,3)                                                     |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFF9 |
                                                            | [2,3)                 |
                                                            +-----------------------+

```


</details>


#### The referencing row spans two adjacent referenced rows

`P1` and `P2` share an `id`, so together they satisfy `C1`, and the
command only touches `P1`. This is the arrangement where a referencing
row can survive losing its half of the coverage — or fail to.

##### The id changes

```sql
UPDATE parent
  SET id = '[2,3)'
  WHERE id = '[1,2)' AND valid_at @> '2020-01-01'::date;
```

**Before**

![The id changes](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-the-id-fk-spans-two-pk-the-id-changes-before.png)

**After**

![The id changes](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-the-id-fk-spans-two-pk-the-id-changes-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2021-01-01)')
  SET parent_id = '[2,3)'
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[2,3)` | `[2019-01-01,2021-01-01)` |
| `[1,2)` | `[2021-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | `[2,3)` |
| `[10,11)` | `[2021-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------+-----------------------------------+
parent                  | P1               cFFF | P2                           cFFF |
                        | [1,2)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------------------------------------------+
child                   | C1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------+-----------------------------------+
parent                  | P1               cFF9 | P2                           cFFF |
                        | [2,3)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------+-----------------------------------+
child                   | C1a              cFF9 | C1b                          cFFF |
                        | [2,3)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+

```


</details>


#### Two referencing rows share one referenced row

Referential actions are statements against the referencing table, not
per-row fixups, so one command can reach several referencing rows and
the gap between them.

##### The id changes

```sql
UPDATE parent
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The id changes](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-the-id-two-fk-rows-the-id-changes-before.png)

**After**

![The id changes](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-the-id-two-fk-rows-the-id-changes-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2018-01-01,2025-01-01)')
  SET parent_id = '[2,3)'
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[2,3)` | `[2018-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | `[2,3)` |
| `[11,12)` | `[2022-01-01,2024-01-01)` | `[2,3)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFFF |           | C2               cFFF |
                        | [1,2)                 |           | [1,2)                 |
                        +-----------------------+           +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFF9 |
            | [2,3)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFF9 |           | C2               cFF9 |
                        | [2,3)                 |           | [2,3)                 |
                        +-----------------------+           +-----------------------+

```


</details>


<a id="on-update-cascade-commands-not-using-for-portion-of-changing-only-valid-at"></a>

### Commands not using FOR PORTION OF, changing only valid_at

Here the scalar part of the key is untouched, so referencing rows still
agree with the referenced row wherever it kept its history. Only the
history it *lost* needs attention — and since a shortened range can
lose a span at either end, there can be two of them.

Growing the range loses nothing, so it needs no attention at all.


#### The referencing row's valid time matches the referenced row's

The simplest arrangement: one referenced row, one referencing row, the
same `valid_at`.

##### valid_at loses its start

```sql
UPDATE parent
  SET valid_at = daterange('2020-01-01', '2023-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at loses its start](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-loses-its-start-before.png)

**After**

![valid_at loses its start](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-loses-its-start-after.png)

The trigger runs:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2020-01-01)')
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2020-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------+-----------------------------------+
parent                  | P1   cF99 | P1                           cFF9 |
                        | gone      | [1,2)                             |
                        +-----------+-----------------------------------+


                        +-----------+-----------------------------------+
child                   | C1   cF99 | C1                           cFFF |
                        | gone      | [1,2)                             |
                        +-----------+-----------------------------------+

```


</details>

##### valid_at loses its end

```sql
UPDATE parent
  SET valid_at = daterange('2019-01-01', '2022-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at loses its end](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-loses-its-end-before.png)

**After**

![valid_at loses its end](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-loses-its-end-after.png)

The trigger runs:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2022-01-01,2023-01-01)')
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2022-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2022-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------+-----------+
parent                  | P1                           cFF9 | P1   cF99 |
                        | [1,2)                             | gone      |
                        +-----------------------------------+-----------+


                        +-----------------------------------+-----------+
child                   | C1                           cFFF | C1   cF99 |
                        | [1,2)                             | gone      |
                        +-----------------------------------+-----------+

```


</details>

##### valid_at loses both ends

Two lost spans, so the action runs twice.

```sql
UPDATE parent
  SET valid_at = daterange('2020-01-01', '2022-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at loses both ends](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-loses-both-ends-before.png)

**After**

![valid_at loses both ends](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-loses-both-ends-after.png)

The trigger runs 2 statements:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2020-01-01)')
  WHERE '[1,2)' = parent_id;

DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2022-01-01,2023-01-01)')
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2020-01-01,2022-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2022-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------+-----------------------+-----------+
parent                  | P1   cF99 | P1               cFF9 | P1   cF99 |
                        | gone      | [1,2)                 | gone      |
                        +-----------+-----------------------+-----------+


                        +-----------+-----------------------+-----------+
child                   | C1   cF99 | C1               cFFF | C1   cF99 |
                        | gone      | [1,2)                 | gone      |
                        +-----------+-----------------------+-----------+

```


</details>

##### valid_at grows

```sql
UPDATE parent
  SET valid_at = daterange('2018-01-01', '2025-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at grows](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-grows-before.png)

**After**

![valid_at grows](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-grows-after.png)

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFF9 |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


</details>

##### valid_at moves to a disjoint span

Nothing is kept, so the whole old duration is lost.

```sql
UPDATE parent
  SET valid_at = daterange('2024-01-01', '2025-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at moves to a disjoint span](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-moves-to-a-disjoint-span-before.png)

**After**

![valid_at moves to a disjoint span](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-moves-to-a-disjoint-span-after.png)

The trigger runs:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2023-01-01)')
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2024-01-01,2025-01-01)` |


`child`:

_(no rows)_


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+           +-----------+
parent                  | P1                                       cF99 |           | P1   cFF9 |
                        | gone                                          |           | [1,2)     |
                        +-----------------------------------------------+           +-----------+


                        +-----------------------------------------------+
child                   | C1                                       cF99 |
                        | gone                                          |
                        +-----------------------------------------------+

```


</details>


#### The referencing row's valid time is inside the referenced row's

The referenced row has history to spare on both sides, so a command can
reach history nobody references.

##### valid_at shrinks to just cover the referencing row

```sql
UPDATE parent
  SET valid_at = daterange('2020-01-01', '2023-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at shrinks to just cover the referencing row](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-valid-at-fk-inside-valid-at-shrinks-to-just-cover-the-referencing-row-before.png)

**After**

![valid_at shrinks to just cover the referencing row](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-valid-at-fk-inside-valid-at-shrinks-to-just-cover-the-referencing-row-after.png)

The trigger runs 2 statements:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2018-01-01,2020-01-01)')
  WHERE '[1,2)' = parent_id;

DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2023-01-01,2025-01-01)')
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2020-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------+-----------------------------------+-----------------------+
parent      | P1               cF99 | P1                           cFF9 | P1               cF99 |
            | gone                  | [1,2)                             | gone                  |
            +-----------------------+-----------------------------------+-----------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


</details>

##### valid_at shrinks into the referencing row

```sql
UPDATE parent
  SET valid_at = daterange('2021-01-01', '2023-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at shrinks into the referencing row](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-valid-at-fk-inside-valid-at-shrinks-into-the-referencing-row-before.png)

**After**

![valid_at shrinks into the referencing row](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-valid-at-fk-inside-valid-at-shrinks-into-the-referencing-row-after.png)

The trigger runs 2 statements:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2018-01-01,2021-01-01)')
  WHERE '[1,2)' = parent_id;

DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2023-01-01,2025-01-01)')
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2021-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2021-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------+-----------------------+-----------------------+
parent      | P1                           cF99 | P1               cFF9 | P1               cF99 |
            | gone                              | [1,2)                 | gone                  |
            +-----------------------------------+-----------------------+-----------------------+


                                    +-----------+-----------------------+
child                               | C1   cF99 | C1               cFFF |
                                    | gone      | [1,2)                 |
                                    +-----------+-----------------------+

```


</details>


#### The referencing row starts with the referenced row and ends earlier

Only the referenced row's later history is unreferenced, which makes the
two ends behave differently.

##### valid_at loses its start

```sql
UPDATE parent
  SET valid_at = daterange('2020-01-01', '2024-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at loses its start](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-valid-at-fk-leading-valid-at-loses-its-start-before.png)

**After**

![valid_at loses its start](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-valid-at-fk-leading-valid-at-loses-its-start-after.png)

The trigger runs:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2020-01-01)')
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2020-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2021-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFFF |
                        | [1,2)                 |
                        +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------+-----------------------------------------------+
parent                  | P1   cF99 | P1                                       cFF9 |
                        | gone      | [1,2)                                         |
                        +-----------+-----------------------------------------------+


                        +-----------+-----------+
child                   | C1   cF99 | C1   cFFF |
                        | gone      | [1,2)     |
                        +-----------+-----------+

```


</details>


#### The referencing row starts later and ends with the referenced row

The mirror image of the previous arrangement.

##### valid_at loses its end

```sql
UPDATE parent
  SET valid_at = daterange('2019-01-01', '2023-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at loses its end](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-valid-at-fk-trailing-valid-at-loses-its-end-before.png)

**After**

![valid_at loses its end](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-valid-at-fk-trailing-valid-at-loses-its-end-after.png)

The trigger runs:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2023-01-01,2024-01-01)')
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2022-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFFF |
                                                            | [1,2)                 |
                                                            +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+-----------+
parent                  | P1                                       cFF9 | P1   cF99 |
                        | [1,2)                                         | gone      |
                        +-----------------------------------------------+-----------+


                                                            +-----------+-----------+
child                                                       | C1   cFFF | C1   cF99 |
                                                            | [1,2)     | gone      |
                                                            +-----------+-----------+

```


</details>


#### The referencing row spans two adjacent referenced rows

`P1` and `P2` share an `id`, so together they satisfy `C1`, and the
command only touches `P1`. This is the arrangement where a referencing
row can survive losing its half of the coverage — or fail to.

##### The first referenced row loses its end

```sql
UPDATE parent
  SET valid_at = daterange('2019-01-01', '2020-01-01')
  WHERE id = '[1,2)' AND valid_at @> '2020-01-01'::date;
```

**Before**

![The first referenced row loses its end](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-valid-at-fk-spans-two-pk-the-first-referenced-row-loses-its-end-before.png)

**After**

![The first referenced row loses its end](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-valid-at-fk-spans-two-pk-the-first-referenced-row-loses-its-end-after.png)

The trigger runs:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2021-01-01)')
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2020-01-01)` |
| `[1,2)` | `[2021-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | `[1,2)` |
| `[10,11)` | `[2021-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------+-----------------------------------+
parent                  | P1               cFFF | P2                           cFFF |
                        | [1,2)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------------------------------------------+
child                   | C1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------+-----------+-----------------------------------+
parent                  | P1   cFF9 | P1   cF99 | P2                           cFFF |
                        | [1,2)     | gone      | [1,2)                             |
                        +-----------+-----------+-----------------------------------+


                        +-----------+-----------+-----------------------------------+
child                   | C1a  cFFF | C1   cF99 | C1b                          cFFF |
                        | [1,2)     | gone      | [1,2)                             |
                        +-----------+-----------+-----------------------------------+

```


</details>


#### Two referencing rows share one referenced row

Referential actions are statements against the referencing table, not
per-row fixups, so one command can reach several referencing rows and
the gap between them.

##### valid_at shrinks into the gap between the referencing rows

```sql
UPDATE parent
  SET valid_at = daterange('2021-01-01', '2022-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at shrinks into the gap between the referencing rows](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-valid-at-two-fk-rows-valid-at-shrinks-into-the-gap-between-the-referencing-rows-before.png)

**After**

![valid_at shrinks into the gap between the referencing rows](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-only-valid-at-two-fk-rows-valid-at-shrinks-into-the-gap-between-the-referencing-rows-after.png)

The trigger runs 2 statements:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2018-01-01,2021-01-01)')
  WHERE '[1,2)' = parent_id;

DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2022-01-01,2025-01-01)')
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2021-01-01,2022-01-01)` |


`child`:

_(no rows)_


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFFF |           | C2               cFFF |
                        | [1,2)                 |           | [1,2)                 |
                        +-----------------------+           +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------+-----------+-----------------------------------+
parent      | P1                           cF99 | P1   cFF9 | P1                           cF99 |
            | gone                              | [1,2)     | gone                              |
            +-----------------------------------+-----------+-----------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cF99 |           | C2               cF99 |
                        | gone                  |           | gone                  |
                        +-----------------------+           +-----------------------+

```


</details>


<a id="on-update-cascade-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at"></a>

### Commands not using FOR PORTION OF, changing both the id and valid_at

The two halves of the old duration need opposite treatment. The history
the row lost is gone under any key, and the history it kept now carries
a different scalar key. Because the scalar key did change, both halves
get the same treatment from `SET NULL` and `SET DEFAULT`, so those can
target the old duration in one statement; `CASCADE` still has to split
the work, deleting the lost spans and cascading over the kept range.


#### The referencing row's valid time matches the referenced row's

The simplest arrangement: one referenced row, one referencing row, the
same `valid_at`.

##### The id changes and valid_at loses its end

```sql
UPDATE parent
  SET id = '[2,3)', valid_at = daterange('2019-01-01', '2022-01-01')
  WHERE id = '[1,2)';
```

**Before**

![The id changes and valid_at loses its end](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-exact-the-id-changes-and-valid-at-loses-its-end-before.png)

**After**

![The id changes and valid_at loses its end](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-exact-the-id-changes-and-valid-at-loses-its-end-after.png)

The trigger runs 2 statements:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2022-01-01,2023-01-01)')
  WHERE '[1,2)' = parent_id;

UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2022-01-01)')
  SET parent_id = '[2,3)'
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[2,3)` | `[2019-01-01,2022-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2022-01-01)` | `[2,3)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------+-----------+
parent                  | P1                           cFF9 | P1   cF99 |
                        | [2,3)                             | gone      |
                        +-----------------------------------+-----------+


                        +-----------------------------------+-----------+
child                   | C1                           cFF9 | C1   cF99 |
                        | [2,3)                             | gone      |
                        +-----------------------------------+-----------+

```


</details>

##### The id changes and valid_at loses both ends

```sql
UPDATE parent
  SET id = '[2,3)', valid_at = daterange('2020-01-01', '2022-01-01')
  WHERE id = '[1,2)';
```

**Before**

![The id changes and valid_at loses both ends](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-exact-the-id-changes-and-valid-at-loses-both-ends-before.png)

**After**

![The id changes and valid_at loses both ends](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-exact-the-id-changes-and-valid-at-loses-both-ends-after.png)

The trigger runs 3 statements:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2020-01-01)')
  WHERE '[1,2)' = parent_id;

DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2022-01-01,2023-01-01)')
  WHERE '[1,2)' = parent_id;

UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2022-01-01)')
  SET parent_id = '[2,3)'
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[2,3)` | `[2020-01-01,2022-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2022-01-01)` | `[2,3)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------+-----------------------+-----------+
parent                  | P1   cF99 | P1               cFF9 | P1   cF99 |
                        | gone      | [2,3)                 | gone      |
                        +-----------+-----------------------+-----------+


                        +-----------+-----------------------+-----------+
child                   | C1   cF99 | C1               cFF9 | C1   cF99 |
                        | gone      | [2,3)                 | gone      |
                        +-----------+-----------------------+-----------+

```


</details>

##### The id changes and valid_at moves to a disjoint span

```sql
UPDATE parent
  SET id = '[2,3)', valid_at = daterange('2024-01-01', '2025-01-01')
  WHERE id = '[1,2)';
```

**Before**

![The id changes and valid_at moves to a disjoint span](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-exact-the-id-changes-and-valid-at-moves-to-a-disjoint-span-before.png)

**After**

![The id changes and valid_at moves to a disjoint span](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-exact-the-id-changes-and-valid-at-moves-to-a-disjoint-span-after.png)

The trigger runs:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2023-01-01)')
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[2,3)` | `[2024-01-01,2025-01-01)` |


`child`:

_(no rows)_


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+           +-----------+
parent                  | P1                                       cF99 |           | P1   cFF9 |
                        | gone                                          |           | [2,3)     |
                        +-----------------------------------------------+           +-----------+


                        +-----------------------------------------------+
child                   | C1                                       cF99 |
                        | gone                                          |
                        +-----------------------------------------------+

```


</details>


#### The referencing row's valid time is inside the referenced row's

The referenced row has history to spare on both sides, so a command can
reach history nobody references.

##### The id changes and valid_at shrinks into the referencing row

```sql
UPDATE parent
  SET id = '[2,3)', valid_at = daterange('2021-01-01', '2023-01-01')
  WHERE id = '[1,2)';
```

**Before**

![The id changes and valid_at shrinks into the referencing row](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-fk-inside-the-id-changes-and-valid-at-shrinks-into-the-referencing-row-before.png)

**After**

![The id changes and valid_at shrinks into the referencing row](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-fk-inside-the-id-changes-and-valid-at-shrinks-into-the-referencing-row-after.png)

The trigger runs 3 statements:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2018-01-01,2021-01-01)')
  WHERE '[1,2)' = parent_id;

DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2023-01-01,2025-01-01)')
  WHERE '[1,2)' = parent_id;

UPDATE ONLY child
  FOR PORTION OF valid_at ('[2021-01-01,2023-01-01)')
  SET parent_id = '[2,3)'
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[2,3)` | `[2021-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2021-01-01,2023-01-01)` | `[2,3)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------+-----------------------+-----------------------+
parent      | P1                           cF99 | P1               cFF9 | P1               cF99 |
            | gone                              | [2,3)                 | gone                  |
            +-----------------------------------+-----------------------+-----------------------+


                                    +-----------+-----------------------+
child                               | C1   cF99 | C1               cFF9 |
                                    | gone      | [2,3)                 |
                                    +-----------+-----------------------+

```


</details>


#### The referencing row starts with the referenced row and ends earlier

Only the referenced row's later history is unreferenced, which makes the
two ends behave differently.

##### The id changes and valid_at loses its start

```sql
UPDATE parent
  SET id = '[2,3)', valid_at = daterange('2020-01-01', '2024-01-01')
  WHERE id = '[1,2)';
```

**Before**

![The id changes and valid_at loses its start](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-fk-leading-the-id-changes-and-valid-at-loses-its-start-before.png)

**After**

![The id changes and valid_at loses its start](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-fk-leading-the-id-changes-and-valid-at-loses-its-start-after.png)

The trigger runs 2 statements:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2020-01-01)')
  WHERE '[1,2)' = parent_id;

UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2024-01-01)')
  SET parent_id = '[2,3)'
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[2,3)` | `[2020-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2021-01-01)` | `[2,3)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFFF |
                        | [1,2)                 |
                        +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------+-----------------------------------------------+
parent                  | P1   cF99 | P1                                       cFF9 |
                        | gone      | [2,3)                                         |
                        +-----------+-----------------------------------------------+


                        +-----------+-----------+
child                   | C1   cF99 | C1   cFF9 |
                        | gone      | [2,3)     |
                        +-----------+-----------+

```


</details>


#### The referencing row starts later and ends with the referenced row

The mirror image of the previous arrangement.

##### The id changes and valid_at loses its end

```sql
UPDATE parent
  SET id = '[2,3)', valid_at = daterange('2019-01-01', '2023-01-01')
  WHERE id = '[1,2)';
```

**Before**

![The id changes and valid_at loses its end](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-fk-trailing-the-id-changes-and-valid-at-loses-its-end-before.png)

**After**

![The id changes and valid_at loses its end](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-fk-trailing-the-id-changes-and-valid-at-loses-its-end-after.png)

The trigger runs 2 statements:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2023-01-01,2024-01-01)')
  WHERE '[1,2)' = parent_id;

UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2023-01-01)')
  SET parent_id = '[2,3)'
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[2,3)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2022-01-01,2023-01-01)` | `[2,3)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFFF |
                                                            | [1,2)                 |
                                                            +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+-----------+
parent                  | P1                                       cFF9 | P1   cF99 |
                        | [2,3)                                         | gone      |
                        +-----------------------------------------------+-----------+


                                                            +-----------+-----------+
child                                                       | C1   cFF9 | C1   cF99 |
                                                            | [2,3)     | gone      |
                                                            +-----------+-----------+

```


</details>


#### The referencing row spans two adjacent referenced rows

`P1` and `P2` share an `id`, so together they satisfy `C1`, and the
command only touches `P1`. This is the arrangement where a referencing
row can survive losing its half of the coverage — or fail to.

##### The id changes and the first referenced row loses its end

```sql
UPDATE parent
  SET id = '[2,3)', valid_at = daterange('2019-01-01', '2020-01-01')
  WHERE id = '[1,2)' AND valid_at @> '2020-01-01'::date;
```

**Before**

![The id changes and the first referenced row loses its end](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-fk-spans-two-pk-the-id-changes-and-the-first-referenced-row-loses-its-end-before.png)

**After**

![The id changes and the first referenced row loses its end](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-fk-spans-two-pk-the-id-changes-and-the-first-referenced-row-loses-its-end-after.png)

The trigger runs 2 statements:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2021-01-01)')
  WHERE '[1,2)' = parent_id;

UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2020-01-01)')
  SET parent_id = '[2,3)'
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[2,3)` | `[2019-01-01,2020-01-01)` |
| `[1,2)` | `[2021-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | `[2,3)` |
| `[10,11)` | `[2021-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------+-----------------------------------+
parent                  | P1               cFFF | P2                           cFFF |
                        | [1,2)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------------------------------------------+
child                   | C1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------+-----------+-----------------------------------+
parent                  | P1   cFF9 | P1   cF99 | P2                           cFFF |
                        | [2,3)     | gone      | [1,2)                             |
                        +-----------+-----------+-----------------------------------+


                        +-----------+-----------+-----------------------------------+
child                   | C1a  cFF9 | C1   cF99 | C1b                          cFFF |
                        | [2,3)     | gone      | [1,2)                             |
                        +-----------+-----------+-----------------------------------+

```


</details>


#### Two referencing rows share one referenced row

Referential actions are statements against the referencing table, not
per-row fixups, so one command can reach several referencing rows and
the gap between them.

##### The id changes and valid_at shrinks into the gap

```sql
UPDATE parent
  SET id = '[2,3)', valid_at = daterange('2021-01-01', '2022-01-01')
  WHERE id = '[1,2)';
```

**Before**

![The id changes and valid_at shrinks into the gap](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-two-fk-rows-the-id-changes-and-valid-at-shrinks-into-the-gap-before.png)

**After**

![The id changes and valid_at shrinks into the gap](diagrams/on-update-cascade-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-two-fk-rows-the-id-changes-and-valid-at-shrinks-into-the-gap-after.png)

The trigger runs 3 statements:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2018-01-01,2021-01-01)')
  WHERE '[1,2)' = parent_id;

DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2022-01-01,2025-01-01)')
  WHERE '[1,2)' = parent_id;

UPDATE ONLY child
  FOR PORTION OF valid_at ('[2021-01-01,2022-01-01)')
  SET parent_id = '[2,3)'
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[2,3)` | `[2021-01-01,2022-01-01)` |


`child`:

_(no rows)_


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFFF |           | C2               cFFF |
                        | [1,2)                 |           | [1,2)                 |
                        +-----------------------+           +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------+-----------+-----------------------------------+
parent      | P1                           cF99 | P1   cFF9 | P1                           cF99 |
            | gone                              | [2,3)     | gone                              |
            +-----------------------------------+-----------+-----------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cF99 |           | C2               cF99 |
                        | gone                  |           | gone                  |
                        +-----------------------+           +-----------------------+

```


</details>


<a id="on-update-set-null"></a>

## ON UPDATE SET NULL

`SET NULL` nulls `parent_id` over the history the reference can no longer
stand on. When the scalar part of the key changed that is the whole
enforced range; when it did not, it is only the lost spans, because
references to the kept history are still valid and nulling them would
discard a live reference.

A null `parent_id` satisfies the constraint under `MATCH SIMPLE`, so
nulling never needs a follow-up check.


<a id="on-update-set-null-commands-using-for-portion-of"></a>

### Commands using FOR PORTION OF

`FOR PORTION OF` updates the targeted slice of the row and re-inserts
the rest as temporal leftovers, so the referenced row loses no history
at all: whatever the command did not target is still there, still under
the old key. The action therefore applies to the targeted history and
nothing else — the enforced range is `old.valid_at *` the target.

A `FOR PORTION OF` update cannot `SET` the range column (Postgres
raises `cannot update column "valid_at" because it is used in FOR
PORTION OF`), so these commands only set `id`.


#### The referencing row's valid time matches the referenced row's

The simplest arrangement: one referenced row, one referencing row, the
same `valid_at`.

##### The portion covers the whole referenced row

Targeting the row's entire duration leaves no leftovers, so
this behaves like a plain update that changed only the id.

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2019-01-01' TO '2023-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the whole referenced row](diagrams/on-update-set-null-commands-using-for-portion-of-exact-the-portion-covers-the-whole-referenced-row-before.png)

**After**

![The portion covers the whole referenced row](diagrams/on-update-set-null-commands-using-for-portion-of-exact-the-portion-covers-the-whole-referenced-row-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2023-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[2,3)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | NULL |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFF9 |
                        | [2,3)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFF9 |
                        | NULL                                          |
                        +-----------------------------------------------+

```


</details>

##### The portion covers the middle of the referenced row

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2022-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the middle of the referenced row](diagrams/on-update-set-null-commands-using-for-portion-of-exact-the-portion-covers-the-middle-of-the-referenced-row-before.png)

**After**

![The portion covers the middle of the referenced row](diagrams/on-update-set-null-commands-using-for-portion-of-exact-the-portion-covers-the-middle-of-the-referenced-row-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2022-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2020-01-01)` |
| `[2,3)` | `[2020-01-01,2022-01-01)` |
| `[1,2)` | `[2022-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | `[1,2)` |
| `[10,11)` | `[2020-01-01,2022-01-01)` | NULL |
| `[10,11)` | `[2022-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------+-----------------------+-----------+
parent                  | P1a  cFFF | P1b              cFF9 | P1c  cFFF |
                        | [1,2)     | [2,3)                 | [1,2)     |
                        +-----------+-----------------------+-----------+


                        +-----------+-----------------------+-----------+
child                   | C1a  cFFF | C1b              cFF9 | C1c  cFFF |
                        | [1,2)     | NULL                  | [1,2)     |
                        +-----------+-----------------------+-----------+

```


</details>

##### The portion covers the start of the referenced row

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2019-01-01' TO '2021-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the start of the referenced row](diagrams/on-update-set-null-commands-using-for-portion-of-exact-the-portion-covers-the-start-of-the-referenced-row-before.png)

**After**

![The portion covers the start of the referenced row](diagrams/on-update-set-null-commands-using-for-portion-of-exact-the-portion-covers-the-start-of-the-referenced-row-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2021-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[2,3)` | `[2019-01-01,2021-01-01)` |
| `[1,2)` | `[2021-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | NULL |
| `[10,11)` | `[2021-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------+-----------------------+
parent                  | P1a              cFF9 | P1b              cFFF |
                        | [2,3)                 | [1,2)                 |
                        +-----------------------+-----------------------+


                        +-----------------------+-----------------------+
child                   | C1a              cFF9 | C1b              cFFF |
                        | NULL                  | [1,2)                 |
                        +-----------------------+-----------------------+

```


</details>

##### The portion misses the referenced row entirely

`FOR PORTION OF` adds an overlaps qualification to the scan, so
no row matches and nothing happens.

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2024-01-01' TO '2025-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion misses the referenced row entirely](diagrams/on-update-set-null-commands-using-for-portion-of-exact-the-portion-misses-the-referenced-row-entirely-before.png)

**After** — unchanged

![The portion misses the referenced row entirely](diagrams/on-update-set-null-commands-using-for-portion-of-exact-the-portion-misses-the-referenced-row-entirely-after.png)

Result: the referential action never runs. The FOR PORTION OF target does not overlap the row, so no row was updated at all.

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


</details>


#### The referencing row's valid time is inside the referenced row's

The referenced row has history to spare on both sides, so a command can
reach history nobody references.

##### The portion covers the whole referencing row

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2023-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the whole referencing row](diagrams/on-update-set-null-commands-using-for-portion-of-fk-inside-the-portion-covers-the-whole-referencing-row-before.png)

**After**

![The portion covers the whole referencing row](diagrams/on-update-set-null-commands-using-for-portion-of-fk-inside-the-portion-covers-the-whole-referencing-row-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2023-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2020-01-01)` |
| `[2,3)` | `[2020-01-01,2023-01-01)` |
| `[1,2)` | `[2023-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2023-01-01)` | NULL |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------+-----------------------------------+-----------------------+
parent      | P1a              cFFF | P1b                          cFF9 | P1c              cFFF |
            | [1,2)                 | [2,3)                             | [1,2)                 |
            +-----------------------+-----------------------------------+-----------------------+


                                    +-----------------------------------+
child                               | C1                           cFF9 |
                                    | NULL                              |
                                    +-----------------------------------+

```


</details>

##### The portion covers the start of the referencing row

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2019-01-01' TO '2021-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the start of the referencing row](diagrams/on-update-set-null-commands-using-for-portion-of-fk-inside-the-portion-covers-the-start-of-the-referencing-row-before.png)

**After**

![The portion covers the start of the referencing row](diagrams/on-update-set-null-commands-using-for-portion-of-fk-inside-the-portion-covers-the-start-of-the-referencing-row-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2021-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2019-01-01)` |
| `[2,3)` | `[2019-01-01,2021-01-01)` |
| `[1,2)` | `[2021-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2021-01-01)` | NULL |
| `[10,11)` | `[2021-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------+-----------------------+-----------------------------------------------+
parent      | P1a  cFFF | P1b              cFF9 | P1c                                      cFFF |
            | [1,2)     | [2,3)                 | [1,2)                                         |
            +-----------+-----------------------+-----------------------------------------------+


                                    +-----------+-----------------------+
child                               | C1a  cFF9 | C1b              cFFF |
                                    | NULL      | [1,2)                 |
                                    +-----------+-----------------------+

```


</details>

##### The portion misses the referencing row

The referenced row is updated, but over history nobody
references.

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2023-01-01' TO '2025-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion misses the referencing row](diagrams/on-update-set-null-commands-using-for-portion-of-fk-inside-the-portion-misses-the-referencing-row-before.png)

**After**

![The portion misses the referencing row](diagrams/on-update-set-null-commands-using-for-portion-of-fk-inside-the-portion-misses-the-referencing-row-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2023-01-01,2025-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2023-01-01)` |
| `[2,3)` | `[2023-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------+-----------------------+
parent      | P1a                                                  cFFF | P1b              cFF9 |
            | [1,2)                                                     | [2,3)                 |
            +-----------------------------------------------------------+-----------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


</details>


#### The referencing row starts with the referenced row and ends earlier

Only the referenced row's later history is unreferenced, which makes the
two ends behave differently.

##### The portion covers the end of the referencing row

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2022-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the end of the referencing row](diagrams/on-update-set-null-commands-using-for-portion-of-fk-leading-the-portion-covers-the-end-of-the-referencing-row-before.png)

**After**

![The portion covers the end of the referencing row](diagrams/on-update-set-null-commands-using-for-portion-of-fk-leading-the-portion-covers-the-end-of-the-referencing-row-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2022-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2020-01-01)` |
| `[2,3)` | `[2020-01-01,2022-01-01)` |
| `[1,2)` | `[2022-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | `[1,2)` |
| `[10,11)` | `[2020-01-01,2021-01-01)` | NULL |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFFF |
                        | [1,2)                 |
                        +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------+-----------------------+-----------------------+
parent                  | P1a  cFFF | P1b              cFF9 | P1c              cFFF |
                        | [1,2)     | [2,3)                 | [1,2)                 |
                        +-----------+-----------------------+-----------------------+


                        +-----------+-----------+
child                   | C1a  cFFF | C1b  cFF9 |
                        | [1,2)     | NULL      |
                        +-----------+-----------+

```


</details>


#### The referencing row starts later and ends with the referenced row

The mirror image of the previous arrangement.

##### The portion covers the start of the referencing row

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2023-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the start of the referencing row](diagrams/on-update-set-null-commands-using-for-portion-of-fk-trailing-the-portion-covers-the-start-of-the-referencing-row-before.png)

**After**

![The portion covers the start of the referencing row](diagrams/on-update-set-null-commands-using-for-portion-of-fk-trailing-the-portion-covers-the-start-of-the-referencing-row-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2023-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2020-01-01)` |
| `[2,3)` | `[2020-01-01,2023-01-01)` |
| `[1,2)` | `[2023-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2022-01-01,2023-01-01)` | NULL |
| `[10,11)` | `[2023-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFFF |
                                                            | [1,2)                 |
                                                            +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------+-----------------------------------+-----------+
parent                  | P1a  cFFF | P1b                          cFF9 | P1c  cFFF |
                        | [1,2)     | [2,3)                             | [1,2)     |
                        +-----------+-----------------------------------+-----------+


                                                            +-----------+-----------+
child                                                       | C1a  cFF9 | C1b  cFFF |
                                                            | NULL      | [1,2)     |
                                                            +-----------+-----------+

```


</details>


#### The referencing row spans two adjacent referenced rows

`P1` and `P2` share an `id`, so together they satisfy `C1`, and the
command only touches `P1`. This is the arrangement where a referencing
row can survive losing its half of the coverage — or fail to.

##### The portion covers the end of the first referenced row

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2021-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)' AND valid_at @> '2020-01-01'::date;
```

**Before**

![The portion covers the end of the first referenced row](diagrams/on-update-set-null-commands-using-for-portion-of-fk-spans-two-pk-the-portion-covers-the-end-of-the-first-referenced-row-before.png)

**After**

![The portion covers the end of the first referenced row](diagrams/on-update-set-null-commands-using-for-portion-of-fk-spans-two-pk-the-portion-covers-the-end-of-the-first-referenced-row-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2021-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2020-01-01)` |
| `[2,3)` | `[2020-01-01,2021-01-01)` |
| `[1,2)` | `[2021-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | `[1,2)` |
| `[10,11)` | `[2020-01-01,2021-01-01)` | NULL |
| `[10,11)` | `[2021-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------+-----------------------------------+
parent                  | P1               cFFF | P2                           cFFF |
                        | [1,2)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------------------------------------------+
child                   | C1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------+-----------+-----------------------------------+
parent                  | P1a  cFFF | P1b  cFF9 | P2                           cFFF |
                        | [1,2)     | [2,3)     | [1,2)                             |
                        +-----------+-----------+-----------------------------------+


                        +-----------+-----------+-----------------------------------+
child                   | C1a  cFFF | C1b  cFF9 | C1c                          cFFF |
                        | [1,2)     | NULL      | [1,2)                             |
                        +-----------+-----------+-----------------------------------+

```


</details>


#### Two referencing rows share one referenced row

Referential actions are statements against the referencing table, not
per-row fixups, so one command can reach several referencing rows and
the gap between them.

##### The portion reaches both referencing rows and the gap

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2023-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion reaches both referencing rows and the gap](diagrams/on-update-set-null-commands-using-for-portion-of-two-fk-rows-the-portion-reaches-both-referencing-rows-and-the-gap-before.png)

**After**

![The portion reaches both referencing rows and the gap](diagrams/on-update-set-null-commands-using-for-portion-of-two-fk-rows-the-portion-reaches-both-referencing-rows-and-the-gap-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2023-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2020-01-01)` |
| `[2,3)` | `[2020-01-01,2023-01-01)` |
| `[1,2)` | `[2023-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | `[1,2)` |
| `[10,11)` | `[2020-01-01,2021-01-01)` | NULL |
| `[11,12)` | `[2022-01-01,2023-01-01)` | NULL |
| `[11,12)` | `[2023-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFFF |           | C2               cFFF |
                        | [1,2)                 |           | [1,2)                 |
                        +-----------------------+           +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------+-----------------------------------+-----------------------+
parent      | P1a              cFFF | P1b                          cFF9 | P1c              cFFF |
            | [1,2)                 | [2,3)                             | [1,2)                 |
            +-----------------------+-----------------------------------+-----------------------+


                        +-----------+-----------+           +-----------+-----------+
child                   | C1a  cFFF | C1b  cFF9 |           | C2a  cFF9 | C2b  cFFF |
                        | [1,2)     | NULL      |           | NULL      | [1,2)     |
                        +-----------+-----------+           +-----------+-----------+

```


</details>


<a id="on-update-set-null-commands-not-using-for-portion-of-changing-only-the-id"></a>

### Commands not using FOR PORTION OF, changing only the id

Without `FOR PORTION OF` the row keeps its whole duration but trades
its scalar key for a new one, so every referencing row that overlaps it
is affected over the whole overlap. There are no lost ranges.


#### The referencing row's valid time matches the referenced row's

The simplest arrangement: one referenced row, one referencing row, the
same `valid_at`.

##### The id changes

```sql
UPDATE parent
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The id changes](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-the-id-exact-the-id-changes-before.png)

**After**

![The id changes](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-the-id-exact-the-id-changes-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2023-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[2,3)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | NULL |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFF9 |
                        | [2,3)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFF9 |
                        | NULL                                          |
                        +-----------------------------------------------+

```


</details>


#### The referencing row's valid time is inside the referenced row's

The referenced row has history to spare on both sides, so a command can
reach history nobody references.

##### The id changes

```sql
UPDATE parent
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The id changes](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-the-id-fk-inside-the-id-changes-before.png)

**After**

![The id changes](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-the-id-fk-inside-the-id-changes-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2018-01-01,2025-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[2,3)` | `[2018-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2023-01-01)` | NULL |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFF9 |
            | [2,3)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFF9 |
                                    | NULL                              |
                                    +-----------------------------------+

```


</details>


#### The referencing row starts with the referenced row and ends earlier

Only the referenced row's later history is unreferenced, which makes the
two ends behave differently.

##### The id changes

```sql
UPDATE parent
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The id changes](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-the-id-fk-leading-the-id-changes-before.png)

**After**

![The id changes](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-the-id-fk-leading-the-id-changes-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2024-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[2,3)` | `[2019-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | NULL |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFFF |
                        | [1,2)                 |
                        +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFF9 |
                        | [2,3)                                                     |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFF9 |
                        | NULL                  |
                        +-----------------------+

```


</details>


#### The referencing row starts later and ends with the referenced row

The mirror image of the previous arrangement.

##### The id changes

```sql
UPDATE parent
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The id changes](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-the-id-fk-trailing-the-id-changes-before.png)

**After**

![The id changes](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-the-id-fk-trailing-the-id-changes-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2024-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[2,3)` | `[2019-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2022-01-01,2024-01-01)` | NULL |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFFF |
                                                            | [1,2)                 |
                                                            +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFF9 |
                        | [2,3)                                                     |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFF9 |
                                                            | NULL                  |
                                                            +-----------------------+

```


</details>


#### The referencing row spans two adjacent referenced rows

`P1` and `P2` share an `id`, so together they satisfy `C1`, and the
command only touches `P1`. This is the arrangement where a referencing
row can survive losing its half of the coverage — or fail to.

##### The id changes

```sql
UPDATE parent
  SET id = '[2,3)'
  WHERE id = '[1,2)' AND valid_at @> '2020-01-01'::date;
```

**Before**

![The id changes](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-the-id-fk-spans-two-pk-the-id-changes-before.png)

**After**

![The id changes](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-the-id-fk-spans-two-pk-the-id-changes-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2021-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[2,3)` | `[2019-01-01,2021-01-01)` |
| `[1,2)` | `[2021-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | NULL |
| `[10,11)` | `[2021-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------+-----------------------------------+
parent                  | P1               cFFF | P2                           cFFF |
                        | [1,2)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------------------------------------------+
child                   | C1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------+-----------------------------------+
parent                  | P1               cFF9 | P2                           cFFF |
                        | [2,3)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------+-----------------------------------+
child                   | C1a              cFF9 | C1b                          cFFF |
                        | NULL                  | [1,2)                             |
                        +-----------------------+-----------------------------------+

```


</details>


#### Two referencing rows share one referenced row

Referential actions are statements against the referencing table, not
per-row fixups, so one command can reach several referencing rows and
the gap between them.

##### The id changes

```sql
UPDATE parent
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The id changes](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-the-id-two-fk-rows-the-id-changes-before.png)

**After**

![The id changes](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-the-id-two-fk-rows-the-id-changes-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2018-01-01,2025-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[2,3)` | `[2018-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | NULL |
| `[11,12)` | `[2022-01-01,2024-01-01)` | NULL |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFFF |           | C2               cFFF |
                        | [1,2)                 |           | [1,2)                 |
                        +-----------------------+           +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFF9 |
            | [2,3)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFF9 |           | C2               cFF9 |
                        | NULL                  |           | NULL                  |
                        +-----------------------+           +-----------------------+

```


</details>


<a id="on-update-set-null-commands-not-using-for-portion-of-changing-only-valid-at"></a>

### Commands not using FOR PORTION OF, changing only valid_at

Here the scalar part of the key is untouched, so referencing rows still
agree with the referenced row wherever it kept its history. Only the
history it *lost* needs attention — and since a shortened range can
lose a span at either end, there can be two of them.

Growing the range loses nothing, so it needs no attention at all.


#### The referencing row's valid time matches the referenced row's

The simplest arrangement: one referenced row, one referencing row, the
same `valid_at`.

##### valid_at loses its start

```sql
UPDATE parent
  SET valid_at = daterange('2020-01-01', '2023-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at loses its start](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-loses-its-start-before.png)

**After**

![valid_at loses its start](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-loses-its-start-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2020-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2020-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | NULL |
| `[10,11)` | `[2020-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------+-----------------------------------+
parent                  | P1   cF99 | P1                           cFF9 |
                        | gone      | [1,2)                             |
                        +-----------+-----------------------------------+


                        +-----------+-----------------------------------+
child                   | C1a  cFF9 | C1b                          cFFF |
                        | NULL      | [1,2)                             |
                        +-----------+-----------------------------------+

```


</details>

##### valid_at loses its end

```sql
UPDATE parent
  SET valid_at = daterange('2019-01-01', '2022-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at loses its end](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-loses-its-end-before.png)

**After**

![valid_at loses its end](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-loses-its-end-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2022-01-01,2023-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2022-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2022-01-01)` | `[1,2)` |
| `[10,11)` | `[2022-01-01,2023-01-01)` | NULL |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------+-----------+
parent                  | P1                           cFF9 | P1   cF99 |
                        | [1,2)                             | gone      |
                        +-----------------------------------+-----------+


                        +-----------------------------------+-----------+
child                   | C1a                          cFFF | C1b  cFF9 |
                        | [1,2)                             | NULL      |
                        +-----------------------------------+-----------+

```


</details>

##### valid_at loses both ends

Two lost spans, so the action runs twice.

```sql
UPDATE parent
  SET valid_at = daterange('2020-01-01', '2022-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at loses both ends](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-loses-both-ends-before.png)

**After**

![valid_at loses both ends](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-loses-both-ends-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2020-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;

UPDATE ONLY child
  FOR PORTION OF valid_at ('[2022-01-01,2023-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2020-01-01,2022-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | NULL |
| `[10,11)` | `[2020-01-01,2022-01-01)` | `[1,2)` |
| `[10,11)` | `[2022-01-01,2023-01-01)` | NULL |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------+-----------------------+-----------+
parent                  | P1   cF99 | P1               cFF9 | P1   cF99 |
                        | gone      | [1,2)                 | gone      |
                        +-----------+-----------------------+-----------+


                        +-----------+-----------------------+-----------+
child                   | C1a  cFF9 | C1b              cFFF | C1c  cFF9 |
                        | NULL      | [1,2)                 | NULL      |
                        +-----------+-----------------------+-----------+

```


</details>

##### valid_at grows

```sql
UPDATE parent
  SET valid_at = daterange('2018-01-01', '2025-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at grows](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-grows-before.png)

**After**

![valid_at grows](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-grows-after.png)

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFF9 |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


</details>

##### valid_at moves to a disjoint span

Nothing is kept, so the whole old duration is lost.

```sql
UPDATE parent
  SET valid_at = daterange('2024-01-01', '2025-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at moves to a disjoint span](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-moves-to-a-disjoint-span-before.png)

**After**

![valid_at moves to a disjoint span](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-moves-to-a-disjoint-span-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2023-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2024-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | NULL |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+           +-----------+
parent                  | P1                                       cF99 |           | P1   cFF9 |
                        | gone                                          |           | [1,2)     |
                        +-----------------------------------------------+           +-----------+


                        +-----------------------------------------------+
child                   | C1                                       cFF9 |
                        | NULL                                          |
                        +-----------------------------------------------+

```


</details>


#### The referencing row's valid time is inside the referenced row's

The referenced row has history to spare on both sides, so a command can
reach history nobody references.

##### valid_at shrinks to just cover the referencing row

```sql
UPDATE parent
  SET valid_at = daterange('2020-01-01', '2023-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at shrinks to just cover the referencing row](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-valid-at-fk-inside-valid-at-shrinks-to-just-cover-the-referencing-row-before.png)

**After**

![valid_at shrinks to just cover the referencing row](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-valid-at-fk-inside-valid-at-shrinks-to-just-cover-the-referencing-row-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2018-01-01,2020-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;

UPDATE ONLY child
  FOR PORTION OF valid_at ('[2023-01-01,2025-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2020-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------+-----------------------------------+-----------------------+
parent      | P1               cF99 | P1                           cFF9 | P1               cF99 |
            | gone                  | [1,2)                             | gone                  |
            +-----------------------+-----------------------------------+-----------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


</details>

##### valid_at shrinks into the referencing row

```sql
UPDATE parent
  SET valid_at = daterange('2021-01-01', '2023-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at shrinks into the referencing row](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-valid-at-fk-inside-valid-at-shrinks-into-the-referencing-row-before.png)

**After**

![valid_at shrinks into the referencing row](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-valid-at-fk-inside-valid-at-shrinks-into-the-referencing-row-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2018-01-01,2021-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;

UPDATE ONLY child
  FOR PORTION OF valid_at ('[2023-01-01,2025-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2021-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2021-01-01)` | NULL |
| `[10,11)` | `[2021-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------+-----------------------+-----------------------+
parent      | P1                           cF99 | P1               cFF9 | P1               cF99 |
            | gone                              | [1,2)                 | gone                  |
            +-----------------------------------+-----------------------+-----------------------+


                                    +-----------+-----------------------+
child                               | C1a  cFF9 | C1b              cFFF |
                                    | NULL      | [1,2)                 |
                                    +-----------+-----------------------+

```


</details>


#### The referencing row starts with the referenced row and ends earlier

Only the referenced row's later history is unreferenced, which makes the
two ends behave differently.

##### valid_at loses its start

```sql
UPDATE parent
  SET valid_at = daterange('2020-01-01', '2024-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at loses its start](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-valid-at-fk-leading-valid-at-loses-its-start-before.png)

**After**

![valid_at loses its start](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-valid-at-fk-leading-valid-at-loses-its-start-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2020-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2020-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | NULL |
| `[10,11)` | `[2020-01-01,2021-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFFF |
                        | [1,2)                 |
                        +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------+-----------------------------------------------+
parent                  | P1   cF99 | P1                                       cFF9 |
                        | gone      | [1,2)                                         |
                        +-----------+-----------------------------------------------+


                        +-----------+-----------+
child                   | C1a  cFF9 | C1b  cFFF |
                        | NULL      | [1,2)     |
                        +-----------+-----------+

```


</details>


#### The referencing row starts later and ends with the referenced row

The mirror image of the previous arrangement.

##### valid_at loses its end

```sql
UPDATE parent
  SET valid_at = daterange('2019-01-01', '2023-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at loses its end](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-valid-at-fk-trailing-valid-at-loses-its-end-before.png)

**After**

![valid_at loses its end](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-valid-at-fk-trailing-valid-at-loses-its-end-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2023-01-01,2024-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2022-01-01,2023-01-01)` | `[1,2)` |
| `[10,11)` | `[2023-01-01,2024-01-01)` | NULL |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFFF |
                                                            | [1,2)                 |
                                                            +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+-----------+
parent                  | P1                                       cFF9 | P1   cF99 |
                        | [1,2)                                         | gone      |
                        +-----------------------------------------------+-----------+


                                                            +-----------+-----------+
child                                                       | C1a  cFFF | C1b  cFF9 |
                                                            | [1,2)     | NULL      |
                                                            +-----------+-----------+

```


</details>


#### The referencing row spans two adjacent referenced rows

`P1` and `P2` share an `id`, so together they satisfy `C1`, and the
command only touches `P1`. This is the arrangement where a referencing
row can survive losing its half of the coverage — or fail to.

##### The first referenced row loses its end

```sql
UPDATE parent
  SET valid_at = daterange('2019-01-01', '2020-01-01')
  WHERE id = '[1,2)' AND valid_at @> '2020-01-01'::date;
```

**Before**

![The first referenced row loses its end](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-valid-at-fk-spans-two-pk-the-first-referenced-row-loses-its-end-before.png)

**After**

![The first referenced row loses its end](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-valid-at-fk-spans-two-pk-the-first-referenced-row-loses-its-end-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2021-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2020-01-01)` |
| `[1,2)` | `[2021-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | `[1,2)` |
| `[10,11)` | `[2020-01-01,2021-01-01)` | NULL |
| `[10,11)` | `[2021-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------+-----------------------------------+
parent                  | P1               cFFF | P2                           cFFF |
                        | [1,2)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------------------------------------------+
child                   | C1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------+-----------+-----------------------------------+
parent                  | P1   cFF9 | P1   cF99 | P2                           cFFF |
                        | [1,2)     | gone      | [1,2)                             |
                        +-----------+-----------+-----------------------------------+


                        +-----------+-----------+-----------------------------------+
child                   | C1a  cFFF | C1b  cFF9 | C1c                          cFFF |
                        | [1,2)     | NULL      | [1,2)                             |
                        +-----------+-----------+-----------------------------------+

```


</details>


#### Two referencing rows share one referenced row

Referential actions are statements against the referencing table, not
per-row fixups, so one command can reach several referencing rows and
the gap between them.

##### valid_at shrinks into the gap between the referencing rows

```sql
UPDATE parent
  SET valid_at = daterange('2021-01-01', '2022-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at shrinks into the gap between the referencing rows](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-valid-at-two-fk-rows-valid-at-shrinks-into-the-gap-between-the-referencing-rows-before.png)

**After**

![valid_at shrinks into the gap between the referencing rows](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-only-valid-at-two-fk-rows-valid-at-shrinks-into-the-gap-between-the-referencing-rows-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2018-01-01,2021-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;

UPDATE ONLY child
  FOR PORTION OF valid_at ('[2022-01-01,2025-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2021-01-01,2022-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | NULL |
| `[11,12)` | `[2022-01-01,2024-01-01)` | NULL |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFFF |           | C2               cFFF |
                        | [1,2)                 |           | [1,2)                 |
                        +-----------------------+           +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------+-----------+-----------------------------------+
parent      | P1                           cF99 | P1   cFF9 | P1                           cF99 |
            | gone                              | [1,2)     | gone                              |
            +-----------------------------------+-----------+-----------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFF9 |           | C2               cFF9 |
                        | NULL                  |           | NULL                  |
                        +-----------------------+           +-----------------------+

```


</details>


<a id="on-update-set-null-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at"></a>

### Commands not using FOR PORTION OF, changing both the id and valid_at

The two halves of the old duration need opposite treatment. The history
the row lost is gone under any key, and the history it kept now carries
a different scalar key. Because the scalar key did change, both halves
get the same treatment from `SET NULL` and `SET DEFAULT`, so those can
target the old duration in one statement; `CASCADE` still has to split
the work, deleting the lost spans and cascading over the kept range.


#### The referencing row's valid time matches the referenced row's

The simplest arrangement: one referenced row, one referencing row, the
same `valid_at`.

##### The id changes and valid_at loses its end

```sql
UPDATE parent
  SET id = '[2,3)', valid_at = daterange('2019-01-01', '2022-01-01')
  WHERE id = '[1,2)';
```

**Before**

![The id changes and valid_at loses its end](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-exact-the-id-changes-and-valid-at-loses-its-end-before.png)

**After**

![The id changes and valid_at loses its end](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-exact-the-id-changes-and-valid-at-loses-its-end-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2023-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[2,3)` | `[2019-01-01,2022-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | NULL |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------+-----------+
parent                  | P1                           cFF9 | P1   cF99 |
                        | [2,3)                             | gone      |
                        +-----------------------------------+-----------+


                        +-----------------------------------------------+
child                   | C1                                       cFF9 |
                        | NULL                                          |
                        +-----------------------------------------------+

```


</details>

##### The id changes and valid_at loses both ends

```sql
UPDATE parent
  SET id = '[2,3)', valid_at = daterange('2020-01-01', '2022-01-01')
  WHERE id = '[1,2)';
```

**Before**

![The id changes and valid_at loses both ends](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-exact-the-id-changes-and-valid-at-loses-both-ends-before.png)

**After**

![The id changes and valid_at loses both ends](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-exact-the-id-changes-and-valid-at-loses-both-ends-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2023-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[2,3)` | `[2020-01-01,2022-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | NULL |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------+-----------------------+-----------+
parent                  | P1   cF99 | P1               cFF9 | P1   cF99 |
                        | gone      | [2,3)                 | gone      |
                        +-----------+-----------------------+-----------+


                        +-----------------------------------------------+
child                   | C1                                       cFF9 |
                        | NULL                                          |
                        +-----------------------------------------------+

```


</details>

##### The id changes and valid_at moves to a disjoint span

```sql
UPDATE parent
  SET id = '[2,3)', valid_at = daterange('2024-01-01', '2025-01-01')
  WHERE id = '[1,2)';
```

**Before**

![The id changes and valid_at moves to a disjoint span](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-exact-the-id-changes-and-valid-at-moves-to-a-disjoint-span-before.png)

**After**

![The id changes and valid_at moves to a disjoint span](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-exact-the-id-changes-and-valid-at-moves-to-a-disjoint-span-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2023-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[2,3)` | `[2024-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | NULL |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+           +-----------+
parent                  | P1                                       cF99 |           | P1   cFF9 |
                        | gone                                          |           | [2,3)     |
                        +-----------------------------------------------+           +-----------+


                        +-----------------------------------------------+
child                   | C1                                       cFF9 |
                        | NULL                                          |
                        +-----------------------------------------------+

```


</details>


#### The referencing row's valid time is inside the referenced row's

The referenced row has history to spare on both sides, so a command can
reach history nobody references.

##### The id changes and valid_at shrinks into the referencing row

```sql
UPDATE parent
  SET id = '[2,3)', valid_at = daterange('2021-01-01', '2023-01-01')
  WHERE id = '[1,2)';
```

**Before**

![The id changes and valid_at shrinks into the referencing row](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-fk-inside-the-id-changes-and-valid-at-shrinks-into-the-referencing-row-before.png)

**After**

![The id changes and valid_at shrinks into the referencing row](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-fk-inside-the-id-changes-and-valid-at-shrinks-into-the-referencing-row-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2018-01-01,2025-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[2,3)` | `[2021-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2023-01-01)` | NULL |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------+-----------------------+-----------------------+
parent      | P1                           cF99 | P1               cFF9 | P1               cF99 |
            | gone                              | [2,3)                 | gone                  |
            +-----------------------------------+-----------------------+-----------------------+


                                    +-----------------------------------+
child                               | C1                           cFF9 |
                                    | NULL                              |
                                    +-----------------------------------+

```


</details>


#### The referencing row starts with the referenced row and ends earlier

Only the referenced row's later history is unreferenced, which makes the
two ends behave differently.

##### The id changes and valid_at loses its start

```sql
UPDATE parent
  SET id = '[2,3)', valid_at = daterange('2020-01-01', '2024-01-01')
  WHERE id = '[1,2)';
```

**Before**

![The id changes and valid_at loses its start](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-fk-leading-the-id-changes-and-valid-at-loses-its-start-before.png)

**After**

![The id changes and valid_at loses its start](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-fk-leading-the-id-changes-and-valid-at-loses-its-start-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2024-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[2,3)` | `[2020-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | NULL |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFFF |
                        | [1,2)                 |
                        +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------+-----------------------------------------------+
parent                  | P1   cF99 | P1                                       cFF9 |
                        | gone      | [2,3)                                         |
                        +-----------+-----------------------------------------------+


                        +-----------------------+
child                   | C1               cFF9 |
                        | NULL                  |
                        +-----------------------+

```


</details>


#### The referencing row starts later and ends with the referenced row

The mirror image of the previous arrangement.

##### The id changes and valid_at loses its end

```sql
UPDATE parent
  SET id = '[2,3)', valid_at = daterange('2019-01-01', '2023-01-01')
  WHERE id = '[1,2)';
```

**Before**

![The id changes and valid_at loses its end](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-fk-trailing-the-id-changes-and-valid-at-loses-its-end-before.png)

**After**

![The id changes and valid_at loses its end](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-fk-trailing-the-id-changes-and-valid-at-loses-its-end-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2024-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[2,3)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2022-01-01,2024-01-01)` | NULL |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFFF |
                                                            | [1,2)                 |
                                                            +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+-----------+
parent                  | P1                                       cFF9 | P1   cF99 |
                        | [2,3)                                         | gone      |
                        +-----------------------------------------------+-----------+


                                                            +-----------------------+
child                                                       | C1               cFF9 |
                                                            | NULL                  |
                                                            +-----------------------+

```


</details>


#### The referencing row spans two adjacent referenced rows

`P1` and `P2` share an `id`, so together they satisfy `C1`, and the
command only touches `P1`. This is the arrangement where a referencing
row can survive losing its half of the coverage — or fail to.

##### The id changes and the first referenced row loses its end

```sql
UPDATE parent
  SET id = '[2,3)', valid_at = daterange('2019-01-01', '2020-01-01')
  WHERE id = '[1,2)' AND valid_at @> '2020-01-01'::date;
```

**Before**

![The id changes and the first referenced row loses its end](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-fk-spans-two-pk-the-id-changes-and-the-first-referenced-row-loses-its-end-before.png)

**After**

![The id changes and the first referenced row loses its end](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-fk-spans-two-pk-the-id-changes-and-the-first-referenced-row-loses-its-end-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2021-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[2,3)` | `[2019-01-01,2020-01-01)` |
| `[1,2)` | `[2021-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | NULL |
| `[10,11)` | `[2021-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------+-----------------------------------+
parent                  | P1               cFFF | P2                           cFFF |
                        | [1,2)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------------------------------------------+
child                   | C1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------+-----------+-----------------------------------+
parent                  | P1   cFF9 | P1   cF99 | P2                           cFFF |
                        | [2,3)     | gone      | [1,2)                             |
                        +-----------+-----------+-----------------------------------+


                        +-----------------------+-----------------------------------+
child                   | C1a              cFF9 | C1b                          cFFF |
                        | NULL                  | [1,2)                             |
                        +-----------------------+-----------------------------------+

```


</details>


#### Two referencing rows share one referenced row

Referential actions are statements against the referencing table, not
per-row fixups, so one command can reach several referencing rows and
the gap between them.

##### The id changes and valid_at shrinks into the gap

```sql
UPDATE parent
  SET id = '[2,3)', valid_at = daterange('2021-01-01', '2022-01-01')
  WHERE id = '[1,2)';
```

**Before**

![The id changes and valid_at shrinks into the gap](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-two-fk-rows-the-id-changes-and-valid-at-shrinks-into-the-gap-before.png)

**After**

![The id changes and valid_at shrinks into the gap](diagrams/on-update-set-null-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-two-fk-rows-the-id-changes-and-valid-at-shrinks-into-the-gap-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2018-01-01,2025-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[2,3)` | `[2021-01-01,2022-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | NULL |
| `[11,12)` | `[2022-01-01,2024-01-01)` | NULL |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFFF |           | C2               cFFF |
                        | [1,2)                 |           | [1,2)                 |
                        +-----------------------+           +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------+-----------+-----------------------------------+
parent      | P1                           cF99 | P1   cFF9 | P1                           cF99 |
            | gone                              | [2,3)     | gone                              |
            +-----------------------------------+-----------+-----------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFF9 |           | C2               cFF9 |
                        | NULL                  |           | NULL                  |
                        +-----------------------+           +-----------------------+

```


</details>


<a id="on-update-set-default"></a>

## ON UPDATE SET DEFAULT

`SET DEFAULT` targets exactly the same history as `SET NULL`, but writes
`parent_id`'s default instead of a null — here `[0,1)`, which the extra
referenced row `P0` covers for the whole timeline.

Because the default is a real key, two more checks apply. The rewritten
referencing rows are themselves checked against the constraint, so the
default has to be present in the referenced table over the history it is
written to. And the action finishes by re-running the `NO ACTION`
trigger, in case the default happened to be the very key that just
changed, which would leave the violation in place. That recheck is not a
temporal addition: non-temporal `SET DEFAULT` has always ended the same
way.


<a id="on-update-set-default-commands-using-for-portion-of"></a>

### Commands using FOR PORTION OF

`FOR PORTION OF` updates the targeted slice of the row and re-inserts
the rest as temporal leftovers, so the referenced row loses no history
at all: whatever the command did not target is still there, still under
the old key. The action therefore applies to the targeted history and
nothing else — the enforced range is `old.valid_at *` the target.

A `FOR PORTION OF` update cannot `SET` the range column (Postgres
raises `cannot update column "valid_at" because it is used in FOR
PORTION OF`), so these commands only set `id`.


#### The referencing row's valid time matches the referenced row's

The simplest arrangement: one referenced row, one referencing row, the
same `valid_at`.

##### The portion covers the whole referenced row

Targeting the row's entire duration leaves no leftovers, so
this behaves like a plain update that changed only the id.

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2019-01-01' TO '2023-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the whole referenced row](diagrams/on-update-set-default-commands-using-for-portion-of-exact-the-portion-covers-the-whole-referenced-row-before.png)

**After**

![The portion covers the whole referenced row](diagrams/on-update-set-default-commands-using-for-portion-of-exact-the-portion-covers-the-whole-referenced-row-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2023-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2023-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2023-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2023-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[2,3)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[0,1)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------+
                        | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------+
                        | P1                                       cFF9 |
                        | [2,3)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFF9 |
                        | [0,1)                                         |
                        +-----------------------------------------------+

```


</details>

##### The portion covers the middle of the referenced row

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2022-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the middle of the referenced row](diagrams/on-update-set-default-commands-using-for-portion-of-exact-the-portion-covers-the-middle-of-the-referenced-row-before.png)

**After**

![The portion covers the middle of the referenced row](diagrams/on-update-set-default-commands-using-for-portion-of-exact-the-portion-covers-the-middle-of-the-referenced-row-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2022-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2023-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2023-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2023-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[1,2)` | `[2019-01-01,2020-01-01)` |
| `[2,3)` | `[2020-01-01,2022-01-01)` |
| `[1,2)` | `[2022-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | `[1,2)` |
| `[10,11)` | `[2020-01-01,2022-01-01)` | `[0,1)` |
| `[10,11)` | `[2022-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------+
                        | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------+-----------------------+-----------+
                        | P1a  cFFF | P1b              cFF9 | P1c  cFFF |
                        | [1,2)     | [2,3)                 | [1,2)     |
                        +-----------+-----------------------+-----------+


                        +-----------+-----------------------+-----------+
child                   | C1a  cFFF | C1b              cFF9 | C1c  cFFF |
                        | [1,2)     | [0,1)                 | [1,2)     |
                        +-----------+-----------------------+-----------+

```


</details>

##### The portion covers the start of the referenced row

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2019-01-01' TO '2021-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the start of the referenced row](diagrams/on-update-set-default-commands-using-for-portion-of-exact-the-portion-covers-the-start-of-the-referenced-row-before.png)

**After**

![The portion covers the start of the referenced row](diagrams/on-update-set-default-commands-using-for-portion-of-exact-the-portion-covers-the-start-of-the-referenced-row-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2021-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2023-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2023-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2023-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[2,3)` | `[2019-01-01,2021-01-01)` |
| `[1,2)` | `[2021-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | `[0,1)` |
| `[10,11)` | `[2021-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------+
                        | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------+-----------------------+
                        | P1a              cFF9 | P1b              cFFF |
                        | [2,3)                 | [1,2)                 |
                        +-----------------------+-----------------------+


                        +-----------------------+-----------------------+
child                   | C1a              cFF9 | C1b              cFFF |
                        | [0,1)                 | [1,2)                 |
                        +-----------------------+-----------------------+

```


</details>

##### The portion misses the referenced row entirely

`FOR PORTION OF` adds an overlaps qualification to the scan, so
no row matches and nothing happens.

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2024-01-01' TO '2025-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion misses the referenced row entirely](diagrams/on-update-set-default-commands-using-for-portion-of-exact-the-portion-misses-the-referenced-row-entirely-before.png)

**After** — unchanged

![The portion misses the referenced row entirely](diagrams/on-update-set-default-commands-using-for-portion-of-exact-the-portion-misses-the-referenced-row-entirely-after.png)

Result: the referential action never runs. The FOR PORTION OF target does not overlap the row, so no row was updated at all.

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[1,2)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------+
                        | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------+
                        | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


</details>


#### The referencing row's valid time is inside the referenced row's

The referenced row has history to spare on both sides, so a command can
reach history nobody references.

##### The portion covers the whole referencing row

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2023-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the whole referencing row](diagrams/on-update-set-default-commands-using-for-portion-of-fk-inside-the-portion-covers-the-whole-referencing-row-before.png)

**After**

![The portion covers the whole referencing row](diagrams/on-update-set-default-commands-using-for-portion-of-fk-inside-the-portion-covers-the-whole-referencing-row-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2023-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[1,2)` | `[2018-01-01,2020-01-01)` |
| `[2,3)` | `[2020-01-01,2023-01-01)` |
| `[1,2)` | `[2023-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2023-01-01)` | `[0,1)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------------------------------------------------------------------------------+
            | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------------------+-----------------------------------+-----------------------+
            | P1a              cFFF | P1b                          cFF9 | P1c              cFFF |
            | [1,2)                 | [2,3)                             | [1,2)                 |
            +-----------------------+-----------------------------------+-----------------------+


                                    +-----------------------------------+
child                               | C1                           cFF9 |
                                    | [0,1)                             |
                                    +-----------------------------------+

```


</details>

##### The portion covers the start of the referencing row

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2019-01-01' TO '2021-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the start of the referencing row](diagrams/on-update-set-default-commands-using-for-portion-of-fk-inside-the-portion-covers-the-start-of-the-referencing-row-before.png)

**After**

![The portion covers the start of the referencing row](diagrams/on-update-set-default-commands-using-for-portion-of-fk-inside-the-portion-covers-the-start-of-the-referencing-row-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2021-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[1,2)` | `[2018-01-01,2019-01-01)` |
| `[2,3)` | `[2019-01-01,2021-01-01)` |
| `[1,2)` | `[2021-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2021-01-01)` | `[0,1)` |
| `[10,11)` | `[2021-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------------------------------------------------------------------------------+
            | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------+-----------------------+-----------------------------------------------+
            | P1a  cFFF | P1b              cFF9 | P1c                                      cFFF |
            | [1,2)     | [2,3)                 | [1,2)                                         |
            +-----------+-----------------------+-----------------------------------------------+


                                    +-----------+-----------------------+
child                               | C1a  cFF9 | C1b              cFFF |
                                    | [0,1)     | [1,2)                 |
                                    +-----------+-----------------------+

```


</details>

##### The portion misses the referencing row

The referenced row is updated, but over history nobody
references.

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2023-01-01' TO '2025-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion misses the referencing row](diagrams/on-update-set-default-commands-using-for-portion-of-fk-inside-the-portion-misses-the-referencing-row-before.png)

**After**

![The portion misses the referencing row](diagrams/on-update-set-default-commands-using-for-portion-of-fk-inside-the-portion-misses-the-referencing-row-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2023-01-01,2025-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[1,2)` | `[2018-01-01,2023-01-01)` |
| `[2,3)` | `[2023-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------------------------------------------------------------------------------+
            | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------------------------------------------------------+-----------------------+
            | P1a                                                  cFFF | P1b              cFF9 |
            | [1,2)                                                     | [2,3)                 |
            +-----------------------------------------------------------+-----------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


</details>


#### The referencing row starts with the referenced row and ends earlier

Only the referenced row's later history is unreferenced, which makes the
two ends behave differently.

##### The portion covers the end of the referencing row

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2022-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the end of the referencing row](diagrams/on-update-set-default-commands-using-for-portion-of-fk-leading-the-portion-covers-the-end-of-the-referencing-row-before.png)

**After**

![The portion covers the end of the referencing row](diagrams/on-update-set-default-commands-using-for-portion-of-fk-leading-the-portion-covers-the-end-of-the-referencing-row-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2022-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2024-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2024-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2024-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[1,2)` | `[2019-01-01,2020-01-01)` |
| `[2,3)` | `[2020-01-01,2022-01-01)` |
| `[1,2)` | `[2022-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | `[1,2)` |
| `[10,11)` | `[2020-01-01,2021-01-01)` | `[0,1)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------------------+
                        | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFFF |
                        | [1,2)                 |
                        +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------+-----------------------+-----------------------+
                        | P1a  cFFF | P1b              cFF9 | P1c              cFFF |
                        | [1,2)     | [2,3)                 | [1,2)                 |
                        +-----------+-----------------------+-----------------------+


                        +-----------+-----------+
child                   | C1a  cFFF | C1b  cFF9 |
                        | [1,2)     | [0,1)     |
                        +-----------+-----------+

```


</details>


#### The referencing row starts later and ends with the referenced row

The mirror image of the previous arrangement.

##### The portion covers the start of the referencing row

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2023-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the start of the referencing row](diagrams/on-update-set-default-commands-using-for-portion-of-fk-trailing-the-portion-covers-the-start-of-the-referencing-row-before.png)

**After**

![The portion covers the start of the referencing row](diagrams/on-update-set-default-commands-using-for-portion-of-fk-trailing-the-portion-covers-the-start-of-the-referencing-row-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2023-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2024-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2024-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2024-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[1,2)` | `[2019-01-01,2020-01-01)` |
| `[2,3)` | `[2020-01-01,2023-01-01)` |
| `[1,2)` | `[2023-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2022-01-01,2023-01-01)` | `[0,1)` |
| `[10,11)` | `[2023-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------------------+
                        | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFFF |
                                                            | [1,2)                 |
                                                            +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------+-----------------------------------+-----------+
                        | P1a  cFFF | P1b                          cFF9 | P1c  cFFF |
                        | [1,2)     | [2,3)                             | [1,2)     |
                        +-----------+-----------------------------------+-----------+


                                                            +-----------+-----------+
child                                                       | C1a  cFF9 | C1b  cFFF |
                                                            | [0,1)     | [1,2)     |
                                                            +-----------+-----------+

```


</details>


#### The referencing row spans two adjacent referenced rows

`P1` and `P2` share an `id`, so together they satisfy `C1`, and the
command only touches `P1`. This is the arrangement where a referencing
row can survive losing its half of the coverage — or fail to.

##### The portion covers the end of the first referenced row

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2021-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)' AND valid_at @> '2020-01-01'::date;
```

**Before**

![The portion covers the end of the first referenced row](diagrams/on-update-set-default-commands-using-for-portion-of-fk-spans-two-pk-the-portion-covers-the-end-of-the-first-referenced-row-before.png)

**After**

![The portion covers the end of the first referenced row](diagrams/on-update-set-default-commands-using-for-portion-of-fk-spans-two-pk-the-portion-covers-the-end-of-the-first-referenced-row-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2021-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2021-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2021-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2021-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[1,2)` | `[2019-01-01,2020-01-01)` |
| `[2,3)` | `[2020-01-01,2021-01-01)` |
| `[1,2)` | `[2021-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | `[1,2)` |
| `[10,11)` | `[2020-01-01,2021-01-01)` | `[0,1)` |
| `[10,11)` | `[2021-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------+-----------------------------------+
                        | P1               cFFF | P2                           cFFF |
                        | [1,2)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------------------------------------------+
child                   | C1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------+-----------+-----------------------------------+
                        | P1a  cFFF | P1b  cFF9 | P2                           cFFF |
                        | [1,2)     | [2,3)     | [1,2)                             |
                        +-----------+-----------+-----------------------------------+


                        +-----------+-----------+-----------------------------------+
child                   | C1a  cFFF | C1b  cFF9 | C1c                          cFFF |
                        | [1,2)     | [0,1)     | [1,2)                             |
                        +-----------+-----------+-----------------------------------+

```


</details>


#### Two referencing rows share one referenced row

Referential actions are statements against the referencing table, not
per-row fixups, so one command can reach several referencing rows and
the gap between them.

##### The portion reaches both referencing rows and the gap

```sql
UPDATE parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2023-01-01'
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The portion reaches both referencing rows and the gap](diagrams/on-update-set-default-commands-using-for-portion-of-two-fk-rows-the-portion-reaches-both-referencing-rows-and-the-gap-before.png)

**After**

![The portion reaches both referencing rows and the gap](diagrams/on-update-set-default-commands-using-for-portion-of-two-fk-rows-the-portion-reaches-both-referencing-rows-and-the-gap-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2023-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[1,2)` | `[2018-01-01,2020-01-01)` |
| `[2,3)` | `[2020-01-01,2023-01-01)` |
| `[1,2)` | `[2023-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | `[1,2)` |
| `[10,11)` | `[2020-01-01,2021-01-01)` | `[0,1)` |
| `[11,12)` | `[2022-01-01,2023-01-01)` | `[0,1)` |
| `[11,12)` | `[2023-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------------------------------------------------------------------------------+
            | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFFF |           | C2               cFFF |
                        | [1,2)                 |           | [1,2)                 |
                        +-----------------------+           +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------------------+-----------------------------------+-----------------------+
            | P1a              cFFF | P1b                          cFF9 | P1c              cFFF |
            | [1,2)                 | [2,3)                             | [1,2)                 |
            +-----------------------+-----------------------------------+-----------------------+


                        +-----------+-----------+           +-----------+-----------+
child                   | C1a  cFFF | C1b  cFF9 |           | C2a  cFF9 | C2b  cFFF |
                        | [1,2)     | [0,1)     |           | [0,1)     | [1,2)     |
                        +-----------+-----------+           +-----------+-----------+

```


</details>


<a id="on-update-set-default-commands-not-using-for-portion-of-changing-only-the-id"></a>

### Commands not using FOR PORTION OF, changing only the id

Without `FOR PORTION OF` the row keeps its whole duration but trades
its scalar key for a new one, so every referencing row that overlaps it
is affected over the whole overlap. There are no lost ranges.


#### The referencing row's valid time matches the referenced row's

The simplest arrangement: one referenced row, one referencing row, the
same `valid_at`.

##### The id changes

```sql
UPDATE parent
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The id changes](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-the-id-exact-the-id-changes-before.png)

**After**

![The id changes](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-the-id-exact-the-id-changes-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2023-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2023-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2023-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2023-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[2,3)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[0,1)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------+
                        | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------+
                        | P1                                       cFF9 |
                        | [2,3)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFF9 |
                        | [0,1)                                         |
                        +-----------------------------------------------+

```


</details>


#### The referencing row's valid time is inside the referenced row's

The referenced row has history to spare on both sides, so a command can
reach history nobody references.

##### The id changes

```sql
UPDATE parent
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The id changes](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-the-id-fk-inside-the-id-changes-before.png)

**After**

![The id changes](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-the-id-fk-inside-the-id-changes-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2018-01-01,2025-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[2,3)` | `[2018-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2023-01-01)` | `[0,1)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------------------------------------------------------------------------------+
            | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------------------------------------------------------------------------------+
            | P1                                                                           cFF9 |
            | [2,3)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFF9 |
                                    | [0,1)                             |
                                    +-----------------------------------+

```


</details>


#### The referencing row starts with the referenced row and ends earlier

Only the referenced row's later history is unreferenced, which makes the
two ends behave differently.

##### The id changes

```sql
UPDATE parent
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The id changes](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-the-id-fk-leading-the-id-changes-before.png)

**After**

![The id changes](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-the-id-fk-leading-the-id-changes-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2024-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2024-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2024-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2024-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[2,3)` | `[2019-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | `[0,1)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------------------+
                        | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFFF |
                        | [1,2)                 |
                        +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------------------+
                        | P1                                                   cFF9 |
                        | [2,3)                                                     |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFF9 |
                        | [0,1)                 |
                        +-----------------------+

```


</details>


#### The referencing row starts later and ends with the referenced row

The mirror image of the previous arrangement.

##### The id changes

```sql
UPDATE parent
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The id changes](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-the-id-fk-trailing-the-id-changes-before.png)

**After**

![The id changes](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-the-id-fk-trailing-the-id-changes-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2024-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2024-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2024-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2024-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[2,3)` | `[2019-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2022-01-01,2024-01-01)` | `[0,1)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------------------+
                        | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFFF |
                                                            | [1,2)                 |
                                                            +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------------------+
                        | P1                                                   cFF9 |
                        | [2,3)                                                     |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFF9 |
                                                            | [0,1)                 |
                                                            +-----------------------+

```


</details>


#### The referencing row spans two adjacent referenced rows

`P1` and `P2` share an `id`, so together they satisfy `C1`, and the
command only touches `P1`. This is the arrangement where a referencing
row can survive losing its half of the coverage — or fail to.

##### The id changes

```sql
UPDATE parent
  SET id = '[2,3)'
  WHERE id = '[1,2)' AND valid_at @> '2020-01-01'::date;
```

**Before**

![The id changes](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-the-id-fk-spans-two-pk-the-id-changes-before.png)

**After**

![The id changes](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-the-id-fk-spans-two-pk-the-id-changes-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2021-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2021-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2021-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2021-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[2,3)` | `[2019-01-01,2021-01-01)` |
| `[1,2)` | `[2021-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | `[0,1)` |
| `[10,11)` | `[2021-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------+-----------------------------------+
                        | P1               cFFF | P2                           cFFF |
                        | [1,2)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------------------------------------------+
child                   | C1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------+-----------------------------------+
                        | P1               cFF9 | P2                           cFFF |
                        | [2,3)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------+-----------------------------------+
child                   | C1a              cFF9 | C1b                          cFFF |
                        | [0,1)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+

```


</details>


#### Two referencing rows share one referenced row

Referential actions are statements against the referencing table, not
per-row fixups, so one command can reach several referencing rows and
the gap between them.

##### The id changes

```sql
UPDATE parent
  SET id = '[2,3)'
  WHERE id = '[1,2)';
```

**Before**

![The id changes](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-the-id-two-fk-rows-the-id-changes-before.png)

**After**

![The id changes](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-the-id-two-fk-rows-the-id-changes-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2018-01-01,2025-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[2,3)` | `[2018-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | `[0,1)` |
| `[11,12)` | `[2022-01-01,2024-01-01)` | `[0,1)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------------------------------------------------------------------------------+
            | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFFF |           | C2               cFFF |
                        | [1,2)                 |           | [1,2)                 |
                        +-----------------------+           +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------------------------------------------------------------------------------+
            | P1                                                                           cFF9 |
            | [2,3)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFF9 |           | C2               cFF9 |
                        | [0,1)                 |           | [0,1)                 |
                        +-----------------------+           +-----------------------+

```


</details>


<a id="on-update-set-default-commands-not-using-for-portion-of-changing-only-valid-at"></a>

### Commands not using FOR PORTION OF, changing only valid_at

Here the scalar part of the key is untouched, so referencing rows still
agree with the referenced row wherever it kept its history. Only the
history it *lost* needs attention — and since a shortened range can
lose a span at either end, there can be two of them.

Growing the range loses nothing, so it needs no attention at all.


#### The referencing row's valid time matches the referenced row's

The simplest arrangement: one referenced row, one referencing row, the
same `valid_at`.

##### valid_at loses its start

```sql
UPDATE parent
  SET valid_at = daterange('2020-01-01', '2023-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at loses its start](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-loses-its-start-before.png)

**After**

![valid_at loses its start](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-loses-its-start-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2020-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2023-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2023-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2023-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[1,2)` | `[2020-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | `[0,1)` |
| `[10,11)` | `[2020-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------+
                        | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------+-----------------------------------+
                        | P1   cF99 | P1                           cFF9 |
                        | gone      | [1,2)                             |
                        +-----------+-----------------------------------+


                        +-----------+-----------------------------------+
child                   | C1a  cFF9 | C1b                          cFFF |
                        | [0,1)     | [1,2)                             |
                        +-----------+-----------------------------------+

```


</details>

##### valid_at loses its end

```sql
UPDATE parent
  SET valid_at = daterange('2019-01-01', '2022-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at loses its end](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-loses-its-end-before.png)

**After**

![valid_at loses its end](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-loses-its-end-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2022-01-01,2023-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2023-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2023-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2023-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[1,2)` | `[2019-01-01,2022-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2022-01-01)` | `[1,2)` |
| `[10,11)` | `[2022-01-01,2023-01-01)` | `[0,1)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------+
                        | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------+-----------+
                        | P1                           cFF9 | P1   cF99 |
                        | [1,2)                             | gone      |
                        +-----------------------------------+-----------+


                        +-----------------------------------+-----------+
child                   | C1a                          cFFF | C1b  cFF9 |
                        | [1,2)                             | [0,1)     |
                        +-----------------------------------+-----------+

```


</details>

##### valid_at loses both ends

Two lost spans, so the action runs twice.

```sql
UPDATE parent
  SET valid_at = daterange('2020-01-01', '2022-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at loses both ends](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-loses-both-ends-before.png)

**After**

![valid_at loses both ends](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-loses-both-ends-after.png)

The trigger runs 3 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2020-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

UPDATE ONLY child
  FOR PORTION OF valid_at ('[2022-01-01,2023-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2023-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2023-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2023-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[1,2)` | `[2020-01-01,2022-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | `[0,1)` |
| `[10,11)` | `[2020-01-01,2022-01-01)` | `[1,2)` |
| `[10,11)` | `[2022-01-01,2023-01-01)` | `[0,1)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------+
                        | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------+-----------------------+-----------+
                        | P1   cF99 | P1               cFF9 | P1   cF99 |
                        | gone      | [1,2)                 | gone      |
                        +-----------+-----------------------+-----------+


                        +-----------+-----------------------+-----------+
child                   | C1a  cFF9 | C1b              cFFF | C1c  cFF9 |
                        | [0,1)     | [1,2)                 | [0,1)     |
                        +-----------+-----------------------+-----------+

```


</details>

##### valid_at grows

```sql
UPDATE parent
  SET valid_at = daterange('2018-01-01', '2025-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at grows](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-grows-before.png)

**After**

![valid_at grows](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-grows-after.png)

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2023-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2023-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2023-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[1,2)` | `[2018-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------+
                        | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------------------------------------------------------------------------------+
            | P1                                                                           cFF9 |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


</details>

##### valid_at moves to a disjoint span

Nothing is kept, so the whole old duration is lost.

```sql
UPDATE parent
  SET valid_at = daterange('2024-01-01', '2025-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at moves to a disjoint span](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-moves-to-a-disjoint-span-before.png)

**After**

![valid_at moves to a disjoint span](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-valid-at-exact-valid-at-moves-to-a-disjoint-span-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2023-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2023-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2023-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2023-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[1,2)` | `[2024-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[0,1)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------+
                        | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------+           +-----------+
                        | P1                                       cF99 |           | P1   cFF9 |
                        | gone                                          |           | [1,2)     |
                        +-----------------------------------------------+           +-----------+


                        +-----------------------------------------------+
child                   | C1                                       cFF9 |
                        | [0,1)                                         |
                        +-----------------------------------------------+

```


</details>


#### The referencing row's valid time is inside the referenced row's

The referenced row has history to spare on both sides, so a command can
reach history nobody references.

##### valid_at shrinks to just cover the referencing row

```sql
UPDATE parent
  SET valid_at = daterange('2020-01-01', '2023-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at shrinks to just cover the referencing row](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-valid-at-fk-inside-valid-at-shrinks-to-just-cover-the-referencing-row-before.png)

**After**

![valid_at shrinks to just cover the referencing row](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-valid-at-fk-inside-valid-at-shrinks-to-just-cover-the-referencing-row-after.png)

The trigger runs 3 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2018-01-01,2020-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

UPDATE ONLY child
  FOR PORTION OF valid_at ('[2023-01-01,2025-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[1,2)` | `[2020-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------------------------------------------------------------------------------+
            | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------------------+-----------------------------------+-----------------------+
            | P1               cF99 | P1                           cFF9 | P1               cF99 |
            | gone                  | [1,2)                             | gone                  |
            +-----------------------+-----------------------------------+-----------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


</details>

##### valid_at shrinks into the referencing row

```sql
UPDATE parent
  SET valid_at = daterange('2021-01-01', '2023-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at shrinks into the referencing row](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-valid-at-fk-inside-valid-at-shrinks-into-the-referencing-row-before.png)

**After**

![valid_at shrinks into the referencing row](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-valid-at-fk-inside-valid-at-shrinks-into-the-referencing-row-after.png)

The trigger runs 3 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2018-01-01,2021-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

UPDATE ONLY child
  FOR PORTION OF valid_at ('[2023-01-01,2025-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[1,2)` | `[2021-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2021-01-01)` | `[0,1)` |
| `[10,11)` | `[2021-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------------------------------------------------------------------------------+
            | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------------------------------+-----------------------+-----------------------+
            | P1                           cF99 | P1               cFF9 | P1               cF99 |
            | gone                              | [1,2)                 | gone                  |
            +-----------------------------------+-----------------------+-----------------------+


                                    +-----------+-----------------------+
child                               | C1a  cFF9 | C1b              cFFF |
                                    | [0,1)     | [1,2)                 |
                                    +-----------+-----------------------+

```


</details>


#### The referencing row starts with the referenced row and ends earlier

Only the referenced row's later history is unreferenced, which makes the
two ends behave differently.

##### valid_at loses its start

```sql
UPDATE parent
  SET valid_at = daterange('2020-01-01', '2024-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at loses its start](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-valid-at-fk-leading-valid-at-loses-its-start-before.png)

**After**

![valid_at loses its start](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-valid-at-fk-leading-valid-at-loses-its-start-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2020-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2024-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2024-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2024-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[1,2)` | `[2020-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | `[0,1)` |
| `[10,11)` | `[2020-01-01,2021-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------------------+
                        | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFFF |
                        | [1,2)                 |
                        +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------+-----------------------------------------------+
                        | P1   cF99 | P1                                       cFF9 |
                        | gone      | [1,2)                                         |
                        +-----------+-----------------------------------------------+


                        +-----------+-----------+
child                   | C1a  cFF9 | C1b  cFFF |
                        | [0,1)     | [1,2)     |
                        +-----------+-----------+

```


</details>


#### The referencing row starts later and ends with the referenced row

The mirror image of the previous arrangement.

##### valid_at loses its end

```sql
UPDATE parent
  SET valid_at = daterange('2019-01-01', '2023-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at loses its end](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-valid-at-fk-trailing-valid-at-loses-its-end-before.png)

**After**

![valid_at loses its end](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-valid-at-fk-trailing-valid-at-loses-its-end-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2023-01-01,2024-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2024-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2024-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2024-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[1,2)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2022-01-01,2023-01-01)` | `[1,2)` |
| `[10,11)` | `[2023-01-01,2024-01-01)` | `[0,1)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------------------+
                        | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFFF |
                                                            | [1,2)                 |
                                                            +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------+-----------+
                        | P1                                       cFF9 | P1   cF99 |
                        | [1,2)                                         | gone      |
                        +-----------------------------------------------+-----------+


                                                            +-----------+-----------+
child                                                       | C1a  cFFF | C1b  cFF9 |
                                                            | [1,2)     | [0,1)     |
                                                            +-----------+-----------+

```


</details>


#### The referencing row spans two adjacent referenced rows

`P1` and `P2` share an `id`, so together they satisfy `C1`, and the
command only touches `P1`. This is the arrangement where a referencing
row can survive losing its half of the coverage — or fail to.

##### The first referenced row loses its end

```sql
UPDATE parent
  SET valid_at = daterange('2019-01-01', '2020-01-01')
  WHERE id = '[1,2)' AND valid_at @> '2020-01-01'::date;
```

**Before**

![The first referenced row loses its end](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-valid-at-fk-spans-two-pk-the-first-referenced-row-loses-its-end-before.png)

**After**

![The first referenced row loses its end](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-valid-at-fk-spans-two-pk-the-first-referenced-row-loses-its-end-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2021-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2021-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2021-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2021-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[1,2)` | `[2019-01-01,2020-01-01)` |
| `[1,2)` | `[2021-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | `[1,2)` |
| `[10,11)` | `[2020-01-01,2021-01-01)` | `[0,1)` |
| `[10,11)` | `[2021-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------+-----------------------------------+
                        | P1               cFFF | P2                           cFFF |
                        | [1,2)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------------------------------------------+
child                   | C1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------+-----------+-----------------------------------+
                        | P1   cFF9 | P1   cF99 | P2                           cFFF |
                        | [1,2)     | gone      | [1,2)                             |
                        +-----------+-----------+-----------------------------------+


                        +-----------+-----------+-----------------------------------+
child                   | C1a  cFFF | C1b  cFF9 | C1c                          cFFF |
                        | [1,2)     | [0,1)     | [1,2)                             |
                        +-----------+-----------+-----------------------------------+

```


</details>


#### Two referencing rows share one referenced row

Referential actions are statements against the referencing table, not
per-row fixups, so one command can reach several referencing rows and
the gap between them.

##### valid_at shrinks into the gap between the referencing rows

```sql
UPDATE parent
  SET valid_at = daterange('2021-01-01', '2022-01-01')
  WHERE id = '[1,2)';
```

**Before**

![valid_at shrinks into the gap between the referencing rows](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-valid-at-two-fk-rows-valid-at-shrinks-into-the-gap-between-the-referencing-rows-before.png)

**After**

![valid_at shrinks into the gap between the referencing rows](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-only-valid-at-two-fk-rows-valid-at-shrinks-into-the-gap-between-the-referencing-rows-after.png)

The trigger runs 3 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2018-01-01,2021-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

UPDATE ONLY child
  FOR PORTION OF valid_at ('[2022-01-01,2025-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[1,2)` | `[2021-01-01,2022-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | `[0,1)` |
| `[11,12)` | `[2022-01-01,2024-01-01)` | `[0,1)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------------------------------------------------------------------------------+
            | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFFF |           | C2               cFFF |
                        | [1,2)                 |           | [1,2)                 |
                        +-----------------------+           +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------------------------------+-----------+-----------------------------------+
            | P1                           cF99 | P1   cFF9 | P1                           cF99 |
            | gone                              | [1,2)     | gone                              |
            +-----------------------------------+-----------+-----------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFF9 |           | C2               cFF9 |
                        | [0,1)                 |           | [0,1)                 |
                        +-----------------------+           +-----------------------+

```


</details>


<a id="on-update-set-default-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at"></a>

### Commands not using FOR PORTION OF, changing both the id and valid_at

The two halves of the old duration need opposite treatment. The history
the row lost is gone under any key, and the history it kept now carries
a different scalar key. Because the scalar key did change, both halves
get the same treatment from `SET NULL` and `SET DEFAULT`, so those can
target the old duration in one statement; `CASCADE` still has to split
the work, deleting the lost spans and cascading over the kept range.


#### The referencing row's valid time matches the referenced row's

The simplest arrangement: one referenced row, one referencing row, the
same `valid_at`.

##### The id changes and valid_at loses its end

```sql
UPDATE parent
  SET id = '[2,3)', valid_at = daterange('2019-01-01', '2022-01-01')
  WHERE id = '[1,2)';
```

**Before**

![The id changes and valid_at loses its end](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-exact-the-id-changes-and-valid-at-loses-its-end-before.png)

**After**

![The id changes and valid_at loses its end](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-exact-the-id-changes-and-valid-at-loses-its-end-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2023-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2023-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2023-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2023-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[2,3)` | `[2019-01-01,2022-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[0,1)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------+
                        | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------+-----------+
                        | P1                           cFF9 | P1   cF99 |
                        | [2,3)                             | gone      |
                        +-----------------------------------+-----------+


                        +-----------------------------------------------+
child                   | C1                                       cFF9 |
                        | [0,1)                                         |
                        +-----------------------------------------------+

```


</details>

##### The id changes and valid_at loses both ends

```sql
UPDATE parent
  SET id = '[2,3)', valid_at = daterange('2020-01-01', '2022-01-01')
  WHERE id = '[1,2)';
```

**Before**

![The id changes and valid_at loses both ends](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-exact-the-id-changes-and-valid-at-loses-both-ends-before.png)

**After**

![The id changes and valid_at loses both ends](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-exact-the-id-changes-and-valid-at-loses-both-ends-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2023-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2023-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2023-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2023-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[2,3)` | `[2020-01-01,2022-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[0,1)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------+
                        | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------+-----------------------+-----------+
                        | P1   cF99 | P1               cFF9 | P1   cF99 |
                        | gone      | [2,3)                 | gone      |
                        +-----------+-----------------------+-----------+


                        +-----------------------------------------------+
child                   | C1                                       cFF9 |
                        | [0,1)                                         |
                        +-----------------------------------------------+

```


</details>

##### The id changes and valid_at moves to a disjoint span

```sql
UPDATE parent
  SET id = '[2,3)', valid_at = daterange('2024-01-01', '2025-01-01')
  WHERE id = '[1,2)';
```

**Before**

![The id changes and valid_at moves to a disjoint span](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-exact-the-id-changes-and-valid-at-moves-to-a-disjoint-span-before.png)

**After**

![The id changes and valid_at moves to a disjoint span](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-exact-the-id-changes-and-valid-at-moves-to-a-disjoint-span-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2023-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2023-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2023-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2023-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[2,3)` | `[2024-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[0,1)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------+
                        | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------+           +-----------+
                        | P1                                       cF99 |           | P1   cFF9 |
                        | gone                                          |           | [2,3)     |
                        +-----------------------------------------------+           +-----------+


                        +-----------------------------------------------+
child                   | C1                                       cFF9 |
                        | [0,1)                                         |
                        +-----------------------------------------------+

```


</details>


#### The referencing row's valid time is inside the referenced row's

The referenced row has history to spare on both sides, so a command can
reach history nobody references.

##### The id changes and valid_at shrinks into the referencing row

```sql
UPDATE parent
  SET id = '[2,3)', valid_at = daterange('2021-01-01', '2023-01-01')
  WHERE id = '[1,2)';
```

**Before**

![The id changes and valid_at shrinks into the referencing row](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-fk-inside-the-id-changes-and-valid-at-shrinks-into-the-referencing-row-before.png)

**After**

![The id changes and valid_at shrinks into the referencing row](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-fk-inside-the-id-changes-and-valid-at-shrinks-into-the-referencing-row-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2018-01-01,2025-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[2,3)` | `[2021-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2023-01-01)` | `[0,1)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------------------------------------------------------------------------------+
            | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------------------------------+-----------------------+-----------------------+
            | P1                           cF99 | P1               cFF9 | P1               cF99 |
            | gone                              | [2,3)                 | gone                  |
            +-----------------------------------+-----------------------+-----------------------+


                                    +-----------------------------------+
child                               | C1                           cFF9 |
                                    | [0,1)                             |
                                    +-----------------------------------+

```


</details>


#### The referencing row starts with the referenced row and ends earlier

Only the referenced row's later history is unreferenced, which makes the
two ends behave differently.

##### The id changes and valid_at loses its start

```sql
UPDATE parent
  SET id = '[2,3)', valid_at = daterange('2020-01-01', '2024-01-01')
  WHERE id = '[1,2)';
```

**Before**

![The id changes and valid_at loses its start](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-fk-leading-the-id-changes-and-valid-at-loses-its-start-before.png)

**After**

![The id changes and valid_at loses its start](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-fk-leading-the-id-changes-and-valid-at-loses-its-start-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2024-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2024-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2024-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2024-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[2,3)` | `[2020-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | `[0,1)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------------------+
                        | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFFF |
                        | [1,2)                 |
                        +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------+-----------------------------------------------+
                        | P1   cF99 | P1                                       cFF9 |
                        | gone      | [2,3)                                         |
                        +-----------+-----------------------------------------------+


                        +-----------------------+
child                   | C1               cFF9 |
                        | [0,1)                 |
                        +-----------------------+

```


</details>


#### The referencing row starts later and ends with the referenced row

The mirror image of the previous arrangement.

##### The id changes and valid_at loses its end

```sql
UPDATE parent
  SET id = '[2,3)', valid_at = daterange('2019-01-01', '2023-01-01')
  WHERE id = '[1,2)';
```

**Before**

![The id changes and valid_at loses its end](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-fk-trailing-the-id-changes-and-valid-at-loses-its-end-before.png)

**After**

![The id changes and valid_at loses its end](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-fk-trailing-the-id-changes-and-valid-at-loses-its-end-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2024-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2024-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2024-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2024-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[2,3)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2022-01-01,2024-01-01)` | `[0,1)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------------------+
                        | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFFF |
                                                            | [1,2)                 |
                                                            +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------+-----------+
                        | P1                                       cFF9 | P1   cF99 |
                        | [2,3)                                         | gone      |
                        +-----------------------------------------------+-----------+


                                                            +-----------------------+
child                                                       | C1               cFF9 |
                                                            | [0,1)                 |
                                                            +-----------------------+

```


</details>


#### The referencing row spans two adjacent referenced rows

`P1` and `P2` share an `id`, so together they satisfy `C1`, and the
command only touches `P1`. This is the arrangement where a referencing
row can survive losing its half of the coverage — or fail to.

##### The id changes and the first referenced row loses its end

```sql
UPDATE parent
  SET id = '[2,3)', valid_at = daterange('2019-01-01', '2020-01-01')
  WHERE id = '[1,2)' AND valid_at @> '2020-01-01'::date;
```

**Before**

![The id changes and the first referenced row loses its end](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-fk-spans-two-pk-the-id-changes-and-the-first-referenced-row-loses-its-end-before.png)

**After**

![The id changes and the first referenced row loses its end](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-fk-spans-two-pk-the-id-changes-and-the-first-referenced-row-loses-its-end-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2021-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2021-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2021-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2021-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[2,3)` | `[2019-01-01,2020-01-01)` |
| `[1,2)` | `[2021-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | `[0,1)` |
| `[10,11)` | `[2021-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------+-----------------------------------+
                        | P1               cFFF | P2                           cFFF |
                        | [1,2)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------------------------------------------+
child                   | C1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------+-----------+-----------------------------------+
                        | P1   cFF9 | P1   cF99 | P2                           cFFF |
                        | [2,3)     | gone      | [1,2)                             |
                        +-----------+-----------+-----------------------------------+


                        +-----------------------+-----------------------------------+
child                   | C1a              cFF9 | C1b                          cFFF |
                        | [0,1)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+

```


</details>


#### Two referencing rows share one referenced row

Referential actions are statements against the referencing table, not
per-row fixups, so one command can reach several referencing rows and
the gap between them.

##### The id changes and valid_at shrinks into the gap

```sql
UPDATE parent
  SET id = '[2,3)', valid_at = daterange('2021-01-01', '2022-01-01')
  WHERE id = '[1,2)';
```

**Before**

![The id changes and valid_at shrinks into the gap](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-two-fk-rows-the-id-changes-and-valid-at-shrinks-into-the-gap-before.png)

**After**

![The id changes and valid_at shrinks into the gap](diagrams/on-update-set-default-commands-not-using-for-portion-of-changing-both-the-id-and-valid-at-two-fk-rows-the-id-changes-and-valid-at-shrinks-into-the-gap-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2018-01-01,2025-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[2,3)` | `[2021-01-01,2022-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | `[0,1)` |
| `[11,12)` | `[2022-01-01,2024-01-01)` | `[0,1)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------------------------------------------------------------------------------+
            | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFFF |           | C2               cFFF |
                        | [1,2)                 |           | [1,2)                 |
                        +-----------------------+           +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------------------------------+-----------+-----------------------------------+
            | P1                           cF99 | P1   cFF9 | P1                           cF99 |
            | gone                              | [2,3)     | gone                              |
            +-----------------------------------+-----------+-----------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFF9 |           | C2               cFF9 |
                        | [0,1)                 |           | [0,1)                 |
                        +-----------------------+           +-----------------------+

```


</details>


<a id="on-delete-no-action"></a>

## ON DELETE NO ACTION

As on update, `NO ACTION` only asks whether the references survived. A
plain `DELETE` takes the row's whole duration, so the answer depends
entirely on whether some other row with the same `id` covers the
referencing history. A `DELETE FOR PORTION OF` leaves the untargeted
history behind as leftovers, and those leftovers are exactly the
replacement rows the check looks for.


<a id="on-delete-no-action-commands-using-for-portion-of"></a>

### Commands using FOR PORTION OF

`FOR PORTION OF` deletes the targeted slice of the row and re-inserts
the rest as temporal leftovers. The action therefore applies to the
targeted history and nothing else — the enforced range is
`old.valid_at *` the target.


#### The referencing row's valid time matches the referenced row's

The simplest arrangement: one referenced row, one referencing row, the
same `valid_at`.

##### The portion covers the whole referenced row

Targeting the row's entire duration leaves no leftovers, so
this behaves like a plain delete.

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2019-01-01' TO '2023-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the whole referenced row](diagrams/on-delete-no-action-commands-using-for-portion-of-exact-the-portion-covers-the-whole-referenced-row-before.png)

**After** — unchanged, the statement rolled back

![The portion covers the whole referenced row](diagrams/on-delete-no-action-commands-using-for-portion-of-exact-the-portion-covers-the-whole-referenced-row-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2019-01-01,2023-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2023-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2023-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2023-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


</details>

##### The portion covers the middle of the referenced row

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2022-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the middle of the referenced row](diagrams/on-delete-no-action-commands-using-for-portion-of-exact-the-portion-covers-the-middle-of-the-referenced-row-before.png)

**After** — unchanged, the statement rolled back

![The portion covers the middle of the referenced row](diagrams/on-delete-no-action-commands-using-for-portion-of-exact-the-portion-covers-the-middle-of-the-referenced-row-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2019-01-01,2023-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2023-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2023-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2023-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


</details>

##### The portion covers the start of the referenced row

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2019-01-01' TO '2021-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the start of the referenced row](diagrams/on-delete-no-action-commands-using-for-portion-of-exact-the-portion-covers-the-start-of-the-referenced-row-before.png)

**After** — unchanged, the statement rolled back

![The portion covers the start of the referenced row](diagrams/on-delete-no-action-commands-using-for-portion-of-exact-the-portion-covers-the-start-of-the-referenced-row-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2019-01-01,2023-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2023-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2023-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2023-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


</details>

##### The portion misses the referenced row entirely

`FOR PORTION OF` adds an overlaps qualification to the scan, so
no row matches and nothing happens.

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2024-01-01' TO '2025-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion misses the referenced row entirely](diagrams/on-delete-no-action-commands-using-for-portion-of-exact-the-portion-misses-the-referenced-row-entirely-before.png)

**After** — unchanged

![The portion misses the referenced row entirely](diagrams/on-delete-no-action-commands-using-for-portion-of-exact-the-portion-misses-the-referenced-row-entirely-after.png)

Result: the referential action never runs. The FOR PORTION OF target does not overlap the row, so no row was deleted at all.

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


</details>


#### The referencing row's valid time is inside the referenced row's

The referenced row has history to spare on both sides, so a command can
reach history nobody references.

##### The portion covers the whole referencing row

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2023-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the whole referencing row](diagrams/on-delete-no-action-commands-using-for-portion-of-fk-inside-the-portion-covers-the-whole-referencing-row-before.png)

**After** — unchanged, the statement rolled back

![The portion covers the whole referencing row](diagrams/on-delete-no-action-commands-using-for-portion-of-fk-inside-the-portion-covers-the-whole-referencing-row-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2018-01-01,2025-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


</details>

##### The portion covers the start of the referencing row

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2019-01-01' TO '2021-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the start of the referencing row](diagrams/on-delete-no-action-commands-using-for-portion-of-fk-inside-the-portion-covers-the-start-of-the-referencing-row-before.png)

**After** — unchanged, the statement rolled back

![The portion covers the start of the referencing row](diagrams/on-delete-no-action-commands-using-for-portion-of-fk-inside-the-portion-covers-the-start-of-the-referencing-row-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2018-01-01,2025-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


</details>

##### The portion misses the referencing row

History is deleted, but only history nobody references.

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2023-01-01' TO '2025-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion misses the referencing row](diagrams/on-delete-no-action-commands-using-for-portion-of-fk-inside-the-portion-misses-the-referencing-row-before.png)

**After**

![The portion misses the referencing row](diagrams/on-delete-no-action-commands-using-for-portion-of-fk-inside-the-portion-misses-the-referencing-row-after.png)

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------+-----------------------+
parent      | P1                                                   cFFF | P1               cF99 |
            | [1,2)                                                     | gone                  |
            +-----------------------------------------------------------+-----------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


</details>


#### The referencing row starts with the referenced row and ends earlier

Only the referenced row's later history is unreferenced, which makes the
two ends behave differently.

##### The portion covers the end of the referencing row

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2022-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the end of the referencing row](diagrams/on-delete-no-action-commands-using-for-portion-of-fk-leading-the-portion-covers-the-end-of-the-referencing-row-before.png)

**After** — unchanged, the statement rolled back

![The portion covers the end of the referencing row](diagrams/on-delete-no-action-commands-using-for-portion-of-fk-leading-the-portion-covers-the-end-of-the-referencing-row-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2019-01-01,2024-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2024-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2024-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2024-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFFF |
                        | [1,2)                 |
                        +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFFF |
                        | [1,2)                 |
                        +-----------------------+

```


</details>


#### The referencing row starts later and ends with the referenced row

The mirror image of the previous arrangement.

##### The portion covers the start of the referencing row

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2023-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the start of the referencing row](diagrams/on-delete-no-action-commands-using-for-portion-of-fk-trailing-the-portion-covers-the-start-of-the-referencing-row-before.png)

**After** — unchanged, the statement rolled back

![The portion covers the start of the referencing row](diagrams/on-delete-no-action-commands-using-for-portion-of-fk-trailing-the-portion-covers-the-start-of-the-referencing-row-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2019-01-01,2024-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2024-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2024-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2024-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2022-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFFF |
                                                            | [1,2)                 |
                                                            +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFFF |
                                                            | [1,2)                 |
                                                            +-----------------------+

```


</details>


#### The referencing row spans two adjacent referenced rows

`P1` and `P2` share an `id`, so together they satisfy `C1`, and the
command only touches `P1`. This is the arrangement where a referencing
row can survive losing its half of the coverage — or fail to.

##### The portion covers the end of the first referenced row

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2021-01-01'
  WHERE id = '[1,2)' AND valid_at @> '2020-01-01'::date;
```

**Before**

![The portion covers the end of the first referenced row](diagrams/on-delete-no-action-commands-using-for-portion-of-fk-spans-two-pk-the-portion-covers-the-end-of-the-first-referenced-row-before.png)

**After** — unchanged, the statement rolled back

![The portion covers the end of the first referenced row](diagrams/on-delete-no-action-commands-using-for-portion-of-fk-spans-two-pk-the-portion-covers-the-end-of-the-first-referenced-row-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2019-01-01,2021-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2021-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2021-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2021-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2021-01-01)` |
| `[1,2)` | `[2021-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------+-----------------------------------+
parent                  | P1               cFFF | P2                           cFFF |
                        | [1,2)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------------------------------------------+
child                   | C1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------+-----------------------------------+
parent                  | P1               cFFF | P2                           cFFF |
                        | [1,2)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------------------------------------------+
child                   | C1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+

```


</details>


#### Two referencing rows share one referenced row

Referential actions are statements against the referencing table, not
per-row fixups, so one command can reach several referencing rows and
the gap between them.

##### The portion reaches both referencing rows and the gap

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2023-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion reaches both referencing rows and the gap](diagrams/on-delete-no-action-commands-using-for-portion-of-two-fk-rows-the-portion-reaches-both-referencing-rows-and-the-gap-before.png)

**After** — unchanged, the statement rolled back

![The portion reaches both referencing rows and the gap](diagrams/on-delete-no-action-commands-using-for-portion-of-two-fk-rows-the-portion-reaches-both-referencing-rows-and-the-gap-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2018-01-01,2025-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | `[1,2)` |
| `[11,12)` | `[2022-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFFF |           | C2               cFFF |
                        | [1,2)                 |           | [1,2)                 |
                        +-----------------------+           +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFFF |           | C2               cFFF |
                        | [1,2)                 |           | [1,2)                 |
                        +-----------------------+           +-----------------------+

```


</details>


<a id="on-delete-no-action-commands-not-using-for-portion-of"></a>

### Commands not using FOR PORTION OF

A plain `DELETE` takes the row's entire duration, so the enforced range
is the whole of `old.valid_at`.

A delete has no `SET` list, which is why this event has two subsections
where the update event has four.


#### The referencing row's valid time matches the referenced row's

The simplest arrangement: one referenced row, one referencing row, the
same `valid_at`.

##### The referenced row is deleted

```sql
DELETE FROM parent
  WHERE id = '[1,2)';
```

**Before**

![The referenced row is deleted](diagrams/on-delete-no-action-commands-not-using-for-portion-of-exact-the-referenced-row-is-deleted-before.png)

**After** — unchanged, the statement rolled back

![The referenced row is deleted](diagrams/on-delete-no-action-commands-not-using-for-portion-of-exact-the-referenced-row-is-deleted-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2019-01-01,2023-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2023-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2023-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2023-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


</details>


#### The referencing row's valid time is inside the referenced row's

The referenced row has history to spare on both sides, so a command can
reach history nobody references.

##### The referenced row is deleted

```sql
DELETE FROM parent
  WHERE id = '[1,2)';
```

**Before**

![The referenced row is deleted](diagrams/on-delete-no-action-commands-not-using-for-portion-of-fk-inside-the-referenced-row-is-deleted-before.png)

**After** — unchanged, the statement rolled back

![The referenced row is deleted](diagrams/on-delete-no-action-commands-not-using-for-portion-of-fk-inside-the-referenced-row-is-deleted-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2018-01-01,2025-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


</details>


#### The referencing row starts with the referenced row and ends earlier

Only the referenced row's later history is unreferenced, which makes the
two ends behave differently.

##### The referenced row is deleted

```sql
DELETE FROM parent
  WHERE id = '[1,2)';
```

**Before**

![The referenced row is deleted](diagrams/on-delete-no-action-commands-not-using-for-portion-of-fk-leading-the-referenced-row-is-deleted-before.png)

**After** — unchanged, the statement rolled back

![The referenced row is deleted](diagrams/on-delete-no-action-commands-not-using-for-portion-of-fk-leading-the-referenced-row-is-deleted-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2019-01-01,2024-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2024-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2024-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2024-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFFF |
                        | [1,2)                 |
                        +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFFF |
                        | [1,2)                 |
                        +-----------------------+

```


</details>


#### The referencing row starts later and ends with the referenced row

The mirror image of the previous arrangement.

##### The referenced row is deleted

```sql
DELETE FROM parent
  WHERE id = '[1,2)';
```

**Before**

![The referenced row is deleted](diagrams/on-delete-no-action-commands-not-using-for-portion-of-fk-trailing-the-referenced-row-is-deleted-before.png)

**After** — unchanged, the statement rolled back

![The referenced row is deleted](diagrams/on-delete-no-action-commands-not-using-for-portion-of-fk-trailing-the-referenced-row-is-deleted-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2019-01-01,2024-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2024-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2024-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2024-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2022-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFFF |
                                                            | [1,2)                 |
                                                            +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFFF |
                                                            | [1,2)                 |
                                                            +-----------------------+

```


</details>


#### The referencing row spans two adjacent referenced rows

`P1` and `P2` share an `id`, so together they satisfy `C1`, and the
command only touches `P1`. This is the arrangement where a referencing
row can survive losing its half of the coverage — or fail to.

##### The first referenced row is deleted

```sql
DELETE FROM parent
  WHERE id = '[1,2)' AND valid_at @> '2020-01-01'::date;
```

**Before**

![The first referenced row is deleted](diagrams/on-delete-no-action-commands-not-using-for-portion-of-fk-spans-two-pk-the-first-referenced-row-is-deleted-before.png)

**After** — unchanged, the statement rolled back

![The first referenced row is deleted](diagrams/on-delete-no-action-commands-not-using-for-portion-of-fk-spans-two-pk-the-first-referenced-row-is-deleted-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2019-01-01,2021-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2021-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2021-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2021-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2021-01-01)` |
| `[1,2)` | `[2021-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------+-----------------------------------+
parent                  | P1               cFFF | P2                           cFFF |
                        | [1,2)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------------------------------------------+
child                   | C1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------+-----------------------------------+
parent                  | P1               cFFF | P2                           cFFF |
                        | [1,2)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------------------------------------------+
child                   | C1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+

```


</details>


#### Two referencing rows share one referenced row

Referential actions are statements against the referencing table, not
per-row fixups, so one command can reach several referencing rows and
the gap between them.

##### The referenced row is deleted

```sql
DELETE FROM parent
  WHERE id = '[1,2)';
```

**Before**

![The referenced row is deleted](diagrams/on-delete-no-action-commands-not-using-for-portion-of-two-fk-rows-the-referenced-row-is-deleted-before.png)

**After** — unchanged, the statement rolled back

![The referenced row is deleted](diagrams/on-delete-no-action-commands-not-using-for-portion-of-two-fk-rows-the-referenced-row-is-deleted-after.png)

Result: **error**, and the whole statement rolls back.

```text
ERROR:  update or delete on table "parent" violates foreign key constraint "child_fk" on table "child"
DETAIL:  Key (id, valid_at)=([1,2), [2018-01-01,2025-01-01)) is still referenced from table "child".
```

The trigger checks:

```sql
SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | `[1,2)` |
| `[11,12)` | `[2022-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFFF |           | C2               cFFF |
                        | [1,2)                 |           | [1,2)                 |
                        +-----------------------+           +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFFF |           | C2               cFFF |
                        | [1,2)                 |           | [1,2)                 |
                        +-----------------------+           +-----------------------+

```


</details>


<a id="on-delete-cascade"></a>

## ON DELETE CASCADE

On delete there is no kept history and no new key, so `CASCADE` reduces
to one statement: delete the enforced range from the referencing rows.

Note what that does *not* do. It deletes history, not rows. A referencing
row that reaches beyond the deleted duration keeps the rest of itself,
and one that straddled it comes back as two rows.


<a id="on-delete-cascade-commands-using-for-portion-of"></a>

### Commands using FOR PORTION OF

`FOR PORTION OF` deletes the targeted slice of the row and re-inserts
the rest as temporal leftovers. The action therefore applies to the
targeted history and nothing else — the enforced range is
`old.valid_at *` the target.


#### The referencing row's valid time matches the referenced row's

The simplest arrangement: one referenced row, one referencing row, the
same `valid_at`.

##### The portion covers the whole referenced row

Targeting the row's entire duration leaves no leftovers, so
this behaves like a plain delete.

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2019-01-01' TO '2023-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the whole referenced row](diagrams/on-delete-cascade-commands-using-for-portion-of-exact-the-portion-covers-the-whole-referenced-row-before.png)

**After**

![The portion covers the whole referenced row](diagrams/on-delete-cascade-commands-using-for-portion-of-exact-the-portion-covers-the-whole-referenced-row-after.png)

The trigger runs:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2023-01-01)')
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

_(no rows)_


`child`:

_(no rows)_


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cF99 |
                        | gone                                          |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cF99 |
                        | gone                                          |
                        +-----------------------------------------------+

```


</details>

##### The portion covers the middle of the referenced row

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2022-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the middle of the referenced row](diagrams/on-delete-cascade-commands-using-for-portion-of-exact-the-portion-covers-the-middle-of-the-referenced-row-before.png)

**After**

![The portion covers the middle of the referenced row](diagrams/on-delete-cascade-commands-using-for-portion-of-exact-the-portion-covers-the-middle-of-the-referenced-row-after.png)

The trigger runs:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2022-01-01)')
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2020-01-01)` |
| `[1,2)` | `[2022-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | `[1,2)` |
| `[10,11)` | `[2022-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------+-----------------------+-----------+
parent                  | P1a  cFFF | P1               cF99 | P1b  cFFF |
                        | [1,2)     | gone                  | [1,2)     |
                        +-----------+-----------------------+-----------+


                        +-----------+-----------------------+-----------+
child                   | C1a  cFFF | C1               cF99 | C1b  cFFF |
                        | [1,2)     | gone                  | [1,2)     |
                        +-----------+-----------------------+-----------+

```


</details>

##### The portion covers the start of the referenced row

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2019-01-01' TO '2021-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the start of the referenced row](diagrams/on-delete-cascade-commands-using-for-portion-of-exact-the-portion-covers-the-start-of-the-referenced-row-before.png)

**After**

![The portion covers the start of the referenced row](diagrams/on-delete-cascade-commands-using-for-portion-of-exact-the-portion-covers-the-start-of-the-referenced-row-after.png)

The trigger runs:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2021-01-01)')
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2021-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2021-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------+-----------------------+
parent                  | P1               cF99 | P1               cFFF |
                        | gone                  | [1,2)                 |
                        +-----------------------+-----------------------+


                        +-----------------------+-----------------------+
child                   | C1               cF99 | C1               cFFF |
                        | gone                  | [1,2)                 |
                        +-----------------------+-----------------------+

```


</details>

##### The portion misses the referenced row entirely

`FOR PORTION OF` adds an overlaps qualification to the scan, so
no row matches and nothing happens.

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2024-01-01' TO '2025-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion misses the referenced row entirely](diagrams/on-delete-cascade-commands-using-for-portion-of-exact-the-portion-misses-the-referenced-row-entirely-before.png)

**After** — unchanged

![The portion misses the referenced row entirely](diagrams/on-delete-cascade-commands-using-for-portion-of-exact-the-portion-misses-the-referenced-row-entirely-after.png)

Result: the referential action never runs. The FOR PORTION OF target does not overlap the row, so no row was deleted at all.

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


</details>


#### The referencing row's valid time is inside the referenced row's

The referenced row has history to spare on both sides, so a command can
reach history nobody references.

##### The portion covers the whole referencing row

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2023-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the whole referencing row](diagrams/on-delete-cascade-commands-using-for-portion-of-fk-inside-the-portion-covers-the-whole-referencing-row-before.png)

**After**

![The portion covers the whole referencing row](diagrams/on-delete-cascade-commands-using-for-portion-of-fk-inside-the-portion-covers-the-whole-referencing-row-after.png)

The trigger runs:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2023-01-01)')
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2020-01-01)` |
| `[1,2)` | `[2023-01-01,2025-01-01)` |


`child`:

_(no rows)_


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------+-----------------------------------+-----------------------+
parent      | P1a              cFFF | P1                           cF99 | P1b              cFFF |
            | [1,2)                 | gone                              | [1,2)                 |
            +-----------------------+-----------------------------------+-----------------------+


                                    +-----------------------------------+
child                               | C1                           cF99 |
                                    | gone                              |
                                    +-----------------------------------+

```


</details>

##### The portion covers the start of the referencing row

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2019-01-01' TO '2021-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the start of the referencing row](diagrams/on-delete-cascade-commands-using-for-portion-of-fk-inside-the-portion-covers-the-start-of-the-referencing-row-before.png)

**After**

![The portion covers the start of the referencing row](diagrams/on-delete-cascade-commands-using-for-portion-of-fk-inside-the-portion-covers-the-start-of-the-referencing-row-after.png)

The trigger runs:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2021-01-01)')
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2019-01-01)` |
| `[1,2)` | `[2021-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2021-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------+-----------------------+-----------------------------------------------+
parent      | P1a  cFFF | P1               cF99 | P1b                                      cFFF |
            | [1,2)     | gone                  | [1,2)                                         |
            +-----------+-----------------------+-----------------------------------------------+


                                    +-----------+-----------------------+
child                               | C1   cF99 | C1               cFFF |
                                    | gone      | [1,2)                 |
                                    +-----------+-----------------------+

```


</details>

##### The portion misses the referencing row

History is deleted, but only history nobody references.

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2023-01-01' TO '2025-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion misses the referencing row](diagrams/on-delete-cascade-commands-using-for-portion-of-fk-inside-the-portion-misses-the-referencing-row-before.png)

**After**

![The portion misses the referencing row](diagrams/on-delete-cascade-commands-using-for-portion-of-fk-inside-the-portion-misses-the-referencing-row-after.png)

The trigger runs:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2023-01-01,2025-01-01)')
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------+-----------------------+
parent      | P1                                                   cFFF | P1               cF99 |
            | [1,2)                                                     | gone                  |
            +-----------------------------------------------------------+-----------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


</details>


#### The referencing row starts with the referenced row and ends earlier

Only the referenced row's later history is unreferenced, which makes the
two ends behave differently.

##### The portion covers the end of the referencing row

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2022-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the end of the referencing row](diagrams/on-delete-cascade-commands-using-for-portion-of-fk-leading-the-portion-covers-the-end-of-the-referencing-row-before.png)

**After**

![The portion covers the end of the referencing row](diagrams/on-delete-cascade-commands-using-for-portion-of-fk-leading-the-portion-covers-the-end-of-the-referencing-row-after.png)

The trigger runs:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2022-01-01)')
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2020-01-01)` |
| `[1,2)` | `[2022-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFFF |
                        | [1,2)                 |
                        +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------+-----------------------+-----------------------+
parent                  | P1a  cFFF | P1               cF99 | P1b              cFFF |
                        | [1,2)     | gone                  | [1,2)                 |
                        +-----------+-----------------------+-----------------------+


                        +-----------+-----------+
child                   | C1   cFFF | C1   cF99 |
                        | [1,2)     | gone      |
                        +-----------+-----------+

```


</details>


#### The referencing row starts later and ends with the referenced row

The mirror image of the previous arrangement.

##### The portion covers the start of the referencing row

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2023-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the start of the referencing row](diagrams/on-delete-cascade-commands-using-for-portion-of-fk-trailing-the-portion-covers-the-start-of-the-referencing-row-before.png)

**After**

![The portion covers the start of the referencing row](diagrams/on-delete-cascade-commands-using-for-portion-of-fk-trailing-the-portion-covers-the-start-of-the-referencing-row-after.png)

The trigger runs:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2023-01-01)')
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2020-01-01)` |
| `[1,2)` | `[2023-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2023-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFFF |
                                                            | [1,2)                 |
                                                            +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------+-----------------------------------+-----------+
parent                  | P1a  cFFF | P1                           cF99 | P1b  cFFF |
                        | [1,2)     | gone                              | [1,2)     |
                        +-----------+-----------------------------------+-----------+


                                                            +-----------+-----------+
child                                                       | C1   cF99 | C1   cFFF |
                                                            | gone      | [1,2)     |
                                                            +-----------+-----------+

```


</details>


#### The referencing row spans two adjacent referenced rows

`P1` and `P2` share an `id`, so together they satisfy `C1`, and the
command only touches `P1`. This is the arrangement where a referencing
row can survive losing its half of the coverage — or fail to.

##### The portion covers the end of the first referenced row

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2021-01-01'
  WHERE id = '[1,2)' AND valid_at @> '2020-01-01'::date;
```

**Before**

![The portion covers the end of the first referenced row](diagrams/on-delete-cascade-commands-using-for-portion-of-fk-spans-two-pk-the-portion-covers-the-end-of-the-first-referenced-row-before.png)

**After**

![The portion covers the end of the first referenced row](diagrams/on-delete-cascade-commands-using-for-portion-of-fk-spans-two-pk-the-portion-covers-the-end-of-the-first-referenced-row-after.png)

The trigger runs:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2021-01-01)')
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2020-01-01)` |
| `[1,2)` | `[2021-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | `[1,2)` |
| `[10,11)` | `[2021-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------+-----------------------------------+
parent                  | P1               cFFF | P2                           cFFF |
                        | [1,2)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------------------------------------------+
child                   | C1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------+-----------+-----------------------------------+
parent                  | P1   cFFF | P1   cF99 | P2                           cFFF |
                        | [1,2)     | gone      | [1,2)                             |
                        +-----------+-----------+-----------------------------------+


                        +-----------+-----------+-----------------------------------+
child                   | C1a  cFFF | C1   cF99 | C1b                          cFFF |
                        | [1,2)     | gone      | [1,2)                             |
                        +-----------+-----------+-----------------------------------+

```


</details>


#### Two referencing rows share one referenced row

Referential actions are statements against the referencing table, not
per-row fixups, so one command can reach several referencing rows and
the gap between them.

##### The portion reaches both referencing rows and the gap

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2023-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion reaches both referencing rows and the gap](diagrams/on-delete-cascade-commands-using-for-portion-of-two-fk-rows-the-portion-reaches-both-referencing-rows-and-the-gap-before.png)

**After**

![The portion reaches both referencing rows and the gap](diagrams/on-delete-cascade-commands-using-for-portion-of-two-fk-rows-the-portion-reaches-both-referencing-rows-and-the-gap-after.png)

The trigger runs:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2023-01-01)')
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2020-01-01)` |
| `[1,2)` | `[2023-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | `[1,2)` |
| `[11,12)` | `[2023-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFFF |           | C2               cFFF |
                        | [1,2)                 |           | [1,2)                 |
                        +-----------------------+           +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------+-----------------------------------+-----------------------+
parent      | P1a              cFFF | P1                           cF99 | P1b              cFFF |
            | [1,2)                 | gone                              | [1,2)                 |
            +-----------------------+-----------------------------------+-----------------------+


                        +-----------+-----------+           +-----------+-----------+
child                   | C1   cFFF | C1   cF99 |           | C2   cF99 | C2   cFFF |
                        | [1,2)     | gone      |           | gone      | [1,2)     |
                        +-----------+-----------+           +-----------+-----------+

```


</details>


<a id="on-delete-cascade-commands-not-using-for-portion-of"></a>

### Commands not using FOR PORTION OF

A plain `DELETE` takes the row's entire duration, so the enforced range
is the whole of `old.valid_at`.

A delete has no `SET` list, which is why this event has two subsections
where the update event has four.


#### The referencing row's valid time matches the referenced row's

The simplest arrangement: one referenced row, one referencing row, the
same `valid_at`.

##### The referenced row is deleted

```sql
DELETE FROM parent
  WHERE id = '[1,2)';
```

**Before**

![The referenced row is deleted](diagrams/on-delete-cascade-commands-not-using-for-portion-of-exact-the-referenced-row-is-deleted-before.png)

**After**

![The referenced row is deleted](diagrams/on-delete-cascade-commands-not-using-for-portion-of-exact-the-referenced-row-is-deleted-after.png)

The trigger runs:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2023-01-01)')
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

_(no rows)_


`child`:

_(no rows)_


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cF99 |
                        | gone                                          |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cF99 |
                        | gone                                          |
                        +-----------------------------------------------+

```


</details>


#### The referencing row's valid time is inside the referenced row's

The referenced row has history to spare on both sides, so a command can
reach history nobody references.

##### The referenced row is deleted

```sql
DELETE FROM parent
  WHERE id = '[1,2)';
```

**Before**

![The referenced row is deleted](diagrams/on-delete-cascade-commands-not-using-for-portion-of-fk-inside-the-referenced-row-is-deleted-before.png)

**After**

![The referenced row is deleted](diagrams/on-delete-cascade-commands-not-using-for-portion-of-fk-inside-the-referenced-row-is-deleted-after.png)

The trigger runs:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2018-01-01,2025-01-01)')
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

_(no rows)_


`child`:

_(no rows)_


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cF99 |
            | gone                                                                              |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cF99 |
                                    | gone                              |
                                    +-----------------------------------+

```


</details>


#### The referencing row starts with the referenced row and ends earlier

Only the referenced row's later history is unreferenced, which makes the
two ends behave differently.

##### The referenced row is deleted

```sql
DELETE FROM parent
  WHERE id = '[1,2)';
```

**Before**

![The referenced row is deleted](diagrams/on-delete-cascade-commands-not-using-for-portion-of-fk-leading-the-referenced-row-is-deleted-before.png)

**After**

![The referenced row is deleted](diagrams/on-delete-cascade-commands-not-using-for-portion-of-fk-leading-the-referenced-row-is-deleted-after.png)

The trigger runs:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2024-01-01)')
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

_(no rows)_


`child`:

_(no rows)_


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFFF |
                        | [1,2)                 |
                        +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cF99 |
                        | gone                                                      |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cF99 |
                        | gone                  |
                        +-----------------------+

```


</details>


#### The referencing row starts later and ends with the referenced row

The mirror image of the previous arrangement.

##### The referenced row is deleted

```sql
DELETE FROM parent
  WHERE id = '[1,2)';
```

**Before**

![The referenced row is deleted](diagrams/on-delete-cascade-commands-not-using-for-portion-of-fk-trailing-the-referenced-row-is-deleted-before.png)

**After**

![The referenced row is deleted](diagrams/on-delete-cascade-commands-not-using-for-portion-of-fk-trailing-the-referenced-row-is-deleted-after.png)

The trigger runs:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2024-01-01)')
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

_(no rows)_


`child`:

_(no rows)_


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFFF |
                                                            | [1,2)                 |
                                                            +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cF99 |
                        | gone                                                      |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cF99 |
                                                            | gone                  |
                                                            +-----------------------+

```


</details>


#### The referencing row spans two adjacent referenced rows

`P1` and `P2` share an `id`, so together they satisfy `C1`, and the
command only touches `P1`. This is the arrangement where a referencing
row can survive losing its half of the coverage — or fail to.

##### The first referenced row is deleted

```sql
DELETE FROM parent
  WHERE id = '[1,2)' AND valid_at @> '2020-01-01'::date;
```

**Before**

![The first referenced row is deleted](diagrams/on-delete-cascade-commands-not-using-for-portion-of-fk-spans-two-pk-the-first-referenced-row-is-deleted-before.png)

**After**

![The first referenced row is deleted](diagrams/on-delete-cascade-commands-not-using-for-portion-of-fk-spans-two-pk-the-first-referenced-row-is-deleted-after.png)

The trigger runs:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2021-01-01)')
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2021-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2021-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------+-----------------------------------+
parent                  | P1               cFFF | P2                           cFFF |
                        | [1,2)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------------------------------------------+
child                   | C1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------+-----------------------------------+
parent                  | P1               cF99 | P2                           cFFF |
                        | gone                  | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------+-----------------------------------+
child                   | C1               cF99 | C1                           cFFF |
                        | gone                  | [1,2)                             |
                        +-----------------------+-----------------------------------+

```


</details>


#### Two referencing rows share one referenced row

Referential actions are statements against the referencing table, not
per-row fixups, so one command can reach several referencing rows and
the gap between them.

##### The referenced row is deleted

```sql
DELETE FROM parent
  WHERE id = '[1,2)';
```

**Before**

![The referenced row is deleted](diagrams/on-delete-cascade-commands-not-using-for-portion-of-two-fk-rows-the-referenced-row-is-deleted-before.png)

**After**

![The referenced row is deleted](diagrams/on-delete-cascade-commands-not-using-for-portion-of-two-fk-rows-the-referenced-row-is-deleted-after.png)

The trigger runs:

```sql
DELETE FROM ONLY child
  FOR PORTION OF valid_at ('[2018-01-01,2025-01-01)')
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

_(no rows)_


`child`:

_(no rows)_


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFFF |           | C2               cFFF |
                        | [1,2)                 |           | [1,2)                 |
                        +-----------------------+           +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cF99 |
            | gone                                                                              |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cF99 |           | C2               cF99 |
                        | gone                  |           | gone                  |
                        +-----------------------+           +-----------------------+

```


</details>


<a id="on-delete-set-null"></a>

## ON DELETE SET NULL

A delete has no kept history, so `SET NULL` always targets the whole
enforced range: the deleted duration, trimmed by `FOR PORTION OF` if the
statement had one. The referencing rows keep their history and lose their
reference over exactly that span.


<a id="on-delete-set-null-commands-using-for-portion-of"></a>

### Commands using FOR PORTION OF

`FOR PORTION OF` deletes the targeted slice of the row and re-inserts
the rest as temporal leftovers. The action therefore applies to the
targeted history and nothing else — the enforced range is
`old.valid_at *` the target.


#### The referencing row's valid time matches the referenced row's

The simplest arrangement: one referenced row, one referencing row, the
same `valid_at`.

##### The portion covers the whole referenced row

Targeting the row's entire duration leaves no leftovers, so
this behaves like a plain delete.

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2019-01-01' TO '2023-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the whole referenced row](diagrams/on-delete-set-null-commands-using-for-portion-of-exact-the-portion-covers-the-whole-referenced-row-before.png)

**After**

![The portion covers the whole referenced row](diagrams/on-delete-set-null-commands-using-for-portion-of-exact-the-portion-covers-the-whole-referenced-row-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2023-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

_(no rows)_


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | NULL |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cF99 |
                        | gone                                          |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFF9 |
                        | NULL                                          |
                        +-----------------------------------------------+

```


</details>

##### The portion covers the middle of the referenced row

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2022-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the middle of the referenced row](diagrams/on-delete-set-null-commands-using-for-portion-of-exact-the-portion-covers-the-middle-of-the-referenced-row-before.png)

**After**

![The portion covers the middle of the referenced row](diagrams/on-delete-set-null-commands-using-for-portion-of-exact-the-portion-covers-the-middle-of-the-referenced-row-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2022-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2020-01-01)` |
| `[1,2)` | `[2022-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | `[1,2)` |
| `[10,11)` | `[2020-01-01,2022-01-01)` | NULL |
| `[10,11)` | `[2022-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------+-----------------------+-----------+
parent                  | P1a  cFFF | P1               cF99 | P1b  cFFF |
                        | [1,2)     | gone                  | [1,2)     |
                        +-----------+-----------------------+-----------+


                        +-----------+-----------------------+-----------+
child                   | C1a  cFFF | C1b              cFF9 | C1c  cFFF |
                        | [1,2)     | NULL                  | [1,2)     |
                        +-----------+-----------------------+-----------+

```


</details>

##### The portion covers the start of the referenced row

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2019-01-01' TO '2021-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the start of the referenced row](diagrams/on-delete-set-null-commands-using-for-portion-of-exact-the-portion-covers-the-start-of-the-referenced-row-before.png)

**After**

![The portion covers the start of the referenced row](diagrams/on-delete-set-null-commands-using-for-portion-of-exact-the-portion-covers-the-start-of-the-referenced-row-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2021-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2021-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | NULL |
| `[10,11)` | `[2021-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------+-----------------------+
parent                  | P1               cF99 | P1               cFFF |
                        | gone                  | [1,2)                 |
                        +-----------------------+-----------------------+


                        +-----------------------+-----------------------+
child                   | C1a              cFF9 | C1b              cFFF |
                        | NULL                  | [1,2)                 |
                        +-----------------------+-----------------------+

```


</details>

##### The portion misses the referenced row entirely

`FOR PORTION OF` adds an overlaps qualification to the scan, so
no row matches and nothing happens.

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2024-01-01' TO '2025-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion misses the referenced row entirely](diagrams/on-delete-set-null-commands-using-for-portion-of-exact-the-portion-misses-the-referenced-row-entirely-before.png)

**After** — unchanged

![The portion misses the referenced row entirely](diagrams/on-delete-set-null-commands-using-for-portion-of-exact-the-portion-misses-the-referenced-row-entirely-after.png)

Result: the referential action never runs. The FOR PORTION OF target does not overlap the row, so no row was deleted at all.

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


</details>


#### The referencing row's valid time is inside the referenced row's

The referenced row has history to spare on both sides, so a command can
reach history nobody references.

##### The portion covers the whole referencing row

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2023-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the whole referencing row](diagrams/on-delete-set-null-commands-using-for-portion-of-fk-inside-the-portion-covers-the-whole-referencing-row-before.png)

**After**

![The portion covers the whole referencing row](diagrams/on-delete-set-null-commands-using-for-portion-of-fk-inside-the-portion-covers-the-whole-referencing-row-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2023-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2020-01-01)` |
| `[1,2)` | `[2023-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2023-01-01)` | NULL |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------+-----------------------------------+-----------------------+
parent      | P1a              cFFF | P1                           cF99 | P1b              cFFF |
            | [1,2)                 | gone                              | [1,2)                 |
            +-----------------------+-----------------------------------+-----------------------+


                                    +-----------------------------------+
child                               | C1                           cFF9 |
                                    | NULL                              |
                                    +-----------------------------------+

```


</details>

##### The portion covers the start of the referencing row

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2019-01-01' TO '2021-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the start of the referencing row](diagrams/on-delete-set-null-commands-using-for-portion-of-fk-inside-the-portion-covers-the-start-of-the-referencing-row-before.png)

**After**

![The portion covers the start of the referencing row](diagrams/on-delete-set-null-commands-using-for-portion-of-fk-inside-the-portion-covers-the-start-of-the-referencing-row-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2021-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2019-01-01)` |
| `[1,2)` | `[2021-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2021-01-01)` | NULL |
| `[10,11)` | `[2021-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------+-----------------------+-----------------------------------------------+
parent      | P1a  cFFF | P1               cF99 | P1b                                      cFFF |
            | [1,2)     | gone                  | [1,2)                                         |
            +-----------+-----------------------+-----------------------------------------------+


                                    +-----------+-----------------------+
child                               | C1a  cFF9 | C1b              cFFF |
                                    | NULL      | [1,2)                 |
                                    +-----------+-----------------------+

```


</details>

##### The portion misses the referencing row

History is deleted, but only history nobody references.

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2023-01-01' TO '2025-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion misses the referencing row](diagrams/on-delete-set-null-commands-using-for-portion-of-fk-inside-the-portion-misses-the-referencing-row-before.png)

**After**

![The portion misses the referencing row](diagrams/on-delete-set-null-commands-using-for-portion-of-fk-inside-the-portion-misses-the-referencing-row-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2023-01-01,2025-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------+-----------------------+
parent      | P1                                                   cFFF | P1               cF99 |
            | [1,2)                                                     | gone                  |
            +-----------------------------------------------------------+-----------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


</details>


#### The referencing row starts with the referenced row and ends earlier

Only the referenced row's later history is unreferenced, which makes the
two ends behave differently.

##### The portion covers the end of the referencing row

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2022-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the end of the referencing row](diagrams/on-delete-set-null-commands-using-for-portion-of-fk-leading-the-portion-covers-the-end-of-the-referencing-row-before.png)

**After**

![The portion covers the end of the referencing row](diagrams/on-delete-set-null-commands-using-for-portion-of-fk-leading-the-portion-covers-the-end-of-the-referencing-row-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2022-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2020-01-01)` |
| `[1,2)` | `[2022-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | `[1,2)` |
| `[10,11)` | `[2020-01-01,2021-01-01)` | NULL |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFFF |
                        | [1,2)                 |
                        +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------+-----------------------+-----------------------+
parent                  | P1a  cFFF | P1               cF99 | P1b              cFFF |
                        | [1,2)     | gone                  | [1,2)                 |
                        +-----------+-----------------------+-----------------------+


                        +-----------+-----------+
child                   | C1a  cFFF | C1b  cFF9 |
                        | [1,2)     | NULL      |
                        +-----------+-----------+

```


</details>


#### The referencing row starts later and ends with the referenced row

The mirror image of the previous arrangement.

##### The portion covers the start of the referencing row

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2023-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the start of the referencing row](diagrams/on-delete-set-null-commands-using-for-portion-of-fk-trailing-the-portion-covers-the-start-of-the-referencing-row-before.png)

**After**

![The portion covers the start of the referencing row](diagrams/on-delete-set-null-commands-using-for-portion-of-fk-trailing-the-portion-covers-the-start-of-the-referencing-row-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2023-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2020-01-01)` |
| `[1,2)` | `[2023-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2022-01-01,2023-01-01)` | NULL |
| `[10,11)` | `[2023-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFFF |
                                                            | [1,2)                 |
                                                            +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------+-----------------------------------+-----------+
parent                  | P1a  cFFF | P1                           cF99 | P1b  cFFF |
                        | [1,2)     | gone                              | [1,2)     |
                        +-----------+-----------------------------------+-----------+


                                                            +-----------+-----------+
child                                                       | C1a  cFF9 | C1b  cFFF |
                                                            | NULL      | [1,2)     |
                                                            +-----------+-----------+

```


</details>


#### The referencing row spans two adjacent referenced rows

`P1` and `P2` share an `id`, so together they satisfy `C1`, and the
command only touches `P1`. This is the arrangement where a referencing
row can survive losing its half of the coverage — or fail to.

##### The portion covers the end of the first referenced row

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2021-01-01'
  WHERE id = '[1,2)' AND valid_at @> '2020-01-01'::date;
```

**Before**

![The portion covers the end of the first referenced row](diagrams/on-delete-set-null-commands-using-for-portion-of-fk-spans-two-pk-the-portion-covers-the-end-of-the-first-referenced-row-before.png)

**After**

![The portion covers the end of the first referenced row](diagrams/on-delete-set-null-commands-using-for-portion-of-fk-spans-two-pk-the-portion-covers-the-end-of-the-first-referenced-row-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2021-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2019-01-01,2020-01-01)` |
| `[1,2)` | `[2021-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | `[1,2)` |
| `[10,11)` | `[2020-01-01,2021-01-01)` | NULL |
| `[10,11)` | `[2021-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------+-----------------------------------+
parent                  | P1               cFFF | P2                           cFFF |
                        | [1,2)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------------------------------------------+
child                   | C1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------+-----------+-----------------------------------+
parent                  | P1   cFFF | P1   cF99 | P2                           cFFF |
                        | [1,2)     | gone      | [1,2)                             |
                        +-----------+-----------+-----------------------------------+


                        +-----------+-----------+-----------------------------------+
child                   | C1a  cFFF | C1b  cFF9 | C1c                          cFFF |
                        | [1,2)     | NULL      | [1,2)                             |
                        +-----------+-----------+-----------------------------------+

```


</details>


#### Two referencing rows share one referenced row

Referential actions are statements against the referencing table, not
per-row fixups, so one command can reach several referencing rows and
the gap between them.

##### The portion reaches both referencing rows and the gap

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2023-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion reaches both referencing rows and the gap](diagrams/on-delete-set-null-commands-using-for-portion-of-two-fk-rows-the-portion-reaches-both-referencing-rows-and-the-gap-before.png)

**After**

![The portion reaches both referencing rows and the gap](diagrams/on-delete-set-null-commands-using-for-portion-of-two-fk-rows-the-portion-reaches-both-referencing-rows-and-the-gap-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2023-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2018-01-01,2020-01-01)` |
| `[1,2)` | `[2023-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | `[1,2)` |
| `[10,11)` | `[2020-01-01,2021-01-01)` | NULL |
| `[11,12)` | `[2022-01-01,2023-01-01)` | NULL |
| `[11,12)` | `[2023-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFFF |           | C2               cFFF |
                        | [1,2)                 |           | [1,2)                 |
                        +-----------------------+           +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------+-----------------------------------+-----------------------+
parent      | P1a              cFFF | P1                           cF99 | P1b              cFFF |
            | [1,2)                 | gone                              | [1,2)                 |
            +-----------------------+-----------------------------------+-----------------------+


                        +-----------+-----------+           +-----------+-----------+
child                   | C1a  cFFF | C1b  cFF9 |           | C2a  cFF9 | C2b  cFFF |
                        | [1,2)     | NULL      |           | NULL      | [1,2)     |
                        +-----------+-----------+           +-----------+-----------+

```


</details>


<a id="on-delete-set-null-commands-not-using-for-portion-of"></a>

### Commands not using FOR PORTION OF

A plain `DELETE` takes the row's entire duration, so the enforced range
is the whole of `old.valid_at`.

A delete has no `SET` list, which is why this event has two subsections
where the update event has four.


#### The referencing row's valid time matches the referenced row's

The simplest arrangement: one referenced row, one referencing row, the
same `valid_at`.

##### The referenced row is deleted

```sql
DELETE FROM parent
  WHERE id = '[1,2)';
```

**Before**

![The referenced row is deleted](diagrams/on-delete-set-null-commands-not-using-for-portion-of-exact-the-referenced-row-is-deleted-before.png)

**After**

![The referenced row is deleted](diagrams/on-delete-set-null-commands-not-using-for-portion-of-exact-the-referenced-row-is-deleted-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2023-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

_(no rows)_


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | NULL |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------+
parent                  | P1                                       cF99 |
                        | gone                                          |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFF9 |
                        | NULL                                          |
                        +-----------------------------------------------+

```


</details>


#### The referencing row's valid time is inside the referenced row's

The referenced row has history to spare on both sides, so a command can
reach history nobody references.

##### The referenced row is deleted

```sql
DELETE FROM parent
  WHERE id = '[1,2)';
```

**Before**

![The referenced row is deleted](diagrams/on-delete-set-null-commands-not-using-for-portion-of-fk-inside-the-referenced-row-is-deleted-before.png)

**After**

![The referenced row is deleted](diagrams/on-delete-set-null-commands-not-using-for-portion-of-fk-inside-the-referenced-row-is-deleted-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2018-01-01,2025-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

_(no rows)_


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2023-01-01)` | NULL |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cF99 |
            | gone                                                                              |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFF9 |
                                    | NULL                              |
                                    +-----------------------------------+

```


</details>


#### The referencing row starts with the referenced row and ends earlier

Only the referenced row's later history is unreferenced, which makes the
two ends behave differently.

##### The referenced row is deleted

```sql
DELETE FROM parent
  WHERE id = '[1,2)';
```

**Before**

![The referenced row is deleted](diagrams/on-delete-set-null-commands-not-using-for-portion-of-fk-leading-the-referenced-row-is-deleted-before.png)

**After**

![The referenced row is deleted](diagrams/on-delete-set-null-commands-not-using-for-portion-of-fk-leading-the-referenced-row-is-deleted-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2024-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

_(no rows)_


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | NULL |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFFF |
                        | [1,2)                 |
                        +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cF99 |
                        | gone                                                      |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFF9 |
                        | NULL                  |
                        +-----------------------+

```


</details>


#### The referencing row starts later and ends with the referenced row

The mirror image of the previous arrangement.

##### The referenced row is deleted

```sql
DELETE FROM parent
  WHERE id = '[1,2)';
```

**Before**

![The referenced row is deleted](diagrams/on-delete-set-null-commands-not-using-for-portion-of-fk-trailing-the-referenced-row-is-deleted-before.png)

**After**

![The referenced row is deleted](diagrams/on-delete-set-null-commands-not-using-for-portion-of-fk-trailing-the-referenced-row-is-deleted-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2024-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

_(no rows)_


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2022-01-01,2024-01-01)` | NULL |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFFF |
                                                            | [1,2)                 |
                                                            +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------------------------------------------+
parent                  | P1                                                   cF99 |
                        | gone                                                      |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFF9 |
                                                            | NULL                  |
                                                            +-----------------------+

```


</details>


#### The referencing row spans two adjacent referenced rows

`P1` and `P2` share an `id`, so together they satisfy `C1`, and the
command only touches `P1`. This is the arrangement where a referencing
row can survive losing its half of the coverage — or fail to.

##### The first referenced row is deleted

```sql
DELETE FROM parent
  WHERE id = '[1,2)' AND valid_at @> '2020-01-01'::date;
```

**Before**

![The first referenced row is deleted](diagrams/on-delete-set-null-commands-not-using-for-portion-of-fk-spans-two-pk-the-first-referenced-row-is-deleted-before.png)

**After**

![The first referenced row is deleted](diagrams/on-delete-set-null-commands-not-using-for-portion-of-fk-spans-two-pk-the-first-referenced-row-is-deleted-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2021-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[1,2)` | `[2021-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | NULL |
| `[10,11)` | `[2021-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------+-----------------------------------+
parent                  | P1               cFFF | P2                           cFFF |
                        | [1,2)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------------------------------------------+
child                   | C1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

                        +-----------------------+-----------------------------------+
parent                  | P1               cF99 | P2                           cFFF |
                        | gone                  | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------+-----------------------------------+
child                   | C1a              cFF9 | C1b                          cFFF |
                        | NULL                  | [1,2)                             |
                        +-----------------------+-----------------------------------+

```


</details>


#### Two referencing rows share one referenced row

Referential actions are statements against the referencing table, not
per-row fixups, so one command can reach several referencing rows and
the gap between them.

##### The referenced row is deleted

```sql
DELETE FROM parent
  WHERE id = '[1,2)';
```

**Before**

![The referenced row is deleted](diagrams/on-delete-set-null-commands-not-using-for-portion-of-two-fk-rows-the-referenced-row-is-deleted-before.png)

**After**

![The referenced row is deleted](diagrams/on-delete-set-null-commands-not-using-for-portion-of-two-fk-rows-the-referenced-row-is-deleted-after.png)

The trigger runs:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2018-01-01,2025-01-01)')
  SET parent_id = NULL
  WHERE '[1,2)' = parent_id;
```

<details>
<summary>Resulting rows</summary>


`parent`:

_(no rows)_


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | NULL |
| `[11,12)` | `[2022-01-01,2024-01-01)` | NULL |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFFF |           | C2               cFFF |
                        | [1,2)                 |           | [1,2)                 |
                        +-----------------------+           +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P1                                                                           cF99 |
            | gone                                                                              |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFF9 |           | C2               cFF9 |
                        | NULL                  |           | NULL                  |
                        +-----------------------+           +-----------------------+

```


</details>


<a id="on-delete-set-default"></a>

## ON DELETE SET DEFAULT

Like `ON DELETE SET NULL`, but writing `parent_id`'s default of `[0,1)`,
which the extra referenced row `P0` covers for the whole timeline. The
rewritten rows are checked against the constraint, and the action
finishes by re-running the `NO ACTION` trigger, as non-temporal
`SET DEFAULT` has always done.

A real constraint can also name a subset of the referencing columns
(`ON DELETE SET DEFAULT (parent_id)`), which only matters when the key
has more than one scalar column; this one does not.


<a id="on-delete-set-default-commands-using-for-portion-of"></a>

### Commands using FOR PORTION OF

`FOR PORTION OF` deletes the targeted slice of the row and re-inserts
the rest as temporal leftovers. The action therefore applies to the
targeted history and nothing else — the enforced range is
`old.valid_at *` the target.


#### The referencing row's valid time matches the referenced row's

The simplest arrangement: one referenced row, one referencing row, the
same `valid_at`.

##### The portion covers the whole referenced row

Targeting the row's entire duration leaves no leftovers, so
this behaves like a plain delete.

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2019-01-01' TO '2023-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the whole referenced row](diagrams/on-delete-set-default-commands-using-for-portion-of-exact-the-portion-covers-the-whole-referenced-row-before.png)

**After**

![The portion covers the whole referenced row](diagrams/on-delete-set-default-commands-using-for-portion-of-exact-the-portion-covers-the-whole-referenced-row-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2023-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2023-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2023-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2023-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[0,1)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------+
                        | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------+
                        | P1                                       cF99 |
                        | gone                                          |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFF9 |
                        | [0,1)                                         |
                        +-----------------------------------------------+

```


</details>

##### The portion covers the middle of the referenced row

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2022-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the middle of the referenced row](diagrams/on-delete-set-default-commands-using-for-portion-of-exact-the-portion-covers-the-middle-of-the-referenced-row-before.png)

**After**

![The portion covers the middle of the referenced row](diagrams/on-delete-set-default-commands-using-for-portion-of-exact-the-portion-covers-the-middle-of-the-referenced-row-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2022-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2023-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2023-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2023-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[1,2)` | `[2019-01-01,2020-01-01)` |
| `[1,2)` | `[2022-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | `[1,2)` |
| `[10,11)` | `[2020-01-01,2022-01-01)` | `[0,1)` |
| `[10,11)` | `[2022-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------+
                        | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------+-----------------------+-----------+
                        | P1a  cFFF | P1               cF99 | P1b  cFFF |
                        | [1,2)     | gone                  | [1,2)     |
                        +-----------+-----------------------+-----------+


                        +-----------+-----------------------+-----------+
child                   | C1a  cFFF | C1b              cFF9 | C1c  cFFF |
                        | [1,2)     | [0,1)                 | [1,2)     |
                        +-----------+-----------------------+-----------+

```


</details>

##### The portion covers the start of the referenced row

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2019-01-01' TO '2021-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the start of the referenced row](diagrams/on-delete-set-default-commands-using-for-portion-of-exact-the-portion-covers-the-start-of-the-referenced-row-before.png)

**After**

![The portion covers the start of the referenced row](diagrams/on-delete-set-default-commands-using-for-portion-of-exact-the-portion-covers-the-start-of-the-referenced-row-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2021-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2023-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2023-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2023-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[1,2)` | `[2021-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | `[0,1)` |
| `[10,11)` | `[2021-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------+
                        | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------+-----------------------+
                        | P1               cF99 | P1               cFFF |
                        | gone                  | [1,2)                 |
                        +-----------------------+-----------------------+


                        +-----------------------+-----------------------+
child                   | C1a              cFF9 | C1b              cFFF |
                        | [0,1)                 | [1,2)                 |
                        +-----------------------+-----------------------+

```


</details>

##### The portion misses the referenced row entirely

`FOR PORTION OF` adds an overlaps qualification to the scan, so
no row matches and nothing happens.

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2024-01-01' TO '2025-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion misses the referenced row entirely](diagrams/on-delete-set-default-commands-using-for-portion-of-exact-the-portion-misses-the-referenced-row-entirely-before.png)

**After** — unchanged

![The portion misses the referenced row entirely](diagrams/on-delete-set-default-commands-using-for-portion-of-exact-the-portion-misses-the-referenced-row-entirely-after.png)

Result: the referential action never runs. The FOR PORTION OF target does not overlap the row, so no row was deleted at all.

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[1,2)` | `[2019-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------+
                        | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------+
                        | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


</details>


#### The referencing row's valid time is inside the referenced row's

The referenced row has history to spare on both sides, so a command can
reach history nobody references.

##### The portion covers the whole referencing row

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2023-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the whole referencing row](diagrams/on-delete-set-default-commands-using-for-portion-of-fk-inside-the-portion-covers-the-whole-referencing-row-before.png)

**After**

![The portion covers the whole referencing row](diagrams/on-delete-set-default-commands-using-for-portion-of-fk-inside-the-portion-covers-the-whole-referencing-row-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2023-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[1,2)` | `[2018-01-01,2020-01-01)` |
| `[1,2)` | `[2023-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2023-01-01)` | `[0,1)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------------------------------------------------------------------------------+
            | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------------------+-----------------------------------+-----------------------+
            | P1a              cFFF | P1                           cF99 | P1b              cFFF |
            | [1,2)                 | gone                              | [1,2)                 |
            +-----------------------+-----------------------------------+-----------------------+


                                    +-----------------------------------+
child                               | C1                           cFF9 |
                                    | [0,1)                             |
                                    +-----------------------------------+

```


</details>

##### The portion covers the start of the referencing row

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2019-01-01' TO '2021-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the start of the referencing row](diagrams/on-delete-set-default-commands-using-for-portion-of-fk-inside-the-portion-covers-the-start-of-the-referencing-row-before.png)

**After**

![The portion covers the start of the referencing row](diagrams/on-delete-set-default-commands-using-for-portion-of-fk-inside-the-portion-covers-the-start-of-the-referencing-row-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2021-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[1,2)` | `[2018-01-01,2019-01-01)` |
| `[1,2)` | `[2021-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2021-01-01)` | `[0,1)` |
| `[10,11)` | `[2021-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------------------------------------------------------------------------------+
            | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------+-----------------------+-----------------------------------------------+
            | P1a  cFFF | P1               cF99 | P1b                                      cFFF |
            | [1,2)     | gone                  | [1,2)                                         |
            +-----------+-----------------------+-----------------------------------------------+


                                    +-----------+-----------------------+
child                               | C1a  cFF9 | C1b              cFFF |
                                    | [0,1)     | [1,2)                 |
                                    +-----------+-----------------------+

```


</details>

##### The portion misses the referencing row

History is deleted, but only history nobody references.

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2023-01-01' TO '2025-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion misses the referencing row](diagrams/on-delete-set-default-commands-using-for-portion-of-fk-inside-the-portion-misses-the-referencing-row-before.png)

**After**

![The portion misses the referencing row](diagrams/on-delete-set-default-commands-using-for-portion-of-fk-inside-the-portion-misses-the-referencing-row-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2023-01-01,2025-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[1,2)` | `[2018-01-01,2023-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2023-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------------------------------------------------------------------------------+
            | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------------------------------------------------------+-----------------------+
            | P1                                                   cFFF | P1               cF99 |
            | [1,2)                                                     | gone                  |
            +-----------------------------------------------------------+-----------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


</details>


#### The referencing row starts with the referenced row and ends earlier

Only the referenced row's later history is unreferenced, which makes the
two ends behave differently.

##### The portion covers the end of the referencing row

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2022-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the end of the referencing row](diagrams/on-delete-set-default-commands-using-for-portion-of-fk-leading-the-portion-covers-the-end-of-the-referencing-row-before.png)

**After**

![The portion covers the end of the referencing row](diagrams/on-delete-set-default-commands-using-for-portion-of-fk-leading-the-portion-covers-the-end-of-the-referencing-row-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2022-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2024-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2024-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2024-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[1,2)` | `[2019-01-01,2020-01-01)` |
| `[1,2)` | `[2022-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | `[1,2)` |
| `[10,11)` | `[2020-01-01,2021-01-01)` | `[0,1)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------------------+
                        | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFFF |
                        | [1,2)                 |
                        +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------+-----------------------+-----------------------+
                        | P1a  cFFF | P1               cF99 | P1b              cFFF |
                        | [1,2)     | gone                  | [1,2)                 |
                        +-----------+-----------------------+-----------------------+


                        +-----------+-----------+
child                   | C1a  cFFF | C1b  cFF9 |
                        | [1,2)     | [0,1)     |
                        +-----------+-----------+

```


</details>


#### The referencing row starts later and ends with the referenced row

The mirror image of the previous arrangement.

##### The portion covers the start of the referencing row

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2023-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion covers the start of the referencing row](diagrams/on-delete-set-default-commands-using-for-portion-of-fk-trailing-the-portion-covers-the-start-of-the-referencing-row-before.png)

**After**

![The portion covers the start of the referencing row](diagrams/on-delete-set-default-commands-using-for-portion-of-fk-trailing-the-portion-covers-the-start-of-the-referencing-row-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2023-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2024-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2024-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2024-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[1,2)` | `[2019-01-01,2020-01-01)` |
| `[1,2)` | `[2023-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2022-01-01,2023-01-01)` | `[0,1)` |
| `[10,11)` | `[2023-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------------------+
                        | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFFF |
                                                            | [1,2)                 |
                                                            +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------+-----------------------------------+-----------+
                        | P1a  cFFF | P1                           cF99 | P1b  cFFF |
                        | [1,2)     | gone                              | [1,2)     |
                        +-----------+-----------------------------------+-----------+


                                                            +-----------+-----------+
child                                                       | C1a  cFF9 | C1b  cFFF |
                                                            | [0,1)     | [1,2)     |
                                                            +-----------+-----------+

```


</details>


#### The referencing row spans two adjacent referenced rows

`P1` and `P2` share an `id`, so together they satisfy `C1`, and the
command only touches `P1`. This is the arrangement where a referencing
row can survive losing its half of the coverage — or fail to.

##### The portion covers the end of the first referenced row

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2021-01-01'
  WHERE id = '[1,2)' AND valid_at @> '2020-01-01'::date;
```

**Before**

![The portion covers the end of the first referenced row](diagrams/on-delete-set-default-commands-using-for-portion-of-fk-spans-two-pk-the-portion-covers-the-end-of-the-first-referenced-row-before.png)

**After**

![The portion covers the end of the first referenced row](diagrams/on-delete-set-default-commands-using-for-portion-of-fk-spans-two-pk-the-portion-covers-the-end-of-the-first-referenced-row-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2021-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2021-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2021-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2021-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[1,2)` | `[2019-01-01,2020-01-01)` |
| `[1,2)` | `[2021-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | `[1,2)` |
| `[10,11)` | `[2020-01-01,2021-01-01)` | `[0,1)` |
| `[10,11)` | `[2021-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------+-----------------------------------+
                        | P1               cFFF | P2                           cFFF |
                        | [1,2)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------------------------------------------+
child                   | C1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------+-----------+-----------------------------------+
                        | P1   cFFF | P1   cF99 | P2                           cFFF |
                        | [1,2)     | gone      | [1,2)                             |
                        +-----------+-----------+-----------------------------------+


                        +-----------+-----------+-----------------------------------+
child                   | C1a  cFFF | C1b  cFF9 | C1c                          cFFF |
                        | [1,2)     | [0,1)     | [1,2)                             |
                        +-----------+-----------+-----------------------------------+

```


</details>


#### Two referencing rows share one referenced row

Referential actions are statements against the referencing table, not
per-row fixups, so one command can reach several referencing rows and
the gap between them.

##### The portion reaches both referencing rows and the gap

```sql
DELETE FROM parent
  FOR PORTION OF valid_at FROM '2020-01-01' TO '2023-01-01'
  WHERE id = '[1,2)';
```

**Before**

![The portion reaches both referencing rows and the gap](diagrams/on-delete-set-default-commands-using-for-portion-of-two-fk-rows-the-portion-reaches-both-referencing-rows-and-the-gap-before.png)

**After**

![The portion reaches both referencing rows and the gap](diagrams/on-delete-set-default-commands-using-for-portion-of-two-fk-rows-the-portion-reaches-both-referencing-rows-and-the-gap-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2020-01-01,2023-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[1,2)` | `[2018-01-01,2020-01-01)` |
| `[1,2)` | `[2023-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2020-01-01)` | `[1,2)` |
| `[10,11)` | `[2020-01-01,2021-01-01)` | `[0,1)` |
| `[11,12)` | `[2022-01-01,2023-01-01)` | `[0,1)` |
| `[11,12)` | `[2023-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------------------------------------------------------------------------------+
            | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFFF |           | C2               cFFF |
                        | [1,2)                 |           | [1,2)                 |
                        +-----------------------+           +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------------------+-----------------------------------+-----------------------+
            | P1a              cFFF | P1                           cF99 | P1b              cFFF |
            | [1,2)                 | gone                              | [1,2)                 |
            +-----------------------+-----------------------------------+-----------------------+


                        +-----------+-----------+           +-----------+-----------+
child                   | C1a  cFFF | C1b  cFF9 |           | C2a  cFF9 | C2b  cFFF |
                        | [1,2)     | [0,1)     |           | [0,1)     | [1,2)     |
                        +-----------+-----------+           +-----------+-----------+

```


</details>


<a id="on-delete-set-default-commands-not-using-for-portion-of"></a>

### Commands not using FOR PORTION OF

A plain `DELETE` takes the row's entire duration, so the enforced range
is the whole of `old.valid_at`.

A delete has no `SET` list, which is why this event has two subsections
where the update event has four.


#### The referencing row's valid time matches the referenced row's

The simplest arrangement: one referenced row, one referencing row, the
same `valid_at`.

##### The referenced row is deleted

```sql
DELETE FROM parent
  WHERE id = '[1,2)';
```

**Before**

![The referenced row is deleted](diagrams/on-delete-set-default-commands-not-using-for-portion-of-exact-the-referenced-row-is-deleted-before.png)

**After**

![The referenced row is deleted](diagrams/on-delete-set-default-commands-not-using-for-portion-of-exact-the-referenced-row-is-deleted-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2023-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2023-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2023-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2023-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2023-01-01)` | `[0,1)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------+
                        | P1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFFF |
                        | [1,2)                                         |
                        +-----------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------+
                        | P1                                       cF99 |
                        | gone                                          |
                        +-----------------------------------------------+


                        +-----------------------------------------------+
child                   | C1                                       cFF9 |
                        | [0,1)                                         |
                        +-----------------------------------------------+

```


</details>


#### The referencing row's valid time is inside the referenced row's

The referenced row has history to spare on both sides, so a command can
reach history nobody references.

##### The referenced row is deleted

```sql
DELETE FROM parent
  WHERE id = '[1,2)';
```

**Before**

![The referenced row is deleted](diagrams/on-delete-set-default-commands-not-using-for-portion-of-fk-inside-the-referenced-row-is-deleted-before.png)

**After**

![The referenced row is deleted](diagrams/on-delete-set-default-commands-not-using-for-portion-of-fk-inside-the-referenced-row-is-deleted-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2018-01-01,2025-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2020-01-01,2023-01-01)` | `[0,1)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------------------------------------------------------------------------------+
            | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFFF |
                                    | [1,2)                             |
                                    +-----------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------------------------------------------------------------------------------+
            | P1                                                                           cF99 |
            | gone                                                                              |
            +-----------------------------------------------------------------------------------+


                                    +-----------------------------------+
child                               | C1                           cFF9 |
                                    | [0,1)                             |
                                    +-----------------------------------+

```


</details>


#### The referencing row starts with the referenced row and ends earlier

Only the referenced row's later history is unreferenced, which makes the
two ends behave differently.

##### The referenced row is deleted

```sql
DELETE FROM parent
  WHERE id = '[1,2)';
```

**Before**

![The referenced row is deleted](diagrams/on-delete-set-default-commands-not-using-for-portion-of-fk-leading-the-referenced-row-is-deleted-before.png)

**After**

![The referenced row is deleted](diagrams/on-delete-set-default-commands-not-using-for-portion-of-fk-leading-the-referenced-row-is-deleted-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2024-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2024-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2024-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2024-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | `[0,1)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------------------+
                        | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFFF |
                        | [1,2)                 |
                        +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------------------+
                        | P1                                                   cF99 |
                        | gone                                                      |
                        +-----------------------------------------------------------+


                        +-----------------------+
child                   | C1               cFF9 |
                        | [0,1)                 |
                        +-----------------------+

```


</details>


#### The referencing row starts later and ends with the referenced row

The mirror image of the previous arrangement.

##### The referenced row is deleted

```sql
DELETE FROM parent
  WHERE id = '[1,2)';
```

**Before**

![The referenced row is deleted](diagrams/on-delete-set-default-commands-not-using-for-portion-of-fk-trailing-the-referenced-row-is-deleted-before.png)

**After**

![The referenced row is deleted](diagrams/on-delete-set-default-commands-not-using-for-portion-of-fk-trailing-the-referenced-row-is-deleted-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2024-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2024-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2024-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2024-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2022-01-01,2024-01-01)` | `[0,1)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------------------+
                        | P1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFFF |
                                                            | [1,2)                 |
                                                            +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------------------------------------------+
                        | P1                                                   cF99 |
                        | gone                                                      |
                        +-----------------------------------------------------------+


                                                            +-----------------------+
child                                                       | C1               cFF9 |
                                                            | [0,1)                 |
                                                            +-----------------------+

```


</details>


#### The referencing row spans two adjacent referenced rows

`P1` and `P2` share an `id`, so together they satisfy `C1`, and the
command only touches `P1`. This is the arrangement where a referencing
row can survive losing its half of the coverage — or fail to.

##### The first referenced row is deleted

```sql
DELETE FROM parent
  WHERE id = '[1,2)' AND valid_at @> '2020-01-01'::date;
```

**Before**

![The first referenced row is deleted](diagrams/on-delete-set-default-commands-not-using-for-portion-of-fk-spans-two-pk-the-first-referenced-row-is-deleted-before.png)

**After**

![The first referenced row is deleted](diagrams/on-delete-set-default-commands-not-using-for-portion-of-fk-spans-two-pk-the-first-referenced-row-is-deleted-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2019-01-01,2021-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2019-01-01,2021-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2019-01-01,2021-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2019-01-01,2021-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |
| `[1,2)` | `[2021-01-01,2024-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | `[0,1)` |
| `[10,11)` | `[2021-01-01,2024-01-01)` | `[1,2)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------+-----------------------------------+
                        | P1               cFFF | P2                           cFFF |
                        | [1,2)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------------------------------------------+
child                   | C1                                                   cFFF |
                        | [1,2)                                                     |
                        +-----------------------------------------------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

                        +-----------------------+-----------------------------------+
                        | P1               cF99 | P2                           cFFF |
                        | gone                  | [1,2)                             |
                        +-----------------------+-----------------------------------+


                        +-----------------------+-----------------------------------+
child                   | C1a              cFF9 | C1b                          cFFF |
                        | [0,1)                 | [1,2)                             |
                        +-----------------------+-----------------------------------+

```


</details>


#### Two referencing rows share one referenced row

Referential actions are statements against the referencing table, not
per-row fixups, so one command can reach several referencing rows and
the gap between them.

##### The referenced row is deleted

```sql
DELETE FROM parent
  WHERE id = '[1,2)';
```

**Before**

![The referenced row is deleted](diagrams/on-delete-set-default-commands-not-using-for-portion-of-two-fk-rows-the-referenced-row-is-deleted-before.png)

**After**

![The referenced row is deleted](diagrams/on-delete-set-default-commands-not-using-for-portion-of-two-fk-rows-the-referenced-row-is-deleted-after.png)

The trigger runs 2 statements:

```sql
UPDATE ONLY child
  FOR PORTION OF valid_at ('[2018-01-01,2025-01-01)')
  SET parent_id = DEFAULT
  WHERE '[1,2)' = parent_id;

SELECT 1 FROM ONLY child x
  WHERE '[1,2)' = x.parent_id AND '[2018-01-01,2025-01-01)' && x.valid_at
    AND NOT coalesce((x.valid_at * '[2018-01-01,2025-01-01)') <@ (
      SELECT pg_catalog.range_agg(r) FROM (
        SELECT y.valid_at r FROM ONLY parent y
        WHERE '[1,2)' = y.id AND '[2018-01-01,2025-01-01)' && y.valid_at
        FOR KEY SHARE OF y) y2), false)
  FOR KEY SHARE OF x;
```

<details>
<summary>Resulting rows</summary>


`parent`:

| id | valid_at |
|---|---|
| `[0,1)` | `[2018-01-01,2025-01-01)` |


`child`:

| id | valid_at | parent_id |
|---|---|---|
| `[10,11)` | `[2019-01-01,2021-01-01)` | `[0,1)` |
| `[11,12)` | `[2022-01-01,2024-01-01)` | `[0,1)` |


</details>

<details>
<summary>Diagram source</summary>


Before:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------------------------------------------------------------------------------+
            | P1                                                                           cFFF |
            | [1,2)                                                                             |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFFF |           | C2               cFFF |
                        | [1,2)                 |           | [1,2)                 |
                        +-----------------------+           +-----------------------+

```


After:

```text
          2018        2019        2020        2021        2022        2023        2024        2025

            +-----------------------------------------------------------------------------------+
parent      | P0                                                                           cFFF |
            | [0,1)                                                                             |
            +-----------------------------------------------------------------------------------+

            +-----------------------------------------------------------------------------------+
            | P1                                                                           cF99 |
            | gone                                                                              |
            +-----------------------------------------------------------------------------------+


                        +-----------------------+           +-----------------------+
child                   | C1               cFF9 |           | C2               cFF9 |
                        | [0,1)                 |           | [0,1)                 |
                        +-----------------------+           +-----------------------+

```


</details>
