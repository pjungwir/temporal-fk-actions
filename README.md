# Diagrams of temporal foreign key referential actions

Generates [temporal-fk-actions.md](temporal-fk-actions.md) and a standalone
HTML rendering of it: 212 scenarios showing what `ON UPDATE`/`ON DELETE`
`NO ACTION`, `CASCADE`, `SET NULL` and `SET DEFAULT` do to a temporal foreign
key, each with a diagram of both tables before the command and another after
it.

The behaviour is the `valid-time` branch's, from
`src/backend/utils/adt/ri_triggers.c`.

| | |
|---|---|
| `scenarios.yaml` | the scenarios, grouped into sections, subsections and subsubsections, plus the document's prose |
| `generate.py` | computes each outcome, draws the ascii art, runs ditaa, writes the markdown |
| `md_to_html.py` | renders the markdown as HTML, highlighting the SQL itself |
| `theme.css` | the HTML's colours, as CSS variables |
| `verify.py` | replays every scenario against a real server and compares |
| `diagrams/` | a `.txt` and a `.png` per diagram, two per scenario |
| `temporal-fk-actions.md`, `.html` | the output |

## Generating

```sh
make                              # markdown, diagrams, and HTML
make md                           # markdown and diagrams only
make html                         # HTML only, after editing theme.css
make force                        # re-render every PNG
make clean
```

Or drive the scripts directly:

```sh
./generate.py                     # everything
./generate.py --only 'ON UPDATE CASCADE'
./generate.py --no-images         # never call ditaa; keep the PNGs on disk
./generate.py --force-images      # re-render even unchanged diagrams
```

ditaa is the slow part, so `generate.py` only calls it for diagrams whose ascii
art actually changed — editing prose in `scenarios.yaml` and re-running costs a
fraction of a second. It also deletes files in `diagrams/` that no scenario
claims any more, unless `--only` is narrowing the run.

ditaa itself comes from `apt install ditaa`; otherwise point `$DITAA` at it:

```sh
DITAA='java -jar /path/to/ditaa.jar' make
```

`generate.py` also looks for `vendor/ditaa.jar` beside itself and for
`/usr/share/ditaa/ditaa.jar` with its dependencies in `/usr/share/java`.
Without ditaa it still writes the markdown and the ascii art, just no images.

Needs `python3`, `pyyaml`, and `markdown` for the HTML.

## Colours

Markdown gives a document no say in how a viewer colours a code block, which is
why `md_to_html.py` does the syntax highlighting itself: it lifts out the fenced
blocks, marks up the SQL, and leaves the ascii art and the `psql` error output
alone, since guessing at a language is what made those unreadable in the first
place.

Every colour the page uses is a CSS variable in `theme.css`, with a light set
and a dark set. Edit it and run `make html`; `--write-theme` puts the built-in
values back.

## Verifying

`generate.py` computes the outcomes from a model of the triggers rather than
running the commands. `verify.py` checks that model: for each scenario it
creates the tables, inserts the pre-conditions, runs the command against a real
server, and compares the resulting rows — or, when the command fails, the error
message and detail.

```sh
export PSQL='psql -h /tmp/sock -U you -d postgres'
./verify.py            # 212 scenario(s) match the server, 0 do not
./verify.py --only 'ON DELETE SET NULL'
```

The server has to be built from the `valid-time` branch, since temporal
`CASCADE`, `SET NULL` and `SET DEFAULT` are not in a release. Every scenario
currently in `scenarios.yaml` matches.

## Adding a scenario

A scenario is a command plus the rows both tables start with. The rows come
from a named entry in `arrangements` (that is what a subsubsection is: one
arrangement of valid time between the referenced and referencing rows), and the
command from the subsection's `defaults` with the scenario's own keys layered
on top:

```yaml
- arrangement: fk-inside
  scenarios:
    - title: The portion covers the start of the referencing row
      fpo: [2019, 2021]
```

Recognised scenario keys are `title`, `note`, `fpo`, `set_id`, `set_valid` and
`target`. Bounds are years, always January 1st, so `[2019, 2021]` is the
daterange `[2019-01-01,2021-01-01)`; keeping every bound on a year tick is what
lets the diagrams line up.

The four `ON UPDATE` sections share one list of subsections through a YAML
anchor, and the four `ON DELETE` sections another, so the same command appears
under every action and can be compared across them. Editing the anchor changes
all four.

`generate.py` refuses to draw a scenario whose pre-conditions are not a legal
database: rows of the same key that overlap, a referencing row no referenced
row covers, a bound off the timeline, or a `FOR PORTION OF` update that sets
`valid_at`.
