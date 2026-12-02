"""Render demo/DEMO_SCRIPT.md as a printable, self-contained demo/demo-script.html.

Handles only what the script uses: headings, paragraphs, bullet and numbered lists,
tables, fenced code, bold, italics, inline code and links. No dependencies.

    python demo/build_script_html.py
"""

from __future__ import annotations

import html
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "DEMO_SCRIPT.md"
OUT = HERE / "demo-script.html"

CSS = """
:root { --paper:#f7f3ea; --card:#fffdf8; --ink:#22281f; --soft:#5b6356; --sage:#4f6b4f;
  --sage-wash:#e6ede1; --peri:#6f7fb8; --apricot:#e7a36b; --line:#ddd5c4; }
* { box-sizing: border-box; }
body { margin:0; background:var(--paper); color:var(--ink);
  font: 16px/1.6 Inter, -apple-system, "Segoe UI", sans-serif; }
main { max-width: 860px; margin: 0 auto; padding: 48px 24px 80px; }
h1 { font: 600 38px/1.15 Newsreader, Georgia, serif; margin: 0 0 12px; }
h2 { font: 600 26px/1.2 Newsreader, Georgia, serif; margin: 40px 0 12px;
  padding-top: 16px; border-top: 1px solid var(--line); }
h3 { font-size: 18px; margin: 28px 0 6px; color: var(--sage); }
p, li { color: var(--ink); }
code { font: 13.5px/1.4 ui-monospace, Menlo, monospace; background: var(--sage-wash);
  padding: 1px 5px; border-radius: 4px; }
pre { background: #22281f; color: #f2efe6; padding: 12px 16px; border-radius: 10px;
  overflow-x: auto; }
pre code { background: none; color: inherit; padding: 0; }
table { border-collapse: collapse; width: 100%; margin: 12px 0; background: var(--card);
  border-radius: 10px; overflow: hidden; font-size: 14.5px; }
th, td { text-align: left; padding: 8px 12px; border-bottom: 1px solid var(--line);
  vertical-align: top; }
th { background: var(--sage-wash); font-weight: 600; }
strong { color: #1b2b1b; }
hr { border: 0; border-top: 1px solid var(--line); margin: 32px 0; }
hr + h2 { border-top: 0; padding-top: 0; }
a { color: var(--peri); }
.lede { color: var(--soft); }
@media print {
  body { background: white; font-size: 12.5px; }
  main { padding: 0; max-width: none; }
  h2 { break-before: auto; break-after: avoid; }
  h3 { break-after: avoid; }
  pre, table { break-inside: avoid; }
}
"""


def inline(text: str) -> str:
    out = html.escape(text, quote=False)
    out = re.sub(r"`([^`]+)`", r"<code>\1</code>", out)
    out = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", out)
    out = re.sub(r"(?<![*\w])\*([^*]+)\*(?!\w)", r"<em>\1</em>", out)
    out = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', out)
    return out


def render(md: str) -> str:
    lines = md.splitlines()
    parts: list[str] = []
    i = 0
    para: list[str] = []

    def flush() -> None:
        if para:
            parts.append(f"<p>{inline(' '.join(para))}</p>")
            para.clear()

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if stripped.startswith("```"):
            flush()
            block = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                block.append(lines[i].strip())
                i += 1
            parts.append(f"<pre><code>{html.escape(chr(10).join(block))}</code></pre>")
            i += 1
            continue
        if stripped.startswith("|"):
            flush()
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(set(c) <= set("-: ") for c in cells):
                    rows.append(cells)
                i += 1
            head, body = rows[0], rows[1:]
            th = "".join(f"<th>{inline(c)}</th>" for c in head)
            trs = "".join(
                "<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in body
            )
            parts.append(f"<table><thead><tr>{th}</tr></thead><tbody>{trs}</tbody></table>")
            continue
        m = re.match(r"^(#{1,3}) (.*)", stripped)
        if m:
            flush()
            level = len(m.group(1))
            parts.append(f"<h{level}>{inline(m.group(2))}</h{level}>")
            i += 1
            continue
        if stripped == "---":
            flush()
            parts.append("<hr>")
            i += 1
            continue
        list_match = re.match(r"^(\s*)(-|\d+\.) (.*)", line)
        if list_match:
            flush()
            ordered = list_match.group(2)[0].isdigit()
            items: list[str] = []
            while i < len(lines):
                lm = re.match(r"^(\s*)(-|\d+\.) (.*)", lines[i])
                if lm and len(lm.group(1)) == len(list_match.group(1)):
                    items.append(lm.group(3))
                    i += 1
                elif lines[i].startswith("   ") and lines[i].strip() and items:
                    if lines[i].strip().startswith("```"):
                        block = []
                        i += 1
                        while i < len(lines) and not lines[i].strip().startswith("```"):
                            block.append(lines[i].strip())
                            i += 1
                        i += 1
                        code = html.escape(chr(10).join(block))
                        items[-1] += f"\x00<pre><code>{code}</code></pre>"
                    elif lines[i].strip().startswith("|"):
                        table = []
                        while i < len(lines) and lines[i].strip().startswith("|"):
                            table.append(lines[i].strip())
                            i += 1
                        items[-1] += "\x00" + render("\n".join(table))
                    else:
                        items[-1] += " " + lines[i].strip()
                        i += 1
                else:
                    break
            tag = "ol" if ordered else "ul"
            lis = []
            for item in items:
                text, *extra = item.split("\x00")
                lis.append(f"<li>{inline(text)}{''.join(extra)}</li>")
            parts.append(f"<{tag}>{''.join(lis)}</{tag}>")
            continue
        if not stripped:
            flush()
        else:
            para.append(stripped)
        i += 1
    flush()
    return "\n".join(parts)


def main() -> None:
    body = render(SRC.read_text(encoding="utf-8"))
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Athena demo script</title>
<style>{CSS}</style></head>
<body><main>{body}</main></body></html>
"""
    OUT.write_text(page, encoding="utf-8")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
