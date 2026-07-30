#!/usr/bin/env python3
"""Render temporal-fk-actions.md as a standalone HTML page.

Code blocks are highlighted here rather than by the viewer, so the colours are
ours to set: they live in theme.css beside this script, as CSS variables, with
a light and a dark set.  Edit that file and re-run; nothing else knows about
colours.

Only two languages appear in the document -- `sql`, and `text` for the ascii
art and error output, which is left alone deliberately.

Usage:
    ./md_to_html.py                       # temporal-fk-actions.md -> .html
    ./md_to_html.py --theme other.css
"""

from __future__ import annotations

import argparse
import html
import re
import sys
from pathlib import Path

import markdown

SCRIPT_DIR = Path(__file__).resolve().parent

# Used when theme.css is missing, and the source for the file itself.
DEFAULT_THEME = """\
/* Colours for temporal-fk-actions.html.  Edit and re-run md_to_html.py.
   Every value the page uses is here; the light set is the default and the
   dark set applies when the reader's system asks for it. */
:root {
  --page-bg:      #ffffff;
  --page-fg:      #24292f;
  --muted:        #6e7781;
  --rule:         #d8dee4;
  --link:         #0550ae;

  --code-bg:      #f6f8fa;
  --code-fg:      #24292f;
  --code-border:  #e3e7eb;

  --sql-keyword:  #2f6f9f;   /* SELECT, FOR PORTION OF, ... */
  --sql-function: #6f42c1;   /* range_agg, coalesce, daterange */
  --sql-string:   #b8836b;   /* the range and date literals: kept light */
  --sql-number:   #0550ae;
  --sql-operator: #8b949e;   /* && * <@ = , ; ( ) */
  --sql-comment:  #6e7781;
}

@media (prefers-color-scheme: dark) {
  :root {
    --page-bg:      #0d1117;
    --page-fg:      #c9d1d9;
    --muted:        #8b949e;
    --rule:         #30363d;
    --link:         #58a6ff;

    --code-bg:      #161b22;
    --code-fg:      #c9d1d9;
    --code-border:  #30363d;

    --sql-keyword:  #79c0ff;
    --sql-function: #d2a8ff;
    --sql-string:   #ffc9a8;   /* light enough to read on the dark block */
    --sql-number:   #79c0ff;
    --sql-operator: #8b949e;
    --sql-comment:  #8b949e;
  }
}
"""

LAYOUT = """\
*, *::before, *::after { box-sizing: border-box; }
body {
  margin: 0 auto; padding: 2rem 1.25rem 6rem; max-width: 62rem;
  background: var(--page-bg); color: var(--page-fg);
  font: 16px/1.6 -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
}
h1, h2, h3, h4, h5 { line-height: 1.25; margin: 2rem 0 .75rem; }
h1 { font-size: 1.9rem; }
h2 { font-size: 1.5rem; padding-bottom: .3rem; border-bottom: 1px solid var(--rule); }
h3 { font-size: 1.2rem; }
h4 { font-size: 1.05rem; color: var(--muted); }
h5 { font-size: 1rem; margin-top: 2.25rem; }
h5::before { content: ""; display: block; border-top: 1px solid var(--rule);
             margin: 0 0 1.25rem; }
a { color: var(--link); }
img { display: block; max-width: 100%; margin: .35rem 0 1.25rem; }
table { border-collapse: collapse; margin: .5rem 0 1rem; font-size: .9rem; }
th, td { border: 1px solid var(--rule); padding: .25rem .6rem; text-align: left; }
th { background: var(--code-bg); }
details { margin: .75rem 0; }
summary { cursor: pointer; color: var(--muted); font-size: .9rem; }
code { background: var(--code-bg); border-radius: 3px; padding: .1em .3em;
       font-size: .875em; }
pre { background: var(--code-bg); color: var(--code-fg);
      border: 1px solid var(--code-border); border-radius: 6px;
      padding: .75rem 1rem; overflow-x: auto; line-height: 1.45; }
pre code { background: none; padding: 0; font-size: 100%; }
pre, code, .art { font-family: ui-monospace, "SF Mono", Menlo, Consolas, monospace; }
pre.art { font-size: 11px; line-height: 1.15; }
.k  { color: var(--sql-keyword); font-weight: 600; }
.fn { color: var(--sql-function); }
.s  { color: var(--sql-string); }
.n  { color: var(--sql-number); }
.o  { color: var(--sql-operator); }
.c  { color: var(--sql-comment); font-style: italic; }
"""

PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
{theme}
{layout}</style>
</head>
<body>
{body}
</body>
</html>
"""

# ---------------------------------------------------------------------------
# A small SQL highlighter.  The SQL in this document is generated, so it needs
# no more than this: literals, keywords, function calls, operators.
# ---------------------------------------------------------------------------

KEYWORDS = {
    "add", "action", "all", "alter", "and", "as", "asc", "begin", "by",
    "cascade", "column", "commit", "constraint", "copy", "create", "default",
    "delete", "desc", "drop", "exists", "false", "for", "foreign", "from",
    "if", "insert", "into", "is", "key", "no", "not", "null", "of", "on",
    "only", "or", "order", "overlaps", "period", "portion", "primary",
    "references", "rollback", "select", "set", "share", "table", "to", "true",
    "truncate", "update", "using", "values", "where", "with", "without",
}

TOKENS = re.compile(r"""
    (?P<c>--[^\n]*)
  | (?P<s>'(?:[^']|'')*')
  | (?P<n>\b\d+\b)
  | (?P<w>[A-Za-z_][A-Za-z_0-9]*)
  | (?P<o>&&|<@|@>|<=|>=|<>|!=|\|\||::|[^A-Za-z_0-9\s'])
""", re.VERBOSE)


def highlight_sql(code: str) -> str:
    out: list[str] = []
    pos = 0
    for m in TOKENS.finditer(code):
        out.append(html.escape(code[pos:m.start()]))
        pos = m.end()
        kind = m.lastgroup
        text = html.escape(m.group())
        if kind == "w":
            rest = code[m.end():]
            if m.group().lower() in KEYWORDS:
                kind = "k"
            elif rest.lstrip(" ").startswith("("):
                kind = "fn"
            else:
                out.append(text)
                continue
        out.append(f'<span class="{kind}">{text}</span>')
    out.append(html.escape(code[pos:]))
    return "".join(out)


# ---------------------------------------------------------------------------

FENCE = re.compile(r"^```([A-Za-z0-9_+-]*)\n(.*?)^```[ \t]*$",
                   re.MULTILINE | re.DOTALL)


def convert(text: str, theme: str, title: str) -> str:
    """Pull the code blocks out, convert the markdown, put them back."""
    blocks: list[str] = []

    def stash(m: re.Match) -> str:
        lang, code = m.group(1).lower(), m.group(2)
        if lang == "sql":
            body = f"<pre><code>{highlight_sql(code)}</code></pre>"
        else:
            # `text` is the ascii art and psql's error output.  Left plain on
            # purpose: guessing at a language is what made it unreadable.
            klass = ' class="art"' if "+--" in code else ""
            body = f"<pre{klass}><code>{html.escape(code)}</code></pre>"
        blocks.append(body)
        return f'<div class="fence" data-i="{len(blocks) - 1}"></div>'

    stashed = FENCE.sub(stash, text)
    # Python-Markdown swallows a block-level element whole unless it is told
    # otherwise, which would leave the tables inside every <details> as raw
    # text.  Tag them here so the markdown file itself stays plain.
    stashed = stashed.replace("<details>", '<details markdown="1">')
    body = markdown.markdown(
        stashed, extensions=["tables", "sane_lists", "md_in_html"],
        output_format="html")
    body = re.sub(r'<div class="fence" data-i="(\d+)"></div>',
                  lambda m: blocks[int(m.group(1))], body)
    if '<div class="fence"' in body:
        print("warning: a code block placeholder survived conversion",
              file=sys.stderr)
    return PAGE.format(title=html.escape(title), theme=theme.strip(),
                       layout=LAYOUT, body=body)


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", nargs="?", type=Path,
                    default=SCRIPT_DIR / "temporal-fk-actions.md")
    ap.add_argument("-o", "--out", type=Path,
                    help="output file (default: the source with .html)")
    ap.add_argument("--theme", type=Path, default=SCRIPT_DIR / "theme.css",
                    help="CSS holding the colour variables")
    ap.add_argument("--write-theme", action="store_true",
                    help="write the built-in theme to --theme and exit")
    args = ap.parse_args()

    if args.write_theme:
        args.theme.write_text(DEFAULT_THEME)
        print(f"wrote {args.theme}")
        return 0

    if not args.source.exists():
        print(f"{args.source} does not exist; run generate.py first",
              file=sys.stderr)
        return 1
    theme = args.theme.read_text() if args.theme.exists() else DEFAULT_THEME
    if not args.theme.exists():
        print(f"note: no {args.theme.name}, using the built-in colours "
              f"(--write-theme puts them in a file you can edit)")

    text = args.source.read_text()
    m = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
    title = m.group(1).strip() if m else args.source.stem

    out = args.out or args.source.with_suffix(".html")
    out.write_text(convert(text, theme, title))
    print(f"wrote {out} ({out.stat().st_size // 1024} KiB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
