"""PDF export — the customer's question history and their chart, as files they keep.

Engine: **Typst**, driven directly through the `typst` Python package.

Why Typst and not something new:

* It is already installed — `stellium` renders its own reports with it, so the
  wheel is not being reinvented and no new dependency enters the image.
* It lays out real documents (running headers, page numbers, breakable blocks,
  tables that survive a page boundary) which is exactly what a 30-question
  history needs and what a draw-a-box PDF library (reportlab, fpdf2) makes you
  write by hand.
* It rasterises SVG natively, so stellium's chart wheel and the North/South
  Indian Vedic squares go straight into the page as vectors.

Why not `stellium.ReportBuilder`, which also emits PDF:

* `ReportBuilder.from_chart()` requires a chart. The question-history export has
  no chart at all — it is rows from a database — so half the feature could not
  use it.
* Its section vocabulary is table / key-value / text / svg. A long markdown
  answer with headings, bold runs and bullets is not expressible in it, and the
  answers are the entire point of the export.
* Using it for one route and hand-rolled Typst for the other would give the
  customer two documents that do not look like they came from the same product.

So both routes share one template family and one design.

**Devanagari.** The fonts stellium bundles (EB Garamond, IBM Plex, Spectral,
Cinzel, the Noto symbol faces) contain **no** Devanagari — Hindi answers would
be tofu on the bundled set alone. Typst also searches the host's system fonts,
and every font family named in `_DEVANAGARI` below is checked at import time;
on Windows `Nirmala UI` ships with the OS and renders Hindi correctly, shaping
and all. `pdf_font_report()` says which one was found, and
`ASTRO_PDF_FONT_PATHS` (os.pathsep-separated directories) adds font directories
for deployments — a Linux container needs `fonts-noto-devanagari` or the font
dropped into such a directory.
"""

from __future__ import annotations

import datetime as dt
import functools
import json
import logging
import math
import os
import random
import re
import shutil
import struct
import tempfile
import zlib
from pathlib import Path

try:                                    # typst ships as a stellium dependency
    import typst
except ImportError:                     # pragma: no cover - defensive
    typst = None                        # type: ignore[assignment]

from . import pdf_i18n, report_icons, report_text, wealth_plain, wiki
from .person_name import cover_subject, display_name, scrub_placeholder
from .chart_service import SIDEREAL_YEAR, VIMSHOTTARI, dms, vimshottari, wheel_svg

# --------------------------------------------------------------------------
# Fonts
# --------------------------------------------------------------------------

# Serif body, in fallback order. Typst falls back per character, so a Hindi
# answer inside an English document picks up the Devanagari face automatically.
_DEVANAGARI = ("Nirmala UI", "Noto Sans Devanagari", "Noto Serif Devanagari",
               "Mangal", "Sanskrit Text", "Aparajita", "Kokila", "Utsaah",
               "Lohit Devanagari", "Samyak Devanagari", "FreeSerif")

# DIVASTRO-124: the six regional scripts, Noto serif then sans for each
# (pdf_i18n.SCRIPT_FONTS). Typst picks the first family in the list that has
# a glyph, per character, so a Kannada run lands on Noto Serif Kannada while
# the Latin digits and punctuation around it stay EB Garamond. Shaping
# (conjuncts, reordered vowel signs) is HarfBuzz's, via Typst's rustybuzz.
# DIVASTRO-171 adds Gurmukhi and Gujarati; Assamese shares the Bengali faces and
# Marathi / Nepali the Devanagari ones already above, so each family once.
_REGIONAL_FONTS = tuple(dict.fromkeys(
    f for fams in pdf_i18n.SCRIPT_FONTS.values() for f in fams if f not in _DEVANAGARI))

BODY_FONTS = ("EB Garamond", "IBM Plex Serif", *_DEVANAGARI, *_REGIONAL_FONTS,
              "Noto Sans Symbols", "Noto Sans Symbols 2")
DISPLAY_FONTS = ("Cinzel", "EB Garamond", *_DEVANAGARI, *_REGIONAL_FONTS)
MONO_FONTS = ("IBM Plex Mono", *_DEVANAGARI, *_REGIONAL_FONTS)


def font_paths() -> list[str]:
    """Font directories handed to Typst: stellium's bundle plus any extras.

    System fonts are searched too (`ignore_system_fonts` stays False), which is
    how Devanagari is found on a machine that has it.
    """
    paths: list[str] = []
    try:
        from stellium.presentation import typst_runtime

        paths.extend(typst_runtime.font_paths())
    except Exception:                   # pragma: no cover - stellium layout change
        pass
    for extra in os.environ.get("ASTRO_PDF_FONT_PATHS", "").split(os.pathsep):
        if extra.strip() and os.path.isdir(extra.strip()):
            paths.append(extra.strip())
    return paths


_FONT_SUFFIXES = (".ttf", ".otf", ".ttc", ".otc")


def _font_file_keys() -> set[str]:
    """Squashed stems of every font file on the usual search paths.

    Typst does its own font discovery and does not expose the result, so this
    walks the same directories Typst does and matches on filename. It answers
    the only question that matters — is there a Devanagari face here at all —
    without dragging in fontTools to read name tables.
    """
    directories = [
        *font_paths(),
        os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"),
        os.path.expanduser("~/AppData/Local/Microsoft/Windows/Fonts"),
        "/usr/share/fonts", "/usr/local/share/fonts", "/Library/Fonts",
        "/System/Library/Fonts", os.path.expanduser("~/Library/Fonts"),
        os.path.expanduser("~/.fonts"), os.path.expanduser("~/.local/share/fonts"),
    ]
    keys: set[str] = set()
    for directory in directories:
        if not os.path.isdir(directory):
            continue
        try:
            for root, _dirs, filenames in os.walk(directory):
                for filename in filenames:
                    if filename.lower().endswith(_FONT_SUFFIXES):
                        keys.add(_squash(Path(filename).stem))
        except OSError:
            continue
    return keys


def _squash(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def devanagari_font() -> str | None:
    """The first Devanagari family that looks present on this machine.

    Matching is two-way containment on squashed names because a family and its
    file rarely agree: `Nirmala UI` ships as `Nirmala.ttc`.
    """
    keys = _font_file_keys()
    for family in _DEVANAGARI:
        wanted = _squash(family)
        for key in keys:
            if len(key) < 5:
                continue
            # a style suffix is noise: NotoSansDevanagari-Regular -> ...devanagari
            trimmed = key.split("regular")[0] or key
            if wanted in trimmed or trimmed in wanted:
                return family
    return None


def script_font(code: str) -> str | None:
    """The first Noto family for a regional language's script that is present
    on this machine (file-name match, as devanagari_font), or None. Marathi and
    Nepali print with the Hindi edition's Devanagari face, whichever that is."""
    if code in pdf_i18n.DEVANAGARI:
        return devanagari_font()
    keys = _font_file_keys()
    for family in pdf_i18n.SCRIPT_FONTS.get(code, ()):
        wanted = _squash(family)
        if any(key.startswith(wanted) for key in keys):
            return family
    return None


def pdf_languages() -> list[str]:
    """Languages a kundali (chart) PDF can be printed in on this machine:
    English, Hindi, and each regional language (pdf_i18n.REGIONAL: the six of
    DIVASTRO-124 and the READY "pdf" languages of app/lang_data, DIVASTRO-171)
    whose script font is installed.
    A language without its font would print as empty boxes, so it is simply
    not offered (main._pdf_lang sends it English; the app hides the button)."""
    global _PDF_LANGS
    if _PDF_LANGS is None:
        _PDF_LANGS = ["en", "hi"] + [c for c in pdf_i18n.REGIONAL if script_font(c)]
    return list(_PDF_LANGS)


_PDF_LANGS: list[str] | None = None


def pdf_font_report() -> dict:
    """Diagnostics for the export — surfaced by /api/pdf/fonts."""
    found = devanagari_font()
    return {
        "engine": "typst",
        "typst_available": typst is not None,
        "font_paths": font_paths(),
        "devanagari_font": found,
        "devanagari_ok": bool(found),
        "script_fonts": {c: script_font(c) for c in pdf_i18n.REGIONAL},
        "pdf_languages": pdf_languages(),
        "note": (
            f"Hindi answers render with {found}."
            if found else
            "No Devanagari font was found — Hindi answers will render as empty "
            "boxes. Install a Devanagari family (e.g. Noto Sans Devanagari) or "
            "point ASTRO_PDF_FONT_PATHS at a directory containing one."
        ),
    }


# --------------------------------------------------------------------------
# Markdown -> block model
#
# The answers are markdown produced by our own engine and, optionally, rewritten
# by an LLM told to keep that structure: ### headings, **bold**, - bullets.
# Rather than pull in a markdown library and then a second translation layer,
# this parses the subset directly into blocks the Typst template renders.
# Nothing here ever emits Typst syntax — every string travels to the template
# inside data.json and is inserted as a plain string, so no answer text can be
# interpreted as markup or escape the document.
# --------------------------------------------------------------------------

_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_BULLET = re.compile(r"^(\s*)[-*+]\s+(.*)$")
_NUMBER = re.compile(r"^(\s*)(\d+)[.)]\s+(.*)$")
_RULE = re.compile(r"^\s*(?:-{3,}|_{3,}|\*{3,})\s*$")
_QUOTE = re.compile(r"^\s*>\s?(.*)$")
_FENCE = re.compile(r"^\s*```")

_INLINE = re.compile(
    r"\*\*\*(?P<bi>[^*]+?)\*\*\*"
    r"|\*\*(?P<b>.+?)\*\*"
    r"|__(?P<b2>.+?)__"
    r"|(?<![\w*])\*(?P<i>[^*\n]+?)\*(?!\*)"
    r"|(?<![\w_])_(?P<i2>[^_\n]+?)_(?!\w)"
    r"|`(?P<code>[^`\n]+?)`"
    r"|\[(?P<link>[^\]\n]+?)\]\((?P<url>[^)\s]+)\)",
    re.S,
)


def _span(text: str, bold: bool = False, italic: bool = False,
          code: bool = False) -> dict:
    return {"t": text, "b": bold, "i": italic, "c": code}


def inline_spans(text: str) -> list[dict]:
    """Split one line of markdown into styled runs."""
    spans: list[dict] = []
    cursor = 0
    for match in _INLINE.finditer(text):
        if match.start() > cursor:
            spans.append(_span(text[cursor:match.start()]))
        groups = match.groupdict()
        if groups["bi"] is not None:
            spans.append(_span(groups["bi"], bold=True, italic=True))
        elif groups["b"] is not None:
            spans.append(_span(groups["b"], bold=True))
        elif groups["b2"] is not None:
            spans.append(_span(groups["b2"], bold=True))
        elif groups["i"] is not None:
            spans.append(_span(groups["i"], italic=True))
        elif groups["i2"] is not None:
            spans.append(_span(groups["i2"], italic=True))
        elif groups["code"] is not None:
            spans.append(_span(groups["code"], code=True))
        else:                                   # a link — keep the label
            spans.append(_span(groups["link"], italic=True))
        cursor = match.end()
    if cursor < len(text):
        spans.append(_span(text[cursor:]))
    return [s for s in spans if s["t"]] or [_span("")]


def markdown_blocks(text: str) -> list[dict]:
    """Markdown to a flat list of blocks the Typst template knows how to draw."""
    blocks: list[dict] = []
    paragraph: list[str] = []
    listing: dict | None = None

    def flush_paragraph() -> None:
        nonlocal paragraph
        if paragraph:
            blocks.append({"kind": "p", "spans": inline_spans(" ".join(paragraph))})
            paragraph = []

    def flush_list() -> None:
        nonlocal listing
        if listing:
            blocks.append(listing)
            listing = None

    def flush() -> None:
        flush_paragraph()
        flush_list()

    lines = (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    index = 0
    while index < len(lines):
        line = lines[index]

        if _FENCE.match(line):
            flush()
            index += 1
            body: list[str] = []
            while index < len(lines) and not _FENCE.match(lines[index]):
                body.append(lines[index])
                index += 1
            blocks.append({"kind": "code", "text": "\n".join(body)})
            index += 1
            continue

        if not line.strip():
            flush()
            index += 1
            continue

        if _RULE.match(line):
            flush()
            blocks.append({"kind": "hr"})
            index += 1
            continue

        heading = _HEADING.match(line)
        if heading:
            flush()
            blocks.append({
                "kind": "h",
                "level": min(len(heading.group(1)), 4),
                "spans": inline_spans(heading.group(2).strip()),
            })
            index += 1
            continue

        quote = _QUOTE.match(line)
        if quote:
            flush()
            blocks.append({"kind": "quote", "spans": inline_spans(quote.group(1))})
            index += 1
            continue

        bullet = _BULLET.match(line)
        number = _NUMBER.match(line)
        if bullet or number:
            flush_paragraph()
            indent = len(bullet.group(1) if bullet else number.group(1))
            depth = min(indent // 2, 2)
            if bullet:
                marker, wanted = "\u2022", "ul"
                body_text = bullet.group(2)
            else:
                marker, wanted = f"{number.group(2)}.", "ol"
                body_text = number.group(3)
            if listing is None or listing["kind"] != wanted:
                flush_list()
                listing = {"kind": wanted, "items": []}
            listing["items"].append({
                "marker": marker, "depth": depth,
                "spans": inline_spans(body_text.strip()),
            })
            index += 1
            continue

        flush_list()
        paragraph.append(line.strip())
        index += 1

    flush()
    return blocks


# --------------------------------------------------------------------------
# Typst templates
#
# Every piece of user data arrives via data.json and is inserted as a *string*,
# which Typst renders literally. There is no string interpolation into Typst
# source anywhere in this module.
# --------------------------------------------------------------------------

_PRELUDE = r"""
#let d = json(sys.inputs.data)

@@PALETTE@@

#let BODY = @@BODY@@
#let DISP = @@DISPLAY@@
#let MONO = @@MONO@@

#set document(title: d.title, author: d.brand)
// dir: ltr — Typst infers the direction from `lang`, and counts "pa" as
// right-to-left (Punjabi in Shahmukhi). Every script printed here is LTR, and
// Gurmukhi laid out RTL mirrored the whole report (DIVASTRO-171).
#set text(font: BODY, size: if d.at("lang", default: "en") != "en" { 11.2pt } else { 10.2pt }, fill: INK, lang: d.at("lang", default: "en"), dir: ltr)
#set par(leading: if d.at("lang", default: "en") != "en" { 0.85em } else { 0.74em }, spacing: 1em)
#set block(spacing: 1em)

#let spans(ss) = {
  for s in ss {
    if s.c { raw(s.t) }
    else if s.b and s.i { strong(emph(s.t)) }
    else if s.b { strong(s.t) }
    else if s.i { emph(s.t) }
    else { s.t }
  }
}

#let blocks(bs) = {
  for b in bs {
    if b.kind == "h" {
      // Deliberately the body face, not DISP: the display font is capitals-only,
      // which is right for a cover and unreadable for a run of sub-headings.
      block(above: 1.35em, below: 0.55em,
        text(size: (12.4pt, 11.4pt, 10.8pt, 10.4pt).at(b.level - 1),
             weight: "semibold", fill: ACC, spans(b.spans)))
    } else if b.kind == "p" {
      block(spans(b.spans))
    } else if b.kind == "quote" {
      block(inset: (left: 10pt), stroke: (left: 2pt + RULE),
        text(fill: MUTED, style: "italic", spans(b.spans)))
    } else if b.kind == "code" {
      block(width: 100%, fill: WASH, inset: 7pt, radius: 2pt,
        text(font: MONO, size: 8.6pt, raw(b.text)))
    } else if b.kind == "hr" {
      block(above: 0.9em, below: 0.9em, line(length: 100%, stroke: 0.5pt + RULE))
    } else {
      block(above: 0.45em, below: 0.45em, {
        for it in b.items {
          pad(left: 8pt + it.depth * 12pt,
            grid(columns: (13pt, 1fr), gutter: 0pt,
              text(fill: ACC, it.marker), spans(it.spans)))
        }
      })
    }
  }
}

#let chip(label, value) = box(
  inset: (x: 5pt, y: 2.5pt), radius: 2pt, fill: WASH, stroke: 0.4pt + RULE,
  text(size: 7.6pt, fill: MUTED, label + " " + upper(value)))

#let kvtable(rows) = table(
  columns: (auto, 1fr), stroke: none, align: left,
  inset: (x: 0pt, y: 4.5pt), column-gutter: 18pt,
  ..rows.map(r => (
    text(fill: MUTED, size: if d.lang != "en" { 11.2pt } else { 9.2pt }, r.at(0)),
    text(size: if d.lang != "en" { 11.2pt } else { 10pt }, r.at(1))
  )).flatten())

// `cols` is one number per column: 0 means auto, n means n*1fr. Giving at least
// one column a fraction is what makes the table fill the measure instead of
// huddling against the left margin.
#let datatable(t) = table(
  columns: t.cols.map(c => if c == 0 { auto } else { c * 1fr }),
  stroke: (bottom: 0.4pt + RULE),
  inset: (x: 6pt, y: 5.5pt),
  align: left,
  fill: (x, y) => if y == 0 { WASH } else { none },
  table.header(..t.headers.map(h =>
    text(size: if d.lang != "en" { 10.5pt } else { 8.8pt }, weight: "semibold", fill: MUTED, upper(h)))),
  ..t.rows.flatten().map(c => text(size: if d.lang != "en" { 10.5pt } else { 9.2pt }, c)))

// DIVASTRO-151: sample mode. Only when the builder passes `d.sample` (a dict with `mark` and
// `footer`) do the pages get a diagonal watermark and a footer line; a paid report has neither.
#let SAMPLE = d.at("sample", default: none)
#let SAMPLE_FG = if SAMPLE == none { none } else {
  rotate(-35deg, text(size: 118pt, weight: "bold", fill: rgb(138, 106, 47, 46), SAMPLE.mark))
}
#let SAMPLE_FOOT = if SAMPLE == none { none } else {
  align(center, text(size: 7.8pt, fill: MUTED, SAMPLE.footer))
}

#let cover(subtitle) = page(margin: (x: 62pt, y: 96pt), header: none, footer: SAMPLE_FOOT, foreground: SAMPLE_FG)[
  #align(center)[
    #text(font: DISP, size: 21pt, weight: "semibold", tracking: 2pt, d.brand)
    #v(4pt)
    #line(length: 34%, stroke: 0.6pt + ACC)
    #v(46pt)
    #text(font: DISP, size: 27pt, d.title)
    #v(10pt)
    #text(size: 13pt, fill: MUTED, subtitle)
    #v(52pt)
    #kvtable(d.cover)
    #v(1fr)
    #text(size: 8.4pt, fill: MUTED, d.footer)
  ]
]

#let running = context {
  if counter(page).get().first() > 0 {
    grid(columns: (1fr, auto),
      text(size: 8pt, fill: MUTED, d.brand + "  \u{00b7}  " + d.title),
      text(size: 8pt, fill: MUTED, counter(page).display()))
    v(-6pt)
    line(length: 100%, stroke: 0.4pt + RULE)
  }
}
"""

_REMEDIES_BODY = """
#cover(d.subject)
#counter(page).update(1)
#set page(paper: "a4", margin: (x: 54pt, top: 64pt, bottom: 58pt), header: running)

#let section(title) = block(above: 16pt, below: 8pt, {
  text(font: DISP, size: 12.5pt, fill: ACC, title)
  v(3pt)
  line(length: 100%, stroke: 0.6pt + RULE)
})

#section("Birth details")
#kvtable(d.birth)

#section("Recommended gemstones")
#datatable(d.gemstones)

#section("Active dasha remedies (" + d.mahadasha + " Mahadasha)")
#block(width: 100%, fill: WASH, inset: 12pt, radius: 4pt, stroke: 0.5pt + RULE)[
  #text(weight: "bold", fill: ACC, "Recommended Mantra:") \
  #text(font: BODY, size: 10.5pt, d.mantra) \
  #if d.gayatri_mantra.len() > 0 [
    #v(8pt)
    #text(weight: "bold", fill: ACC, "Alternative Gayatri Mantra:") \
    #text(font: BODY, size: 10.5pt, d.gayatri_mantra) \
  ]
  #if d.japa_count.len() > 0 [
    #v(8pt)
    #text(weight: "bold", fill: ACC, "Recitation Count for Siddhi:") \
    #text(d.japa_count)
  ]
  #v(8pt)
  #text(weight: "bold", fill: ACC, "Charity & Actions:") \
  #text(d.charity)
]

#section("Personalized spiritual guidance")
#blocks(d.guidance)
"""

_SINGLE_QUESTION_BODY = """
#cover(d.subject)
#counter(page).update(1)
#set page(paper: "a4", margin: (x: 54pt, top: 64pt, bottom: 58pt), header: running, footer: SAMPLE_FOOT, foreground: SAMPLE_FG)

#let section(title) = block(above: 14pt, below: 6pt, sticky: true, {
  text(font: DISP, size: 12pt, fill: ACC, title)
  v(3pt)
  line(length: 100%, stroke: 0.6pt + RULE)
})

#let vedic(path, label) = align(center)[
  #image(path, width: 100%)
  #v(3pt)
  #text(size: 8.2pt, fill: MUTED, label)
]

#let chartrow(a, b, la, lb) = {
  let cells = ()
  if a != "" { cells.push(vedic(a, la)) }
  if b != "" { cells.push(vedic(b, lb)) }
  if cells.len() > 0 { grid(columns: cells.map(c => 1fr), gutter: 14pt, ..cells) }
}

#section(d.texts.birth_details)
#kvtable(d.birth)
#v(4pt)
#blocks(d.scope)

#if d.d1_north != "" or d.d1_south != "" [
  #block(breakable: false)[
    #section(d.texts.charts_d1)
    #chartrow(d.d1_north, d.d1_south, d.texts.north, d.texts.south)
  ]
]

#if d.d9_north != "" or d.d9_south != "" [
  #block(breakable: false)[
    #section(d.texts.charts_d9)
    #chartrow(d.d9_north, d.d9_south, d.texts.north, d.texts.south)
  ]
]

#if d.at("verdict", default: none) != none [
  #block(breakable: false)[
    #section(d.verdict.title)
    #align(center)[
      #image("verdict.svg", width: 62%)
      #v(-4pt)
      #text(size: 15pt, weight: "semibold", fill: ACC, d.verdict.label)
      #v(3pt)
      #text(size: 9pt, fill: MUTED, d.verdict.note)
    ]
  ]
]

#if d.at("brief", default: none) != none [
  #section(d.texts.brief_title)
  #blocks(d.brief)
]

#section(d.texts.houses_title)
#datatable(d.houses)
#v(4pt)
#section(d.texts.houses_read)
#blocks(d.houses_read)

#if d.planets.len() > 0 [
  #section(d.texts.planets_title)
  #blocks(d.planets)
]

#if d.at("actions", default: none) != none [
  #section(d.texts.actions_title)
  #blocks(d.actions)
]

#if d.career.len() > 0 [
  #section(d.texts.career_title)
  #blocks(d.career)
]

#if d.dasha != none [
  #section(d.texts.dasha_title)
  #kvtable(d.dasha.summary)
  #v(6pt)
  #datatable(d.dasha.table)
]

#if d.windows.len() > 0 [
  #section(d.texts.windows_title)
  #blocks(d.windows_note)
  #v(4pt)
  #grid(
    columns: (auto, 1fr),
    gutter: 12pt,
    ..d.windows.map(m => (
      text(weight: "bold", fill: ACC, m.at(0)),
      blocks(m.at(1))
    )).flatten()
  )
]

#if d.yogas.rows.len() > 0 [
  #section(d.texts.yogas_title)
  #datatable(d.yogas)
]

#if d.remedies.len() > 0 [
  #section(d.texts.remedies_title)
  #blocks(d.remedies)
]

#section(d.texts.about_title)
#blocks(d.about)
"""

_WEALTH_BODY = """
#let orn() = grid(
  columns: (1fr, auto, 1fr), gutter: 9pt, align: horizon,
  line(length: 100%, stroke: 0.5pt + RULE), box(circle(radius: 2.6pt, fill: ACC)),
  line(length: 100%, stroke: 0.5pt + RULE))

#let wsection(title) = block(above: 18pt, below: 10pt, width: 100%, sticky: true, {
  align(center, text(font: DISP, size: 12.5pt, fill: ACC, title))
  v(5pt)
  align(center, block(width: 70%, orn()))
})

#let wpanel(content) = block(width: 100%, fill: WASH, stroke: 0.5pt + RULE, radius: 6pt, inset: 12pt, breakable: false, content)

#let wcover() = page(margin: (x: 54pt, y: 54pt), header: none, footer: SAMPLE_FOOT, foreground: SAMPLE_FG)[
  #block(width: 100%, height: 100%, stroke: 0.8pt + ACC, inset: (x: 30pt, y: 40pt), radius: 2pt)[
    #align(center + horizon)[
      #text(font: DISP, size: 19pt, weight: "semibold", tracking: 2pt, d.brand)
      #v(8pt)
      #block(width: 55%, orn())
      #v(44pt)
      #text(font: DISP, size: 28pt, d.title)
      #v(12pt)
      #text(size: 13pt, fill: MUTED, d.cover_for)
      #v(30pt)
      #block(width: 55%, orn())
      #v(26pt)
      #grid(
        columns: (1fr, 1fr, 1fr), column-gutter: 16pt,
        ..d.cover.map(r => align(center)[
          #text(size: 8pt, fill: MUTED, upper(r.at(0)))
          #v(3pt)
          #text(size: 10pt, r.at(1))
        ]))
      #v(40pt)
      #text(size: 8.4pt, fill: MUTED, d.footer)
    ]
  ]
]

#let wrunning = context {
  if counter(page).get().first() > 0 {
    grid(
      columns: (1fr, auto), align: (left + horizon, right + horizon), column-gutter: 8pt,
      text(size: 8.2pt, fill: MUTED, d.title + "  ·  " + d.subject),
      circle(radius: 11pt, stroke: 0.8pt + ACC,
        align(center + horizon, text(size: 7pt, weight: "semibold", fill: ACC, d.badge))))
    v(-2pt)
    line(length: 100%, stroke: 0.4pt + RULE)
  }
}

#let wfooter = context {
  grid(
    columns: (1fr, auto),
    text(size: 8pt, fill: MUTED, d.footer),
    text(size: 8pt, fill: MUTED)[Page #counter(page).get().first() of #counter(page).final().first()])
  if SAMPLE != none {
    v(3pt)
    SAMPLE_FOOT
  }
}

#let card(c) = block(
  width: 100%, inset: (x: 14pt, y: 12pt), radius: 7pt, stroke: 0.6pt + RULE, fill: WASH,
  breakable: false, below: 10pt,
  grid(
    columns: (1fr, auto), column-gutter: 12pt,
    [
      #text(size: 7.8pt, fill: MUTED, weight: "semibold", upper(c.kicker))
      #v(1pt)
      #text(size: 12pt, weight: "semibold", c.title)
      #v(5pt)
      #blocks(c.body)
      #blocks(c.watch)
      #if c.classical.len() > 0 [
        #text(size: 8.6pt, fill: MUTED)[#blocks(c.classical)]
      ]
      #if c.at("score", default: none) != none [
        #v(3pt)
        #chip(d.texts.score, c.score)
      ]
    ],
    image("icon_" + c.icon + ".svg", width: 22pt)))

#let wchart(path, label) = block(
  width: 100%, fill: WASH, stroke: 0.5pt + RULE, radius: 6pt, inset: 10pt, breakable: false,
  align(center)[
    #image(path, width: 100%)
    #v(3pt)
    #text(size: 8.2pt, fill: MUTED, label)
  ])

#let wchartrow(a, b, la, lb) = {
  let cells = ()
  if a != "" { cells.push(wchart(a, la)) }
  if b != "" { cells.push(wchart(b, lb)) }
  if cells.len() > 0 { grid(columns: cells.map(c => 1fr), gutter: 12pt, ..cells) }
}

#let wbirth() = block(
  width: 100%, inset: 16pt, radius: 8pt, stroke: 0.6pt + RULE, fill: WASH, breakable: false,
  {
    grid(
      columns: (auto, 1fr), column-gutter: 14pt, align: horizon,
      circle(radius: 24pt, fill: ACC, align(center + horizon,
        text(size: 15pt, weight: "semibold", fill: rgb("#1c1932"), d.birth_card.initials))),
      text(font: DISP, size: 15pt, fill: INK, d.birth_card.name))
    v(10pt)
    orn()
    v(9pt)
    for r in d.birth_card.rows {
      grid(
        columns: (18pt, 104pt, 1fr), column-gutter: 8pt, align: horizon,
        image("icon_" + r.at(0) + ".svg", width: 14pt),
        text(size: 9pt, fill: MUTED, r.at(1)),
        text(size: 10.5pt, r.at(2)))
      v(6pt)
    }
  })

#let wverdict() = block(breakable: false, {
  wsection(d.verdict.title)
  align(center)[
    #box(width: 58%)[
      #image("verdict.svg", width: 100%)
      #place(bottom + center, dy: -26pt, text(size: 16pt, weight: "semibold", fill: ACC, d.verdict.label))
    ]
    #v(2pt)
    #text(size: 11pt, weight: "semibold", d.verdict.score)
    #v(2pt)
    #text(size: 9pt, fill: MUTED, d.verdict.note)
  ]
})

#wcover()
#counter(page).update(1)
#set page(paper: "a4", margin: (x: 54pt, top: 64pt, bottom: 58pt), header: wrunning, footer: wfooter, foreground: SAMPLE_FG)

#wsection(d.texts.birth_details)
#wbirth()
#v(4pt)
#blocks(d.scope)

#if d.d1_north != "" or d.d1_south != "" [
  #block(breakable: false)[
    #wsection(d.texts.charts_d1)
    #wchartrow(d.d1_north, d.d1_south, d.texts.north, d.texts.south)
  ]
]

#if d.d9_north != "" or d.d9_south != "" [
  #block(breakable: false)[
    #wsection(d.texts.charts_d9)
    #wchartrow(d.d9_north, d.d9_south, d.texts.north, d.texts.south)
  ]
]

#wverdict()

#wsection(d.texts.brief_title)
#wpanel(blocks(d.brief))

#wsection(d.texts.houses_title)
#datatable(d.houses)
#wsection(d.texts.houses_read)
#blocks(d.houses_intro)
#for c in d.house_cards [
  #card(c)
]

#if d.planet_cards.len() > 0 [
  #wsection(d.texts.planets_title)
  #for c in d.planet_cards [
    #card(c)
  ]
]

#if d.dasha != none [
  #wsection(d.texts.dasha_title)
  #kvtable(d.dasha.summary)
]

#if d.windows.len() > 0 [
  #wsection(d.texts.windows_title)
  #blocks(d.windows_note)
  #v(4pt)
  #datatable(d.period_table)
  #v(4pt)
  #text(size: 8.6pt, fill: MUTED)[#blocks(d.period_key)]
  #if d.running.len() > 0 [
    #v(6pt)
    #wpanel(blocks(d.running))
  ]
  #v(8pt)
  #for m in d.windows [
    #block(breakable: false, below: 8pt, grid(
      columns: (120pt, 1fr), gutter: 12pt,
      text(weight: "semibold", fill: ACC, size: 9.4pt, m.at(0)),
      blocks(m.at(1))))
  ]
]

#if d.at("actions", default: none) != none [
  #wsection(d.texts.actions_title)
  #wpanel(blocks(d.actions))
]

#if d.yogas.rows.len() > 0 [
  #wsection(d.texts.yogas_title)
  #datatable(d.yogas)
]

#if d.remedies.len() > 0 [
  #wsection(d.texts.remedies_title)
  #wpanel(blocks(d.remedies))
]

#wsection(d.texts.about_title)
#blocks(d.about)
"""

_LIFE_BOOK_BODY = """
#cover(d.subject)
#counter(page).update(1)
#set page(paper: "a4", margin: (x: 52pt, top: 60pt, bottom: 56pt), header: running, footer: SAMPLE_FOOT, foreground: SAMPLE_FG)

#let section(title) = block(above: 16pt, below: 8pt, {
  text(font: DISP, size: 13pt, fill: ACC, title)
  v(3pt)
  line(length: 100%, stroke: 0.7pt + RULE)
})

#let vedic(path, label) = align(center)[
  #image(path, width: 100%)
  #v(3pt)
  #text(size: 8.2pt, fill: MUTED, label)
]

#section(d.texts.birth_details)
#kvtable(d.birth)

#if d.d1_north != "" or d.d1_south != "" {
  block(breakable: false, {
    section(d.texts.d1_title)
    let cells = ()
    if d.d1_north != "" { cells.push(vedic(d.d1_north, d.texts.north_indian)) }
    if d.d1_south != "" { cells.push(vedic(d.d1_south, d.texts.south_indian)) }
    grid(columns: cells.map(c => 1fr), gutter: 14pt, ..cells)
  })
}

#if d.d9_north != "" or d.d9_south != "" {
  block(breakable: false, {
    section(d.texts.d9_title)
    let cells = ()
    if d.d9_north != "" { cells.push(vedic(d.d9_north, d.texts.north_indian)) }
    if d.d9_south != "" { cells.push(vedic(d.d9_south, d.texts.south_indian)) }
    grid(columns: cells.map(c => 1fr), gutter: 14pt, ..cells)
  })
}

#section(d.texts.planetary_positions)
#datatable(d.positions)

#section(d.texts.houses)
#datatable(d.houses)

#if d.aspects.rows.len() > 0 [
  #section(d.texts.aspects)
  #datatable(d.aspects)
]

#if d.ashtakavarga.rows.len() > 0 [
  #section(d.texts.ashtakavarga_title)
  #datatable(d.ashtakavarga)
]

#if d.ashtakavarga_note != "" [
  #v(4pt)
  #text(size: 9.2pt, fill: MUTED, style: "italic", d.ashtakavarga_note)
]

#section(d.texts.vargas_title)
#datatable(d.vargas)

#section(d.texts.yogas_title)
#datatable(d.yogas)

#if d.dasha != none [
  #section(d.texts.dasha)
  #kvtable(d.dasha.summary)
  #v(8pt)
  #datatable(d.dasha.table)

  #v(8pt)
  #section(d.texts.antardasha_title)
  #datatable(d.dasha.antardasha)
]

#if d.houses_detailed.len() > 0 [
  #section(d.texts.houses_detailed_title)
  #blocks(d.houses_detailed)
]

#if d.planets_detailed.len() > 0 [
  #section(d.texts.planets_detailed_title)
  #blocks(d.planets_detailed)
]

#if d.varshphal.len() > 0 [
  #section(d.varshphal_title)
  #grid(
    columns: (auto, 1fr),
    gutter: 12pt,
    ..d.varshphal.map(m => (
      text(weight: "bold", fill: ACC, m.at(0)),
      blocks(m.at(1))
    )).flatten()
  )
]

#if d.upcoming.len() > 0 [
  #v(6pt)
  #blocks(d.upcoming)
]

#if d.house_summary.len() > 0 [
  #section(d.texts.house_summary_title)
  #blocks(d.house_summary)
]

#if d.remedies_detailed.len() > 0 [
  #section(d.texts.remedies_detailed_title)
  #blocks(d.remedies_detailed)
]

#if d.omitted.len() > 0 [
  #section(d.texts.omitted_title)
  #blocks(d.omitted)
]
"""

_QUESTIONS_BODY = """
#cover(d.subject)
#counter(page).update(1)
#set page(paper: "a4", margin: (x: 54pt, top: 64pt, bottom: 58pt), header: running)

#for q in d.items {
  block(breakable: true, width: 100%, above: 0pt, below: 22pt)[
    #grid(columns: (1fr, auto), align: (left + horizon, right + horizon),
      text(font: DISP, size: 9pt, fill: ACC, "QUESTION " + str(q.n)),
      text(size: 8.2pt, fill: MUTED, q.asked_at))
    #v(2pt)
    #line(length: 100%, stroke: 0.7pt + RULE)
    #v(7pt)
    #text(size: 13pt, weight: "medium", q.question)
    #v(6pt)
    #{ for c in q.chips { chip(c.at(0), c.at(1)); h(5pt) } }
    #v(9pt)
    #blocks(q.blocks)
  ]
}

#if d.items.len() == 0 [
  #v(40pt)
  #align(center, text(fill: MUTED, style: "italic",
    "No questions have been asked on this account yet."))
]
"""

_CHART_BODY = """
#cover(d.subject)
#counter(page).update(1)
#set page(paper: "a4", margin: (x: 54pt, top: 64pt, bottom: 58pt), header: running)

#let section(title) = block(above: 16pt, below: 8pt, {
  text(font: DISP, size: 12.5pt, fill: ACC, title)
  v(3pt)
  line(length: 100%, stroke: 0.6pt + RULE)
})

#section(d.texts.birth_details)
#kvtable(d.birth)

#if d.note != "" [
  #v(6pt)
  #block(inset: (left: 10pt), stroke: (left: 2pt + RULE),
    text(size: 8.8pt, fill: MUTED, style: "italic", d.note))
]

#let vedic(path, label) = align(center)[
  #image(path, width: 100%)
  #v(3pt)
  #text(size: 8.2pt, fill: MUTED, label)
]

#if d.d1_north != "" or d.d1_south != "" {
  section(d.texts.d1_title)
  let cells = ()
  if d.d1_north != "" { cells.push(vedic(d.d1_north, d.texts.north_indian)) }
  if d.d1_south != "" { cells.push(vedic(d.d1_south, d.texts.south_indian)) }
  grid(columns: cells.map(c => 1fr), gutter: 14pt, ..cells)
}

#if d.d9_north != "" or d.d9_south != "" {
  section(d.texts.d9_title)
  let cells = ()
  if d.d9_north != "" { cells.push(vedic(d.d9_north, d.texts.north_indian)) }
  if d.d9_south != "" { cells.push(vedic(d.d9_south, d.texts.south_indian)) }
  grid(columns: cells.map(c => 1fr), gutter: 14pt, ..cells)
}

#section(d.texts.vargas_title)
#datatable(d.vargas)

#section(d.texts.yogas_title)
#datatable(d.yogas)

#section(d.texts.planetary_positions)
#datatable(d.positions)

#section(d.texts.houses)
#datatable(d.houses)

#if d.aspects.rows.len() > 0 [
  #section(d.texts.aspects)
  #datatable(d.aspects)
]

#if d.dasha != none [
  #section(d.texts.dasha)
  #kvtable(d.dasha.summary)
  #v(8pt)
  #datatable(d.dasha.table)
  
  #v(8pt)
  #section(d.texts.antardasha_title)
  #datatable(d.dasha.antardasha)
]

#if d.houses_detailed.len() > 0 [
  #section(d.texts.houses_detailed_title)
  #blocks(d.houses_detailed)
]

#if d.planets_detailed.len() > 0 [
  #section(d.texts.planets_detailed_title)
  #blocks(d.planets_detailed)
]

#if d.remedies_detailed.len() > 0 [
  #section(d.texts.remedies_detailed_title)
  #blocks(d.remedies_detailed)
]

#if d.varshphal.len() > 0 [
  #section(d.texts.varshphal_title)
  #grid(
    columns: (auto, 1fr),
    gutter: 12pt,
    ..d.varshphal.map(m => (
      text(weight: "bold", fill: ACC, m.at(0)),
      blocks(m.at(1))
    )).flatten()
  )
]

#if d.upcoming.len() > 0 [
  #section(d.texts.upcoming_title)
  #blocks(d.upcoming)
]

#if d.house_summary.len() > 0 [
  #section(d.texts.house_summary_title)
  #blocks(d.house_summary)
]
"""


_PALETTE_PAPER = """
#let INK   = rgb("#1d1c26")
#let MUTED = rgb("#6b6879")
#let RULE  = rgb("#d8d3c8")
#let ACC   = rgb("#8a6a2f")
#let WASH  = rgb("#faf7f1")
"""

_PALETTE_NIGHT = """
#let INK   = rgb("#ece7f5")
#let MUTED = rgb("#a39dbb")
#let RULE  = rgb("#3a3552")
#let ACC   = rgb("#d4af6a")
#let WASH  = rgb("#1c1932")
#set page(background: {
  image("stars.png", width: 100%, height: 100%)
  place(top + left, dx: 16pt, dy: 16pt,
    rect(width: 100% - 32pt, height: 100% - 32pt, stroke: 0.6pt + rgb("#d4af6a66")))
})
"""


@functools.lru_cache(maxsize=1)
def _starfield_png() -> bytes:
    """A night-sky backdrop for the night theme, drawn once and cached. Fixed seed, so it is the same every time."""
    w, h = 595, 842
    rnd = random.Random(1986)
    rows = [[0] * (3 * w) for _ in range(h)]
    for y in range(h):
        row = rows[y]
        for x in range(w):
            haze = max(0.0, 1 - ((x - w * 0.45) ** 2 / (w * 0.7) ** 2 + (y - h * 0.35) ** 2 / (h * 0.6) ** 2))
            row[3 * x] = int(8 + 22 * haze)
            row[3 * x + 1] = int(7 + 10 * haze)
            row[3 * x + 2] = int(13 + 14 * haze)
    for _ in range(420):
        x, y = rnd.randrange(w), rnd.randrange(h)
        k = rnd.uniform(0.25, 1.0)
        tint = (236, 226, 200) if rnd.random() < 0.7 else (196, 210, 240)
        for i in range(3):
            rows[y][3 * x + i] = min(255, int(tint[i] * k))
        if k > 0.8 and 1 <= x < w - 1 and 1 <= y < h - 1:
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                for i in range(3):
                    rows[y + dy][3 * (x + dx) + i] = min(255, int(tint[i] * 0.45))
    raw = b"".join(b"\x00" + bytes(r) for r in rows)

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def _verdict_svg(total: int) -> str:
    """A three-band gauge (strained, mixed, supportive); the band the score falls in is solid, the others faded."""
    cx, cy, r = 100, 100, 80

    def pt(deg: float) -> str:
        return f"{cx + r * math.cos(math.radians(deg)):.2f} {cy - r * math.sin(math.radians(deg)):.2f}"

    bands = ((180, 120, "#b5657a"), (120, 60, "#c9a45c"), (60, 0, "#7fb69a"))
    which = 0 if total <= -1 else 2 if total >= 3 else 1
    arcs = "".join(
        f'<path d="M{pt(a)} A{r} {r} 0 0 1 {pt(b)}" stroke="{c}" stroke-width="12" fill="none" '
        f'opacity="{1 if i == which else 0.28}"/>'
        for i, (a, b, c) in enumerate(bands))
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 112">{arcs}</svg>'


def _card_data(cards: list[dict]) -> list[dict]:
    out = []
    for c in cards:
        item = dict(c)
        item["body"] = markdown_blocks(c["body"])
        item["watch"] = markdown_blocks(f"*{c['watch']}*") if c.get("watch") else []
        item["classical"] = markdown_blocks("\n\n".join(c["classical"])) if c.get("classical") else []
        out.append(item)
    return out


def _typst_string_array(values) -> str:
    return "(" + ", ".join(json.dumps(v) for v in values) + ",)"


def _template(body: str, theme: str = "paper") -> str:
    """The prelude with the font stacks substituted in, then the document body.

    Plain `replace` rather than %-formatting or f-strings: the Typst source is
    full of `%` (every `width: 100%`) and `{}` (every code block).
    """
    palette = _PALETTE_NIGHT if theme == "night" else _PALETTE_PAPER
    return (
        _PRELUDE
        .replace("@@PALETTE@@", palette)
        .replace("@@BODY@@", _typst_string_array(BODY_FONTS))
        .replace("@@DISPLAY@@", _typst_string_array(DISPLAY_FONTS))
        .replace("@@MONO@@", _typst_string_array(MONO_FONTS))
        + body
    )


def _compile(body: str, data: dict, files: dict[str, str | bytes] | None = None) -> bytes:
    """Write a throwaway Typst project and compile it to PDF bytes."""
    if typst is None:                   # pragma: no cover - defensive
        raise RuntimeError("The `typst` package is not installed; PDF export is unavailable.")
    root = tempfile.mkdtemp(prefix="astro_pdf_")
    try:
        for name, content in (files or {}).items():
            if isinstance(content, bytes):
                with open(os.path.join(root, name), "wb") as fh:
                    fh.write(content)
            else:
                with open(os.path.join(root, name), "w", encoding="utf-8") as fh:
                    fh.write(content)
        with open(os.path.join(root, "data.json"), "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False)
        entry = os.path.join(root, "report.typ")
        with open(entry, "w", encoding="utf-8") as fh:
            fh.write(_template(body, data.get("theme", "paper")))
        return typst.compile(entry, root=root, font_paths=font_paths(),
                             sys_inputs={"data": "data.json"})
    finally:
        shutil.rmtree(root, ignore_errors=True)


# --------------------------------------------------------------------------
# Route 1 — question history
# --------------------------------------------------------------------------

def _local(value: dt.datetime | None) -> str:
    if value is None:
        return ""
    return value.strftime("%d %b %Y, %H:%M")


def questions_pdf(rows, *, brand: str, site: str, user_name: str,
                  user_email: str = "", subtitle: str = "") -> bytes:
    """A PDF of one user's questions and answers.

    `rows` are QuestionLog objects, already filtered to that user by the caller.
    """
    today = dt.datetime.now()
    languages = {(r.language or "en") for r in rows}
    items = []
    for number, row in enumerate(rows, start=1):
        chips = []
        if row.topic:
            chips.append(["Topic", str(row.topic).replace("_", " ")])
        if row.verdict:
            chips.append(["Verdict", str(row.verdict)])
        if (row.language or "en") != "en":
            chips.append(["Language", str(row.language)])
        items.append({
            "n": number,
            "question": (row.question or "").strip() or "(no question recorded)",
            "asked_at": _local(row.created_at),
            "chips": chips,
            "blocks": markdown_blocks(row.answer or row.answer_engine or ""),
        })

    cover = [["Prepared for", user_name or user_email or "Guest"]]
    if user_email and user_email != user_name:
        cover.append(["Account", user_email])
    cover.append(["Questions", str(len(items))])
    cover.append(["Generated", today.strftime("%d %B %Y")])

    data = {
        "brand": brand,
        "title": "Questions & Answers",
        "subject": subtitle or "Your consultation record",
        # The answers' own language when they share one (shaping uses it for
        # language-specific glyph forms, e.g. Marathi's); the labels stay English.
        "lang": (next(iter(languages)) if len(languages) == 1
                 and re.fullmatch(r"[a-z]{2,3}", next(iter(languages))) else "en"),
        "cover": cover,
        "footer": f"{brand} \u00b7 {site}",
        "items": items,
    }
    return _compile(_QUESTIONS_BODY, data)


# --------------------------------------------------------------------------
# Route 2 — chart report
# --------------------------------------------------------------------------

_SVG_ENCODINGS = ("utf-8", "cp1252", "latin-1")


def _read_svg(path: str) -> str:
    """Read an SVG stellium wrote.

    `draw_vedic()` opens its output with the platform's default encoding, so on
    a Windows host the degree sign lands as cp1252 byte 0xB0 and Typst — which
    only accepts UTF-8 — refuses the file. Decode defensively and hand Typst
    UTF-8 whatever the source was.
    """
    raw = Path(path).read_bytes()
    for encoding in _SVG_ENCODINGS:
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


class VargaChartWrapper:
    def __init__(self, original_chart, division: str):
        self.metadata = getattr(original_chart.chart, "metadata", {})
        self.datetime = getattr(original_chart.chart, "datetime", None)
        self.location = getattr(original_chart.chart, "location", None)
        
        # Compute the varga signs
        from .astro.vargas import divisional_chart
        v_data = divisional_chart(original_chart, division)
        lagna_sign = v_data["lagna"]["sign"] if isinstance(v_data["lagna"], dict) else v_data["lagna"]
        
        from .astro.panchang import SIGNS
        lagna_idx = SIGNS.index(lagna_sign)
        
        class HouseMock:
            cusps = [lagna_idx * 30.0] * 12
        self._houses = HouseMock()
        
        self._planets = []
        class PlanetMock:
            def __init__(self, name, longitude, speed_longitude):
                self.name = name
                self.longitude = longitude
                self.speed_longitude = speed_longitude
                
        for pl_name, pl_info in v_data["positions"].items():
            if pl_name == "Lagna":
                continue
            pl_sign = pl_info["sign"]
            pl_idx = SIGNS.index(pl_sign)
            
            orig_pl = original_chart.chart.get_object(pl_name)
            speed = -1.0 if (orig_pl and orig_pl.speed_longitude and orig_pl.speed_longitude < 0) else 1.0
            
            self._planets.append(PlanetMock(pl_name, pl_idx * 30.0 + 15.0, speed))
            
    def get_houses(self):
        return self._houses
        
    def get_planets(self):
        return self._planets
        
    def get_object(self, name):
        for p in self._planets:
            if p.name == name:
                return p
        return None


def _vedic_svgs(session) -> dict[str, str]:
    """Rashi (D1) and Navamsa (D9) squares for North and South Indian, as SVG source."""
    out: dict[str, str] = {}
    scratch = tempfile.mkdtemp(prefix="astro_vedic_")
    try:
        from stellium.visualization.vedic.north_indian import NorthIndianRenderer
        from stellium.visualization.vedic.south_indian import SouthIndianRenderer
        
        # 1. Rashi D1
        for style, name in (("north_indian", "d1_north"), ("south_indian", "d1_south")):
            target = os.path.join(scratch, f"{name}.svg")
            try:
                session.chart.draw_vedic(target, style=style, theme="classic", size=520)
                out[name] = _read_svg(target)
            except Exception:
                pass
                
        # 2. Navamsa D9
        try:
            d9_wrapper = VargaChartWrapper(session, "D9")
            for name, renderer_cls in (("d9_north", NorthIndianRenderer), ("d9_south", SouthIndianRenderer)):
                target = os.path.join(scratch, f"{name}.svg")
                try:
                    renderer = renderer_cls(size=520, theme="classic")
                    renderer.render_to_file(d9_wrapper, target)
                    out[name] = _read_svg(target)
                except Exception:
                    pass
        except Exception:
            pass
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    return out


def _state(start: dt.datetime, end: dt.datetime, when: dt.datetime) -> str:
    if start <= when < end:
        return "current"
    return "past" if end <= when else "ahead"


def _mahadasha_periods(
    session, when: dt.datetime,
) -> tuple[list[tuple[str, int, dt.datetime, dt.datetime]], dt.datetime]:
    """The 120-year mahadasha cycle as datetimes, plus `when` made comparable.

    `chart_service.vimshottari()` computes this ladder internally but only
    returns the current period plus the next three, which is not a dasha table.
    The arithmetic below is the same cycle over the same imported constants; if
    `chart_service` ever exposes the ladder, delete this and call it.

    Kept separate from `_dasha_ladder` so the antardasha table can start from a
    real timestamp. It used to re-parse the mahadasha's already-formatted
    "%d %b %Y" string, which threw away the time of day and let all nine
    sub-period boundaries drift up to a day away from the same figures shown
    on the dashboard.
    """
    moon = session.chart.get_object("Moon")
    span = 360.0 / 27.0
    index = int(moon.longitude // span) % 27
    fraction = (moon.longitude % span) / span
    start_lord = index % 9

    birth = session.birth.local_datetime
    cursor = birth - dt.timedelta(days=fraction * VIMSHOTTARI[start_lord][1] * SIDEREAL_YEAR)
    if when.tzinfo is None:
        when = when.replace(tzinfo=birth.tzinfo)

    periods: list[tuple[str, int, dt.datetime, dt.datetime]] = []
    for step in range(9):
        lord, years = VIMSHOTTARI[(start_lord + step) % 9]
        end = cursor + dt.timedelta(days=years * SIDEREAL_YEAR)
        periods.append((lord, years, cursor, end))
        cursor = end
    return periods, when


def _dasha_ladder(session, when: dt.datetime) -> list[list[str]]:
    """The full 120-year mahadasha sequence from the sidereal Moon."""
    periods, when = _mahadasha_periods(session, when)
    return [
        [lord, f"{years}", start.strftime("%d %b %Y"),
         end.strftime("%d %b %Y"), _state(start, end, when)]
        for lord, years, start, end in periods
    ]


def _antardasha_ladder(session, when: dt.datetime) -> list[list[str]]:
    """The nine antardashas of the running mahadasha."""
    periods, when = _mahadasha_periods(session, when)
    active = next(
        ((lord, years, start) for lord, years, start, end in periods
         if start <= when < end),
        None,
    )
    if active is None:                  # `when` outside the 120-year cycle
        lord, years, start, _ = periods[0]
        active = (lord, years, start)
    m_lord, m_years, cursor = active

    order = [lord for lord, _ in VIMSHOTTARI]
    m_idx = order.index(m_lord)

    rows: list[list[str]] = []
    for step in range(9):
        a_lord, a_years = VIMSHOTTARI[(m_idx + step) % 9]
        end = cursor + dt.timedelta(
            days=(m_years * a_years / 120.0) * SIDEREAL_YEAR)
        rows.append([a_lord, cursor.strftime("%d %b %Y"),
                     end.strftime("%d %b %Y"), _state(cursor, end, when)])
        cursor = end
    return rows


def _current_mahadasha(dasha: dict | None) -> dict:
    """Lord and dates of the running mahadasha, always in English."""
    if not dasha:
        return {}
    for lord, years, start, end, state in dasha["table"]["rows"]:
        if state == "current":
            return {"lord": lord, "years": years, "start": start, "end": end}
    return {}


def _varga_grid(session) -> dict:
    """Returns a table of planet signs across D1, D3, D7, D9, D10, D12."""
    from .astro.vargas import divisional_chart
    divisions = ["D1", "D3", "D7", "D9", "D10", "D12"]
    planets = ["Sun", "Moon", "Mars", "Mercury", "Jupiter", "Venus", "Saturn", "Rahu", "Ketu", "Lagna"]
    
    v_charts = {}
    for div in divisions:
        if div == "D1":
            # The bundle calls the nodes "True Node"/"South Node"; the vargas
            # module calls them Rahu/Ketu. Looking them up under the Vedic name
            # found nothing, so both nodes printed "—" in the D1 column while
            # every other division had them.
            objects = session.bundle["objects"]
            aliases = {"Rahu": ("Rahu", "True Node", "Mean Node"),
                       "Ketu": ("Ketu", "South Node")}
            d1: dict[str, str] = {}
            for p in planets:
                for candidate in aliases.get(p, (p,)):
                    if candidate in objects:
                        d1[p] = objects[candidate]["sign"]
                        break
            v_charts[div] = {"Lagna": objects["ASC"]["sign"], "positions": d1}
        else:
            try:
                v_data = divisional_chart(session, div)
                lag_sign = v_data["lagna"]["sign"] if isinstance(v_data["lagna"], dict) else v_data["lagna"]
                v_charts[div] = {
                    "Lagna": lag_sign,
                    "positions": {p: v_data["positions"][p]["sign"] for p in planets if p in v_data["positions"]}
                }
            except Exception:
                v_charts[div] = {"Lagna": "\u2014", "positions": {}}
                
    rows = []
    for p in planets:
        row = [p]
        for div in divisions:
            if p == "Lagna":
                sign = v_charts[div]["Lagna"]
            else:
                sign = v_charts[div]["positions"].get(p, "\u2014")
            row.append(sign)
        rows.append(row)
        
    return {
        "headers": ["Object", "D1 (Rashi)", "D3", "D7", "D9 (Nav)", "D10 (Das)", "D12 (Dvad)"],
        "cols": [0, 1, 1, 1, 1, 1, 1],
        "rows": rows
    }


# Keyed on the yoga's `key`, not its display `name`. The engine varies the name
# with the finding — "Neecha Bhanga" becomes "Neecha Bhanga Raja Yoga" when the
# cancellation also builds a raja yoga, and the Mahapurusha yogas are named for
# the planet (Ruchaka, Bhadra, ...) rather than for the family. Matching on the
# name meant those rows fell through and printed an English classical paragraph
# in the middle of the Hindi report. `key` is the stable identifier.
_YOGA_TRANSLATIONS = {
    "neecha_bhanga": {
        "name": "नीचभंग योग",
        "note": "नीच राशि में स्थित ग्रह का नीचत्व भंग हो गया है, जिससे यह ग्रह अशुभ फल नहीं देगा बल्कि संघर्ष के बाद अपार सफलता और पद-प्रतिष्ठा प्रदान करेगा।"
    },
    "neecha_bhanga_raja": {
        "name": "नीचभंग राजयोग",
        "note": "नीच ग्रह का भंग होकर राजयोग में परिवर्तित होना अत्यंत शुभ है। प्रारंभिक संघर्ष के पश्चात जातक को असाधारण उन्नति, अधिकार और प्रतिष्ठा प्राप्त होती है।"
    },
    "neecha": {
        "name": "अभंग नीच स्थिति",
        "note": "ग्रह नीच राशि में स्थित है और शास्त्रोक्त भंग की कोई शर्त पूरी नहीं हो रही। इस ग्रह से संबंधित क्षेत्रों में अतिरिक्त परिश्रम और धैर्य अपेक्षित है।"
    },
    "dhana": {
        "name": "धन योग",
        "note": "त्रिकोण (नवम) और लाभ (एकादश) भाव के स्वामियों के मध्य संबंध से शुभ धन योग बनता है, जो जीवन में निरंतर आय, संपत्ति और समृद्धि की वृद्धि कराता है।"
    },
    "raja": {
        "name": "राजयोग",
        "note": "केंद्र और त्रिकोण के स्वामियों का शुभ युति या दृष्टि संबंध राजयोग का निर्माण करता है, जो उच्च अधिकार, करियर में उन्नति और समाज में प्रतिष्ठा दिलाता है।"
    },
    "budha_aditya": {
        "name": "बुधादित्य योग",
        "note": "सूर्य और बुध की एक ही राशि में युति से बुधादित्य योग बनता है, जो तीव्र कुशाग्र बुद्धि, विश्लेषणात्मक क्षमता और बौद्धिक सफलता प्रदान करता है।"
    },
    "chandra_mangala": {
        "name": "चंद्र-मंगल योग",
        "note": "चंद्रमा और मंगल का शुभ संबंध व्यापारिक सूझबूझ, आर्थिक मजबूती और निरंतर धन प्रवाह का निर्माण करता है।"
    },
    "gaja_kesari": {
        "name": "गजकेसरी योग",
        "note": "गुरु और चंद्रमा का परस्पर केंद्र संबंध गजकेसरी योग बनाता है, जो जातक को ज्ञान, प्रसिद्धि, दीर्घायु और समाज में सर्वोच्च सम्मान प्रदान करता है।"
    },
    "ruchaka": {
        "name": "रुचक योग (पंच महापुरुष)",
        "note": "मंगल का स्वराशि या उच्च राशि में केंद्र में स्थित होना रुचक योग बनाता है, जो अद्भुत साहस, नेतृत्व क्षमता और शारीरिक बल प्रदान करता है।"
    },
    "bhadra": {
        "name": "भद्र योग (पंच महापुरुष)",
        "note": "बुध का स्वराशि या उच्च राशि में केंद्र में स्थित होना भद्र योग बनाता है, जो तीव्र बुद्धि, वाक्पटुता और व्यापारिक कौशल प्रदान करता है।"
    },
    "hamsa": {
        "name": "हंस योग (पंच महापुरुष)",
        "note": "बृहस्पति का स्वराशि या उच्च राशि में केंद्र में स्थित होना हंस योग बनाता है, जो ज्ञान, धर्मपरायणता, सम्मान और शुभ आचरण प्रदान करता है।"
    },
    "malavya": {
        "name": "मालव्य योग (पंच महापुरुष)",
        "note": "शुक्र का स्वराशि या उच्च राशि में केंद्र में स्थित होना मालव्य योग बनाता है, जो सौंदर्य, कलात्मक रुचि, वैभव और सुखमय दांपत्य प्रदान करता है।"
    },
    "sasa": {
        "name": "शश योग (पंच महापुरुष)",
        "note": "शनि का स्वराशि या उच्च राशि में केंद्र में स्थित होना शश योग बनाता है, जो अनुशासन, दीर्घकालिक सफलता और जनसमूह पर अधिकार प्रदान करता है।"
    },
    # Both the formed dosha and its absence carry key "kemadruma"; the engine
    # separates them with the `formed` flag, and they mean opposite things.
    "kemadruma": {
        "name": "केमद्रुम योग",
        "note": "चंद्रमा के दोनों ओर तथा साथ कोई ग्रह न होने से केमद्रुम योग बनता है। शास्त्र इसे मानसिक अस्थिरता और संघर्ष का सूचक मानते हैं, किंतु इसका फल संपूर्ण कुंडली के बल पर ही आंका जाता है।"
    },
    "kemadruma__absent": {
        "name": "केमद्रुम योग (भंग)",
        "note": "चंद्रमा के साथ या उसके निकट ग्रहों की उपस्थिति से केमद्रुम दोष का निर्माण नहीं हो रहा, जो सामान्य एवं शुभ स्थिति है।"
    },
    # -- Nabhasa yogas (32) — app/astro/vargas.py's nabhasa_yogas(), from
    # Brihat Jataka ch. 12. Names are the standard Sanskrit terms; notes are
    # this project's own condensed Hindi phrasing of the classical meaning.
    "rajju": {"name": "रज्जु योग",
              "note": "सभी सात ग्रहों का चर राशियों में स्थित होना रज्जु योग बनाता है, जो विदेश यात्रा की प्रवृत्ति और दूसरों की समृद्धि के प्रति ईर्ष्या का सूचक है।"},
    "musala": {"name": "मुसल योग",
               "note": "सभी सात ग्रहों का स्थिर राशियों में स्थित होना मुसल योग बनाता है, जो सम्मान, समृद्धि और अनेक कार्यों में एक साथ संलग्नता प्रदान करता है।"},
    "nala": {"name": "नल योग",
             "note": "सभी सात ग्रहों का द्विस्वभाव राशियों में स्थित होना नल योग बनाता है, जो असामान्य शारीरिक बनावट के साथ स्थिर विचार, धन और निपुणता प्रदान करता है।"},
    "srik": {"name": "श्रीक योग (माला योग)",
             "note": "बुध, गुरु और शुक्र का केंद्र भावों में स्थित होना श्रीक योग बनाता है, जो सुख-सुविधा और सहज समृद्धिपूर्ण जीवन प्रदान करता है।"},
    "sarpa": {"name": "सर्प योग",
              "note": "सूर्य, मंगल और शनि का केंद्र भावों में स्थित होना सर्प योग बनाता है, जो श्रीक योग के विपरीत अनेक मोर्चों पर कठिनाई का सूचक है।"},
    "gada": {"name": "गद योग",
             "note": "सभी सात ग्रहों का दो निकटवर्ती केंद्र भावों में सीमित होना गद योग बनाता है, जो यज्ञ-कर्म, धन-संचय और निरंतर परिश्रम की प्रवृत्ति देता है।"},
    "sakata": {"name": "शकट योग",
               "note": "सभी सात ग्रहों का केवल लग्न और सप्तम भाव में सीमित होना शकट योग बनाता है, जो वाहन-परिवहन से जीविका, रोग-प्रवृत्ति और दांपत्य में तनाव का सूचक है।"},
    "vihaga": {"name": "विहग योग",
               "note": "सभी सात ग्रहों का केवल चतुर्थ और दशम भाव में सीमित होना विहग योग बनाता है, जो यात्रा-प्रियता, संदेशवाहक कार्य और विवादों की प्रवृत्ति देता है।"},
    "sringataka": {"name": "शृंगाटक योग",
                   "note": "सभी सात ग्रहों का लग्न, पंचम और नवम भाव में सीमित होना शृंगाटक योग बनाता है, जिसमें सुख जीवन के अंतिम भाग में प्राप्त होता है।"},
    "hala": {"name": "हल योग",
             "note": "सभी सात ग्रहों का द्वितीय-षष्ठ-दशम, या तृतीय-सप्तम-एकादश, या चतुर्थ-अष्टम-द्वादश भावों में सीमित होना हल योग बनाता है, जो कृषि या भूमि से जुड़े श्रमपूर्ण जीवन का सूचक है।"},
    "vapi": {"name": "वापी योग",
             "note": "सभी सात ग्रहों का पणफर (द्वितीय-पंचम-अष्टम-एकादश) या आपोक्लिम (तृतीय-षष्ठ-नवम-द्वादश) भावों में सीमित होना वापी योग बनाता है, जो दीर्घकाल तक सीमित सुख तथा धन-संचय की प्रवृत्ति देता है।"},
    "yupa": {"name": "यूप योग",
             "note": "सभी सात ग्रहों का लग्न से चतुर्थ भाव तक सीमित होना यूप योग बनाता है, जो दान-पुण्य और धार्मिक कर्मकांड की प्रवृत्ति देता है।"},
    "ishu": {"name": "इषु योग (बाण योग)",
             "note": "सभी सात ग्रहों का चतुर्थ से सप्तम भाव तक सीमित होना इषु योग बनाता है, जो कठोर स्वभाव, दंड-व्यवस्था या शस्त्र-निर्माण से जुड़ाव का सूचक है।"},
    "sakti": {"name": "शक्ति योग",
              "note": "सभी सात ग्रहों का सप्तम से दशम भाव तक सीमित होना शक्ति योग बनाता है, जो अपने स्तर से नीचे का कार्य करने और सीमित सुख-साधन का सूचक है।"},
    "danda": {"name": "दण्ड योग",
              "note": "सभी सात ग्रहों का दशम, एकादश, द्वादश और लग्न भाव तक सीमित होना दण्ड योग बनाता है, जो प्रियजनों से वियोग तथा निम्नतम साधनों से जीविकोपार्जन का सूचक है।"},
    "nau": {"name": "नौ योग",
            "note": "सभी सात ग्रहों का लग्न से सप्तम भाव तक सीमित होना नौ योग बनाता है, जो व्यापक प्रसिद्धि किंतु खंडित सुख और कंजूसी की प्रवृत्ति देता है।"},
    "kuta": {"name": "कूट योग",
             "note": "सभी सात ग्रहों का चतुर्थ से दशम भाव तक सीमित होना कूट योग बनाता है, जो छल-कपट की प्रवृत्ति तथा रक्षक या कारागार से जुड़े कार्यों का सूचक है।"},
    "chhatra": {"name": "छत्र योग",
                "note": "सभी सात ग्रहों का सप्तम भाव से आरंभ होकर लग्न तक सीमित होना छत्र योग बनाता है, जो अपने परिजनों को सुख देने तथा जीवन के उत्तरार्ध में सुगमता का सूचक है।"},
    "chapa": {"name": "चाप योग",
              "note": "सभी सात ग्रहों का दशम भाव से आरंभ होकर चतुर्थ तक सीमित होना चाप योग बनाता है, जो संघर्षप्रियता तथा जीवन के आरंभ और अंत दोनों में सुख का सूचक है।"},
    "ardha_chandra": {"name": "अर्धचंद्र योग",
                      "note": "सभी सात ग्रहों का पणफर या आपोक्लिम भाव से आरंभ होकर सात लगातार भावों में सीमित होना अर्धचंद्र योग बनाता है, जो सर्वप्रिय एवं सम्मानित व्यक्तित्व का सूचक है।"},
    "samudra": {"name": "समुद्र योग",
                "note": "सभी सात ग्रहों का सम भावों (द्वितीय-चतुर्थ-षष्ठ-अष्टम-दशम-द्वादश) में स्थित होना समुद्र योग बनाता है, जो राजा के समान वैभव और सुख-समृद्धि का सूचक है।"},
    "chakra": {"name": "चक्र योग",
               "note": "सभी सात ग्रहों का विषम भावों (लग्न-तृतीय-पंचम-सप्तम-नवम-एकादश) में स्थित होना चक्र योग बनाता है, जो सम्राट के समान प्रभुत्व और सम्मान का सूचक है।"},
    "vajra": {"name": "वज्र योग",
              "note": "शुभ ग्रहों का लग्न-सप्तम में तथा पाप ग्रहों का चतुर्थ-दशम में सीमित होना वज्र योग बनाता है, जो जीवन के आरंभ और अंत दोनों में सुख तथा साहसी स्वभाव का सूचक है।"},
    "yava": {"name": "यव योग",
             "note": "पाप ग्रहों का लग्न-सप्तम में तथा शुभ ग्रहों का चतुर्थ-दशम में सीमित होना यव योग बनाता है, जो जीवन के मध्य भाग में विशेष सुख और प्रभाव का सूचक है।"},
    "kamala": {"name": "कमल योग",
               "note": "सभी सात ग्रहों का केवल चार केंद्र भावों में स्थित होना कमल योग बनाता है, जो व्यापक ख्याति, संतोष और बहुमुखी सफलता का सूचक है।"},
    "vallaki": {"name": "वल्लकी योग",
                "note": "सातों ग्रहों का सात भिन्न-भिन्न राशियों में स्थित होना वल्लकी योग बनाता है, जो कार्यकुशलता तथा संगीत-नृत्य के प्रति रुचि का सूचक है।"},
    "damini": {"name": "दामिनी योग",
               "note": "सातों ग्रहों का छह राशियों में स्थित होना दामिनी योग बनाता है, जो उदारता और परोपकार की प्रवृत्ति का सूचक है।"},
    "pasa": {"name": "पाश योग",
             "note": "सातों ग्रहों का पाँच राशियों में स्थित होना पाश योग बनाता है, जो परिवार व सेवकों के सहयोग से ईमानदार धनार्जन का सूचक है।"},
    "kedara": {"name": "केदार योग",
               "note": "सातों ग्रहों का चार राशियों में स्थित होना केदार योग बनाता है, जो कृषि-कार्य तथा निरंतर परोपकारी स्वभाव का सूचक है।"},
    "sula": {"name": "शूल योग",
             "note": "सातों ग्रहों का तीन राशियों में स्थित होना शूल योग बनाता है, जो संघर्षप्रिय स्वभाव और धन-लोलुपता के बावजूद निर्धनता का सूचक है।"},
    "yuga": {"name": "युग योग",
             "note": "सातों ग्रहों का दो राशियों में स्थित होना युग योग बनाता है, जो निर्धनता तथा परंपरा-विरुद्ध आचरण की प्रवृत्ति का सूचक है।"},
    "gola": {"name": "गोल योग",
             "note": "सातों ग्रहों का एक ही राशि में स्थित होना गोल योग बनाता है, जो निर्धनता, अस्थिरता तथा निरंतर भ्रमण की प्रवृत्ति का सूचक है।"},
}

# The `group` column is a separate vocabulary from the yoga names.
_YOGA_GROUPS_HI = {
    "Pancha Mahapurusha": "पंच महापुरुष योग",
    "Chandra yoga": "चंद्र योग",
    "Neecha Bhanga": "नीचभंग",
    "Dhana": "धन योग",
    "Raja": "राजयोग",
    "Combination": "ग्रह युति योग",
    "Nabhasa — Asraya": "नभस योग (आश्रय)",
    "Nabhasa — Dala": "नभस योग (दल)",
    "Nabhasa — Akriti": "नभस योग (आकृति)",
    "Nabhasa — Sankhya": "नभस योग (संख्या)",
}


def _yogas_for_prompt(session) -> list[list[str]]:
    """Formed yogas as the engine states them, condition included."""
    from .astro.vargas import yogas
    try:
        formed = yogas(session).get("yogas", [])
    except Exception:                       # pragma: no cover - defensive
        return []
    return [
        [y.get("name", ""), y.get("group", ""),
         ", ".join(y.get("planets") or []) or "—",
         y.get("condition", ""), y.get("note", "")]
        for y in formed
    ]


def _yogas_pdf_table(session, language: str = "en") -> dict:
    """Returns a table of formed yogas."""
    from .astro.vargas import yogas
    try:
        y_data = yogas(session)
        formed = y_data.get("yogas", [])
    except Exception:
        formed = []
        
    rows = []
    for y in formed:
        name_eng = y.get("name", "")
        group_eng = y.get("group", "")
        note_eng = y.get("note", "")
        planets_eng = y.get("planets", [])
        
        if language == "hi":
            key = y.get("key", "")
            # Kemadruma reports under one key whether it formed or not, and the
            # two readings are opposites \u2014 take the flag, not just the key.
            if key == "kemadruma" and y.get("formed") is False:
                key = "kemadruma__absent"
            trans = _YOGA_TRANSLATIONS.get(key, {})
            name = trans.get("name", name_eng)
            group = _YOGA_GROUPS_HI.get(group_eng, group_eng)
            note = trans.get("note", note_eng)
            planets_str = ", ".join([_PLANETS_HI.get(p, p) for p in planets_eng]) if planets_eng else "\u2014"
        elif language in pdf_i18n.REGIONAL:
            # The yoga names and their classical notes exist in English and
            # Hindi only; the regional edition keeps them in English and
            # translates the planets (DIVASTRO-124).
            name, group, note = name_eng, group_eng, note_eng
            planets_str = (", ".join(pdf_i18n.translate(p, language) for p in planets_eng)
                           if planets_eng else "\u2014")
        else:
            name = name_eng
            group = group_eng
            note = note_eng
            planets_str = ", ".join(planets_eng) if planets_eng else "\u2014"
            
        rows.append([name, group, planets_str, note])
        
    if not rows:
        if language in pdf_i18n.REGIONAL:
            rows = [[pdf_i18n.label(language, "no_yogas"), "\u2014", "\u2014",
                     pdf_i18n.label(language, "no_yogas_note")]]
        elif language == "hi":
            rows = [["कोई मुख्य योग नहीं", "\u2014", "\u2014", "ग्रहों की शांति हेतु नित्य प्रार्थना एवं मंत्र जाप करें।"]]
        else:
            rows = [["No major yogas formed", "\u2014", "\u2014", "Continue daily prayers for planetary strength"]]
            
    headers = ["योग का नाम", "श्रेणी", "संबद्ध ग्रह", "प्रभाव / शास्त्रीय फल"] if language == "hi" else ["Yoga Name", "Category", "Planets", "Effect / Description"]
    if language in pdf_i18n.REGIONAL:
        headers = list(pdf_i18n.label(language, "yogas_headers"))
    return {
        "headers": headers,
        "cols": [1, 1, 1, 2],
        "rows": rows
    }


# The chart bundle names the lunar nodes after the Western convention. This is
# a Vedic kundali, the Hindi edition already prints राहु and केतु through
# _PLANETS_HI, and the varga grid uses the Vedic names too — English was the
# only place still saying "True Node", and it made the nodes hard to match
# across two tables of the same report.
_VEDIC_NAMES = {"True Node": "Rahu", "Mean Node": "Rahu",
                "North Node": "Rahu", "South Node": "Ketu"}


def _body_name(name: str) -> str:
    return _VEDIC_NAMES.get(name, name)


def _positions_table(bundle: dict) -> dict:
    order = {"planet": 0, "node": 1, "angle": 2, "point": 3, "part": 4}
    objects = sorted(
        bundle["objects"].values(),
        key=lambda o: (order.get(o["kind"], 9), o["longitude"]),
    )
    rows = []
    for obj in objects:
        if obj["kind"] not in ("planet", "node", "angle"):
            continue
        rows.append([
            _body_name(obj["name"]) + (" R" if obj.get("retrograde") else ""),
            obj["sign"],
            obj["dms"],
            str(obj["house"]),
            (obj.get("placement") or "").title(),
            ", ".join(obj.get("dignities") or []) or "\u2014",
        ])
    return {"headers": ["Body", "Sign", "Degree", "House", "Placement", "Dignity"],
            "cols": [0, 0, 0, 0, 0, 1], "rows": rows}


def _houses_table(bundle: dict) -> dict:
    houses = bundle["houses"]
    rows = []
    for number in range(1, 13):
        # Nodes as well as planets. Filtering on kind == "planet" excluded Rahu
        # and Ketu, so a house holding a node read as empty — the positions
        # table on the facing page put Rahu in the 6th while this one showed
        # the 6th with no occupants. Nodal occupancy is among the first things
        # a Vedic reader looks for, and it was missing from every report.
        occupants = [
            _body_name(o["name"]) for o in sorted(
                bundle["objects"].values(), key=lambda o: o["longitude"])
            if o["kind"] in ("planet", "node") and o["house"] == number
        ]
        rows.append([
            str(number),
            houses["signs"][number - 1],
            dms(houses["degrees"][number - 1]),
            houses["rulers"][number - 1],
            ", ".join(occupants) or "\u2014",
        ])
    return {"headers": ["House", "Sign on cusp", "Cusp", "Ruler", "Occupants"],
            "cols": [0, 0, 0, 0, 1], "rows": rows}


# Everything the chart carries is in the bundle, but a printed aspect table is
# a reading aid, not a dump: Ptolemaic aspects between bodies a reader has heard
# of. Vertex-to-Mean-Apogee belongs in the JSON, not on paper.
_ASPECT_BODIES = {
    "Sun", "Moon", "Mercury", "Venus", "Mars", "Jupiter", "Saturn",
    "Uranus", "Neptune", "Pluto", "Chiron", "ASC", "MC",
    "North Node", "South Node", "True Node", "Mean Node",
}
_ASPECT_TYPES = {"conjunction", "opposition", "square", "trine", "sextile"}


def _aspects_table(bundle: dict, limit: int = 26) -> dict:
    rows = []
    for aspect in bundle["aspects"]:
        if aspect["a"] not in _ASPECT_BODIES or aspect["b"] not in _ASPECT_BODIES:
            continue
        if aspect["type"].lower() not in _ASPECT_TYPES:
            continue
        rows.append([aspect["a"], aspect["type"], aspect["b"], dms(aspect["orb"]),
                     "applying" if aspect["applying"] else "separating"])
        if len(rows) >= limit:
            break
    return {"headers": ["Body", "Aspect", "Body", "Orb", "Motion"],
            "cols": [0, 0, 0, 0, 1], "rows": rows}


_PLANETS_HI = {
    "Sun": "सूर्य", "Moon": "चंद्रमा", "Mars": "मंगल", "Mercury": "बुध", "Jupiter": "बृहस्पति", 
    "Venus": "शुक्र", "Saturn": "शनि", "Rahu": "राहु", "Ketu": "केतु", "Lagna": "लग्न", 
    "ASC": "लग्न", "MC": "दशम भाव", "DSC": "सप्तम भाव", "IC": "चतुर्थ भाव", 
    "True Node": "राहु", "South Node": "केतु", "Mean Node": "राहु",
    "Uranus": "अरुण", "Neptune": "वरुण", "Pluto": "यम", "Chiron": "चिरोन"
}

_YOGINI_HI = {
    "Mangala": "मंगला", "Pingala": "पिंगला", "Dhanya": "धान्या",
    "Bhramari": "भ्रामरी", "Bhadrika": "भद्रिका", "Ulka": "उल्का",
    "Siddha": "सिद्धा", "Sankata": "संकटा",
}

_SIGNS_HI = {
    "Aries": "मेष", "Taurus": "वृषभ", "Gemini": "मिथुन", "Cancer": "कर्क", "Leo": "सिंह", 
    "Virgo": "कन्या", "Libra": "तुला", "Scorpio": "वृश्चिक", "Sagittarius": "धनु", 
    "Capricorn": "मकर", "Aquarius": "कुंभ", "Pisces": "मीन"
}

_ZODIAC_HI = {
    "sidereal": "निरयण (Sidereal)", "sidereal".title(): "निरयण (Sidereal)",
    "tropical": "सायन (Tropical)", "tropical".title(): "सायन (Tropical)"
}

_HOUSE_SYSTEM_HI = {
    "Whole Sign": "भाव चलित (Whole Sign)", "Equal House": "सम भाव (Equal House)"
}

# The dignity column carries stellium's essential-dignity vocabulary, which is
# Western — the engine reports `ruler`/`detriment`/`fall`/`term`, not the Vedic
# `swarashi`/`neecha`. Translating those Vedic words instead left the whole
# column in English, because the keys never matched anything the engine emits.
# `dignities()` in stellium can return any of these fourteen strings; the Vedic
# words are kept below them so a chart that does report them still resolves.
_DIGNITIES_HI = {
    "ruler": "स्वराशि (स्वामी)", "domicile": "स्वराशि",
    "exalted": "उच्च", "exaltation": "उच्च",
    "exaltation_degree": "उच्चांश", "exaltation_exact": "परमोच्च",
    "detriment": "शत्रुक्षेत्र (नीच सम)", "fall": "नीच",
    "triplicity": "त्रिकोण बल", "triplicity_ruler": "त्रिकोण बल", "term": "सीमा बल", "face": "द्रेष्काण बल",
    "decan": "द्रेष्काण", "peregrine": "बलहीन (अनाश्रित)",
    "participating_ruler": "सहभागी स्वामी",
    "debilitated": "नीच", "own": "स्वराशि", "friendly": "मित्र",
    "neutral": "सम", "inimical": "शत्रु", "moolatrikona": "मूलत्रिकोण",
}

_MOTION_HI = {
    "retrograde": "वक्री", "direct": "मार्गी", "combust": "अस्त",
    "yes": "हाँ", "no": "नहीं",
}

_POSITION_HI = {
    "angular": "केंद्र", "succedent": "पणफर", "cadent": "आपोक्लिम",
}

# The degree is carried in the Hindi label because the plain words collide:
# `kendra` is both the 90° aspect and the angular houses, and `shadashtak`
# names the 6/8 axis rather than the 60° sextile it had been used for here.
_ASPECTS_HI = {
    "conjunction": "युति", "opposition": "प्रतियुति (180°)",
    "square": "केंद्र दृष्टि (90°)", "trine": "त्रिकोण दृष्टि (120°)",
    "sextile": "षष्ठक दृष्टि (60°)",
}

# Row-state words that appear in the dasha ladders and the aspect table. These
# had no map at all, so `current`/`past`/`ahead` and `applying`/`separating`
# printed in English on the Hindi pages. The three dasha words match what the
# mahadasha table was already using inline, so the mahadasha and antardasha
# tables on the same page do not use two different words for one state.
_STATUS_HI = {
    "past": "गत काल", "current": "सक्रिय", "ahead": "आगामी",
    "applying": "प्रवेशी (बनती हुई)", "separating": "निर्गामी (टूटती हुई)",
}

_NAKSHATRAS_HI = {
    "Ashwini": "अश्विनी", "Bharani": "भरणी", "Krittika": "कृत्तिका",
    "Rohini": "रोहिणी", "Mrigashira": "मृगशिरा", "Ardra": "आर्द्रा",
    "Punarvasu": "पुनर्वसु", "Pushya": "पुष्य", "Ashlesha": "आश्लेषा",
    "Magha": "मघा", "Purva Phalguni": "पूर्वा फाल्गुनी",
    "Uttara Phalguni": "उत्तरा फाल्गुनी", "Hasta": "हस्त", "Chitra": "चित्रा",
    "Swati": "स्वाति", "Vishakha": "विशाखा", "Anuradha": "अनुराधा",
    "Jyeshtha": "ज्येष्ठा", "Mula": "मूल", "Purva Ashadha": "पूर्वाषाढ़ा",
    "Uttara Ashadha": "उत्तराषाढ़ा", "Shravana": "श्रवण",
    "Dhanishta": "धनिष्ठा", "Shatabhisha": "शतभिषा",
    "Purva Bhadrapada": "पूर्व भाद्रपद", "Uttara Bhadrapada": "उत्तर भाद्रपद",
    "Revati": "रेवती",
}

_MONTHS_ABBR_HI = {
    "jan": "जनवरी", "feb": "फरवरी", "mar": "मार्च", "apr": "अप्रैल",
    "may": "मई", "jun": "जून", "jul": "जुलाई", "aug": "अगस्त",
    "sep": "सितंबर", "oct": "अक्टूबर", "nov": "नवंबर", "dec": "दिसंबर",
}

_AYANAMSA_HI = {
    "lahiri": "लाहिरी (चित्रपक्ष)", "raman": "रमन", "krishnamurti": "कृष्णमूर्ति",
    "yukteshwar": "युक्तेश्वर", "fagan_bradley": "फेगन-ब्रैडली",
}


def _format_date_hi(date_str: str) -> str:
    import re
    months_map = {
        "jan": "01", "feb": "02", "mar": "03", "apr": "04", "may": "05", "jun": "06",
        "jul": "07", "aug": "08", "sep": "09", "oct": "10", "nov": "11", "dec": "12",
        "january": "01", "february": "02", "march": "03", "april": "04", "may": "05", "june": "06",
        "july": "07", "august": "08", "september": "09", "october": "10", "november": "11", "december": "12"
    }
    
    # Try parsing format DD Month YYYY
    m = re.match(r"(\d+)\s+([A-Za-z]+)\s+(\d+)(?:,\s+(\d+:\d+))?", date_str)
    if m:
        day = m.group(1).zfill(2)
        mon_name = m.group(2).lower()
        year = m.group(3)
        time = m.group(4)
        # An unrecognised month used to default to "01", which silently printed
        # a wrong date rather than leaving the string alone.
        if mon_name not in months_map:
            return date_str
        mon = months_map[mon_name]
        if time:
            return f"{day}-{mon}-{year}, {time}"
        return f"{day}-{mon}-{year}"

    # Check if Month DD, YYYY
    m2 = re.match(r"([A-Za-z]+)\s+(\d+),\s+(\d+)(?:\s+(\d+:\d+\s*[A-Za-z]+))?", date_str)
    if m2:
        mon_name = m2.group(1).lower()
        day = m2.group(2).zfill(2)
        year = m2.group(3)
        time = m2.group(4)
        if mon_name not in months_map:
            return date_str
        mon = months_map[mon_name]
        if time:
            return f"{day}-{mon}-{year}, {time}"
        return f"{day}-{mon}-{year}"

    return date_str


def _month_year_hi(text: str) -> str:
    """"Jul 2019" -> "जुलाई 2019". Dasha summaries are month precision."""
    import re
    m = re.fullmatch(r"([A-Za-z]{3,9})\.?\s+(\d{4})", text.strip())
    if not m:
        return text
    month = _MONTHS_ABBR_HI.get(m.group(1)[:3].lower())
    return f"{month} {m.group(2)}" if month else text


def _translate_val(val: str, language: str) -> str:
    if language in pdf_i18n.REGIONAL:
        return pdf_i18n.translate(val, language)
    if language != "hi":
        return val
    if not isinstance(val, str):
        return str(val)
    val_stripped = val.strip()
    if not val_stripped:
        return val
        
    # Proper nouns (planets, signs) are matched case-sensitively; the vocabulary
    # maps are matched case-insensitively, because the engine is not consistent
    # about it — `dignities()` yields lowercase `term`, the aspect table yields
    # Title-case `Conjunction`, and `placement` is `.title()`-cased on the way
    # into the row. Keying only on one casing silently left columns in English.
    for m in (_PLANETS_HI, _SIGNS_HI):
        if val_stripped in m:
            return m[val_stripped]

    lowered = val_stripped.lower()
    for m in (_ZODIAC_HI, _HOUSE_SYSTEM_HI, _AYANAMSA_HI, _DIGNITIES_HI,
              _MOTION_HI, _POSITION_HI, _ASPECTS_HI, _STATUS_HI):
        if val_stripped in m:
            return m[val_stripped]
        if lowered in m:
            return m[lowered]


    # Check suffix " R" for retrograde
    if val_stripped.endswith(" R") and val_stripped[:-2] in _PLANETS_HI:
        return _PLANETS_HI[val_stripped[:-2]] + " (वक्री)"
        
    # Check comma separated list
    if "," in val_stripped:
        parts = [p.strip() for p in val_stripped.split(",")]
        mapped = [_translate_val(p, language) for p in parts]
        return ", ".join(mapped)
        
    # Handle numbers or degrees: e.g. "23°07'" or "10°57'"
    if "°" in val_stripped:
        # Check if it has a trailing sign name like "23°07' Aries"
        # E.g. split and translate the sign name part
        for sign_eng, sign_hi in _SIGNS_HI.items():
            if sign_eng in val_stripped:
                return val_stripped.replace(sign_eng, sign_hi)
        return val_stripped
        
    # Try translating date
    return _format_date_hi(val_stripped)


_LOCALIZED_TEXTS = {
    "en": {
        "title": "Birth Chart & Kundali Report",
        "born": "Born",
        "at": "At",
        "system": "System",
        "generated": "Generated",
        "birth_details": "Birth Details",
        "d1_title": "Rashi Chart (D1)",
        "d9_title": "Navamsa Chart (D9)",
        "north_indian": "North Indian Style",
        "south_indian": "South Indian Style",
        "planetary_positions": "Planetary Positions",
        "houses": "House Placements",
        "aspects": "Major Aspects",
        "dasha": "Vimshottari Dasha",
        "varshphal_title": "Yearly Varshphal Forecast",
        "upcoming_title": "Upcoming Key Periods",
        "house_summary_title": "House-wise Summary",
        "vargas_title": "Divisional Placements Table",
        "ashtakavarga_title": "Sarvashtakavarga Matrix (337 Bindus)",
        "yogas_title": "Formed Yogas Analysis",
        "antardasha_title": "Antardashas of Active Mahadasha",
        "houses_detailed_title": "Detailed House Analysis",
        "planets_detailed_title": "Planetary Placement Interpretations",
        "remedies_detailed_title": "Spiritual Guidelines & Remedies",
        "outlook_title": "The Next Twelve Months: Dasha Sub-periods",
        "outlook_note": "These are the Vimshottari sub-periods (antardashas) running over the next twelve months, computed from your birth data, with the classical result for each. They are not a month-by-month prediction.",
        "omitted_title": "About This Edition",
        "omit_chart": "A chart drawing could not be generated for this copy",
        "omit_dasha": "The Vimshottari dasha tables could not be generated for this copy.",
        "omit_dasha_tropical": "Dasha tables are computed for sidereal charts only; this chart is tropical, so they are left out.",
        "omit_ashtakavarga": "The Ashtakavarga table could not be generated for this copy.",
        "omit_delineation": "The classical placement texts are not available for this chart, so the planet readings list placements only.",
        "omit_outlook": "The twelve-month section could not be generated for this copy.",
    },
    "hi": {
        "title": "जन्म कुंडली विवरण",
        "born": "जन्म समय",
        "at": "जन्म स्थान",
        "system": "पद्धति",
        "generated": "दिनांक",
        "birth_details": "जन्म विवरण",
        "d1_title": "लग्न कुंडली (D1)",
        "d9_title": "नवमांश कुंडली (D9)",
        "north_indian": "उत्तर भारतीय शैली",
        "south_indian": "दक्षिण भारतीय शैली",
        "planetary_positions": "ग्रह स्थिति विवरण",
        "houses": "भाव स्थिति विवरण",
        "aspects": "प्रमुख दृष्टि योग",
        "dasha": "विम्शोत्तरी महादशा",
        "varshphal_title": "मासिक वर्षफल",
        "upcoming_title": "आगामी महत्वपूर्ण समय",
        "house_summary_title": "भाव फल सारांश",
        "vargas_title": "वर्ग कुंडली स्थिति चक्र",
        "ashtakavarga_title": "सर्वाष्टकवर्ग एवं भिन्नाष्टकवर्ग चक्र (337 बिंदु)",
        "yogas_title": "कुंडली में स्थित महत्वपूर्ण योग",
        "antardasha_title": "सक्रिय महादशा की अंतर्दशाएं",
        "houses_detailed_title": "द्वादश भाव फल विवेचन",
        "planets_detailed_title": "ग्रह फल विवेचन",
        "remedies_detailed_title": "ज्योतिषीय उपाय एवं वैदिक मंत्र",
        "outlook_title": "आगामी बारह महीने: दशा-अंतर्दशा",
        "outlook_note": "आपके जन्म-विवरण से गणना की गई, आगामी बारह महीनों में चलने वाली विंशोत्तरी अंतर्दशाएँ। यह मास-दर-मास भविष्यवाणी नहीं है। शास्त्रीय फल का पाठ केवल अंग्रेज़ी रिपोर्ट में है।",
        "omitted_title": "इस प्रति के बारे में",
        "omit_chart": "इस प्रति में एक कुंडली-चित्र नहीं बन सका",
        "omit_dasha": "विंशोत्तरी दशा सारणियाँ इस प्रति में नहीं बन सकीं।",
        "omit_dasha_tropical": "दशा सारणियाँ केवल निरयन कुंडली के लिए बनती हैं; यह कुंडली सायन है, इसलिए वे इस प्रति में नहीं हैं।",
        "omit_ashtakavarga": "अष्टकवर्ग सारणी इस प्रति में नहीं बन सकी।",
        "omit_delineation": "इस कुंडली के लिए ग्रहों का शास्त्रीय फल-पाठ उपलब्ध नहीं है, इसलिए ग्रह फल में केवल स्थितियाँ दी गई हैं।",
        "omit_outlook": "आगामी बारह महीनों का खंड इस प्रति में नहीं बन सका।",
    }
}


def chart_pdf(session, *, brand: str, site: str, when: dt.datetime | None = None, language: str = "en") -> bytes:
    """A full chart report for an active chart session supporting English and Hindi."""
    from .llm import generate_kundali_narratives
    
    when = when or dt.datetime.now()
    bundle = session.bundle
    birth = session.birth
    meta = bundle["meta"]
    
    regional = language in pdf_i18n.REGIONAL
    texts = (pdf_i18n.texts(language) if regional
             else _LOCALIZED_TEXTS.get(language, _LOCALIZED_TEXTS["en"]))

    def L(key: str, hindi):
        """A label: the regional table's, else the Hindi literal used before."""
        return pdf_i18n.label(language, key) if regional else hindi

    files: dict[str, str] = {}
    try:
        files["wheel.svg"] = wheel_svg(session, theme="classic")
    except Exception:                   # a wheel that will not draw is not fatal
        pass
    for name, svg in _vedic_svgs(session).items():
        files[f"{name}.svg"] = svg

    # DIVASTRO-168: no name row at all for a chart cast without a name.
    name = display_name(meta)
    birth_rows = []
    if language == "hi" or regional:
        birth_rows = [
            [L("name", "नाम"), name],
            [L("date_time", "जन्म तिथि व समय"), meta["local_time"] if birth.time_known
             else f"{meta['local_time']} ({L('time_unknown', 'समय अज्ञात')})"],
            [L("place", "जन्म स्थान"), f"{meta['place']}  ({meta['latitude']:.4f}, {meta['longitude']:.4f})"],
            [L("time_zone", "समय क्षेत्र"), f"{meta['timezone']} (UTC{meta['utc_offset'][:3]}:{meta['utc_offset'][3:]})"],
            [L("universal_time", "यूनीवर्सल समय (UT)"), str(meta["utc_time"])],
            # Was hardcoded to sidereal regardless of the chart, and left the
            # ayanamsa's own name in English inside the composite string.
            [L("zodiac", "अयन चक्र / अयन"), _translate_val(meta["zodiac"], language) + (
                f" · {_translate_val(str(meta['ayanamsa']), language)} {L('ayanamsa', 'अयनांश')} "
                f"{meta['ayanamsa_value']}°" if meta.get("ayanamsa_value") else "")],
            [L("house_system", "भाव पद्धति"), meta["house_system"]],
            [L("sect", "वर्ग"), L("day_chart", "दिन की कुंडली") if meta["sect"] == "diurnal"
             else L("night_chart", "रात्रि की कुंडली")],
        ]
    else:
        birth_rows = [
            ["Name", name],
            ["Date & time", meta["local_time"] if birth.time_known else f"{meta['local_time']} (birth time unknown)"],
            ["Place", f"{meta['place']}  ({meta['latitude']:.4f}, {meta['longitude']:.4f})"],
            ["Time zone", f"{meta['timezone']} (UTC{meta['utc_offset'][:3]}:{meta['utc_offset'][3:]})"],
            ["Universal time", str(meta["utc_time"])],
            ["Zodiac", meta["zodiac"].title() + (f" \u00b7 {str(meta['ayanamsa']).title()} ayanamsa " f"{meta['ayanamsa_value']}\u00b0" if meta.get("ayanamsa_value") else "")],
            ["House system", meta["house_system"]],
            ["Sect", f"{meta['sect']} chart"],
        ]
    birth_rows = [r for r in birth_rows if r[1] is not None]

    dasha = None
    antardasha_lord = None
    if birth.zodiac == "sidereal":
        try:
            summary = vimshottari(session, when)
            maha, antar = summary.get("mahadasha"), summary.get("antardasha")
            antardasha_lord = antar["lord"] if antar else None

            # These three values are composite strings \u2014 "Rahu  Jul 2019 \u2013 Jul
            # 2037", "Uttara Phalguni (pada 3)". _translate_val matches whole
            # cells, so it never touched them and they stayed English on the
            # Hindi page. Build them from translated parts instead.
            hi = language == "hi"

            def _period(p: dict) -> str:
                if not p:
                    return "\u2014"
                lord = _PLANETS_HI.get(p["lord"], p["lord"]) if hi else p["lord"]
                start, end = p["start"], p["end"]
                if hi:
                    start, end = _month_year_hi(start), _month_year_hi(end)
                elif regional:
                    lord = pdf_i18n.translate(lord, language)
                    start = pdf_i18n.month_year(start, language)
                    end = pdf_i18n.month_year(end, language)
                return f"{lord}  {start} \u2013 {end}"

            nak = summary["nakshatra"]
            nak_label = (
                f"{_NAKSHATRAS_HI.get(nak, nak)} (\u092a\u093e\u0926 {summary['pada']})" if hi
                else f"{pdf_i18n.translate(nak, language)} ({L('pada', '')} {summary['pada']})"
                if regional else f"{nak} (pada {summary['pada']})")

            # Yogini Dasha \u2014 a second, distinct dasha system (see
            # docs/sources/ravana_samhita_notes.md), shown alongside
            # Vimshottari rather than in place of it.
            yogini_summary_rows: list[list[str]] = []
            try:
                from .chart_service import yogini_dasha as _yogini_dasha

                yd = _yogini_dasha(session, when)

                def _yperiod(p: dict | None) -> str:
                    if not p:
                        return "\u2014"
                    name = _YOGINI_HI.get(p["name"], p["name"]) if hi else p["name"]
                    graha = _PLANETS_HI.get(p["graha"], p["graha"]) if hi else p["graha"]
                    start, end = p["start"], p["end"]
                    if hi:
                        start, end = _month_year_hi(start), _month_year_hi(end)
                    elif regional:
                        name = pdf_i18n.translate(name, language)
                        graha = pdf_i18n.translate(graha, language)
                        start = pdf_i18n.month_year(start, language)
                        end = pdf_i18n.month_year(end, language)
                    return f"{name} \u2014 {graha}  {start} \u2013 {end}"

                yogini_summary_rows = [
                    ["Yogini Dasha", _yperiod(yd.get("mahadasha"))],
                    ["Yogini Antardasha", _yperiod(yd.get("antardasha"))],
                ]
            except Exception:               # pragma: no cover - defensive
                pass

            dasha = {
                "summary": [
                    ["Moon", summary["moon_position"]],
                    ["Nakshatra", nak_label],
                    ["Mahadasha", _period(maha)],
                    ["Antardasha", _period(antar)],
                    *yogini_summary_rows,
                    ["As of", when.strftime("%d %B %Y")],
                ],
                "table": {
                    "headers": ["Mahadasha", "Years", "From", "To", "Status"],
                    "cols": [0, 0, 0, 0, 1],
                    "rows": _dasha_ladder(session, when),
                },
            }
            if regional:
                sum_map = {
                    "Moon": L("moon", ""), "Nakshatra": L("nakshatra", ""),
                    "Mahadasha": L("mahadasha_now", ""), "Antardasha": L("antardasha_now", ""),
                    "Yogini Dasha": L("yogini_dasha", ""),
                    "Yogini Antardasha": L("yogini_antardasha", ""), "As of": L("as_of", ""),
                }
                for row in dasha["summary"]:
                    row[0] = sum_map.get(row[0], row[0])
            if language == "hi":
                dasha["table"]["headers"] = ["महादशा", "वर्ष", "आरंभ तिथि", "समाप्ति तिथि", "स्थिति"]
                sum_map = {
                    "Moon": "चंद्रमा",
                    "Nakshatra": "नक्षत्र",
                    "Mahadasha": "वर्तमान महादशा",
                    "Antardasha": "वर्तमान अंतर्दशा",
                    "Yogini Dasha": "योगिनी दशा",
                    "Yogini Antardasha": "योगिनी अंतर्दशा",
                    "As of": "तिथि के अनुसार"
                }
                for row in dasha["summary"]:
                    if row[0] in sum_map:
                        row[0] = sum_map[row[0]]
        except Exception:               # pragma: no cover - defensive
            dasha = None

    vargas_table = _varga_grid(session)
    yogas_table = _yogas_pdf_table(session, language=language)
    
    antardasha_table = None
    if dasha:
        antardasha_table = {
            "headers": ["Antardasha", "From", "To", "Status"],
            "cols": [0, 0, 0, 1],
            "rows": _antardasha_ladder(session, when)
        }
        dasha["antardasha"] = antardasha_table

    # Built here, before any Hindi translation, because the narrative prompts
    # below are fed from these same tables and the model must see the English
    # engine vocabulary it was trained on.
    pos_table = _positions_table(bundle)
    houses_table = _houses_table(bundle)
    aspects_table = _aspects_table(bundle)

    # Call LLM to generate narrative sections. The chart itself goes with the
    # request: asking for a house-by-house reading while sending only the Lagna
    # and Moon sign leaves the model nothing to reason from, and what comes back
    # then contradicts the computed tables printed on the facing pages.
    analysis_input = {
        "meta": meta,
        "lagna": bundle["objects"]["ASC"]["sign"],
        # Read off the ladder, not off the summary line. The summary is built in
        # the report's own language, so splitting its first word yielded "राहु"
        # for a Hindi report; and the mahadasha's own start and end were never
        # passed at all, which left the model to work out when the period ends —
        # it answered 2039 for a period the engine ends in 2037.
        "dasha": {"mahadasha": _current_mahadasha(dasha), "antardasha": {"lord": antardasha_lord}},
        "placements": pos_table["rows"],
        "houses": houses_table["rows"],
        "vargas": vargas_table,
        # Straight from the engine, not from the printed table. The table row
        # drops `condition`, which is the field carrying why the yoga forms —
        # "a lord of the 10th (kendra) with a lord of the 9th (trikona)".
        # Without it the model explained Raja Yoga by where the planets sit
        # rather than what they rule, which is a different claim.
        "yogas": _yogas_for_prompt(session),
    }
    if antardasha_table:
        analysis_input["antardasha"] = antardasha_table["rows"]

    # The remedies section used to be written from the model's own knowledge,
    # so this PDF and /api/pdf/remedies could hand the same customer different
    # mantras for the same dasha lord, and the three computed gemstones never
    # appeared at all. recommend_remedies() is deterministic; send it.
    try:
        from .astro.remedies import recommend_remedies
        analysis_input["remedies"] = recommend_remedies(session)
    except Exception as exc:                # pragma: no cover - defensive
        logging.getLogger(__name__).warning("remedies unavailable: %s", exc)
    if "Moon" in bundle["objects"]:
        analysis_input["moon_sign"] = bundle["objects"]["Moon"]["sign"]

    # Classical delineation text (dignity, house placement, career and
    # conjunction meanings from Brihat Jataka / the Bhrigu-school tradition —
    # see app/astro/delineation.py). Same best-effort discipline as the rest
    # of this function: a paid report must never fail to generate because one
    # extra layer of colour could not be computed.
    try:
        from .astro import delineation

        classical = delineation.delineate(session)
        analysis_input["dignities"] = [
            [name, p["dignity"]["state"].replace("_", " "), p["dignity"]["note"]]
            for name, p in classical["planets"].items()
        ]
        analysis_input["house_placements"] = [
            [name, str(p["house"]), p["house_text"]]
            for name, p in classical["planets"].items()
        ]
        analysis_input["avastha"] = [
            [name, p["avastha"]["state"], p["avastha"]["note"]]
            for name, p in classical["planets"].items()
        ]
        if classical["career"]:
            analysis_input["career_significators"] = [
                [c["planet"], c["from"], c["role"], c["theme"]]
                for c in classical["career"]
            ]
        if classical["conjunctions"]:
            analysis_input["conjunctions"] = [
                [" + ".join(c["planets"]), c["sign"], c["note"]]
                for c in classical["conjunctions"]
            ]
        maha_lord = (analysis_input.get("dasha") or {}).get("mahadasha", {}).get("lord")
        if maha_lord:
            planets = classical["planets"].get(maha_lord)
            favourable = planets["dignity"]["state"] in (
                "exaltation", "moolatrikona", "own_sign", "friendly_sign"
            ) if planets else True
            reading = delineation.mahadasha_reading(maha_lord, favourable)
            if reading:
                analysis_input["dasha"]["mahadasha"]["classical_reading"] = reading
        if antardasha_lord:
            antar_reading = delineation.antardasha_reading(antardasha_lord)
            if antar_reading:
                analysis_input["dasha"]["antardasha"]["classical_reading"] = antar_reading

        from .chart_service import yogini_dasha
        yd_facts = yogini_dasha(session, when)
        ym_facts = yd_facts.get("mahadasha")
        if ym_facts:
            analysis_input["yogini_dasha"] = {
                "mahadasha": {**ym_facts, "reading": delineation.yogini_dasha_reading(ym_facts["name"])},
                "antardasha": (
                    {**yd_facts["antardasha"],
                     "reading": delineation.yogini_dasha_reading(yd_facts["antardasha"]["name"])}
                    if yd_facts.get("antardasha") else None
                ),
            }
    except Exception:
        pass

    narratives = generate_kundali_narratives(analysis_input, language=language)
    from .llm import generate_kundali_interpretations
    interpretations = generate_kundali_interpretations(analysis_input, language=language)

    if language == "hi" or regional:
        for row in birth_rows:
            row[1] = _translate_val(row[1], language)

        # Must stay column-for-column with _positions_table's English headers
        # (Body, Sign, Degree, House, Placement, Dignity). The previous labels
        # were Motion and Retrograde over the Placement and Dignity columns.
        pos_table["headers"] = list(L("positions_headers", ["ग्रह", "राशि", "अंश", "भाव", "भाव-स्थिति", "बल / गरिमा"]))
        for row in pos_table["rows"]:
            for i in range(len(row)):
                row[i] = _translate_val(row[i], language)

        # Five columns (House, Sign on cusp, Cusp, Ruler, Occupants), so five
        # headers — the sixth used to wrap onto a second header row and pushed
        # every label one column to the left of what it described.
        houses_table["headers"] = list(L("houses_headers", ["भाव", "राशि", "आरंभ अंश", "भावेश", "स्थित ग्रह"]))
        for row in houses_table["rows"]:
            row[1] = _translate_val(row[1], language)
            row[3] = _translate_val(row[3], language)
            row[4] = _translate_val(row[4], language)

        # Last column is applying/separating, not an exactness flag.
        aspects_table["headers"] = list(L("aspects_headers", ["कारक ग्रह", "दृष्टि", "लक्ष्य ग्रह", "अंतर (orb)", "गति"]))
        for row in aspects_table["rows"]:
            row[0] = _translate_val(row[0], language)
            row[1] = _translate_val(row[1], language)
            row[2] = _translate_val(row[2], language)
            row[4] = _translate_val(row[4], language)

        vargas_table["headers"] = list(L("vargas_headers", ["ग्रह/लग्न", "D1 (लग्न)", "D3 (द्रेष्काण)", "D7 (सप्तांश)", "D9 (नवमांश)", "D10 (दशांश)", "D12 (द्वादशांश)"]))
        for row in vargas_table["rows"]:
            for i in range(len(row)):
                row[i] = _translate_val(row[i], language)
                
        # _yogas_pdf_table already returns Hindi headers and fully translated
        # rows when language == "hi"; running _translate_val over Devanagari
        # again only risks the comma-splitting branch mangling a planet list.

        if dasha:
            dasha["table"]["headers"] = list(L("dasha_headers", ["महादशा", "वर्ष", "आरंभ तिथि", "समाप्ति तिथि", "स्थिति"]))
            for row in dasha["table"]["rows"]:
                row[0] = _translate_val(row[0], language)
                row[2] = _translate_val(row[2], language)
                row[3] = _translate_val(row[3], language)
                row[4] = _translate_val(row[4], language)
                
            for row in dasha["summary"]:
                row[1] = _translate_val(row[1], language)

            if antardasha_table:
                antardasha_table["headers"] = list(L("antardasha_headers", ["अंतर्दशा स्वामी", "आरंभ तिथि", "समाप्ति तिथि", "स्थिति"]))
                for row in antardasha_table["rows"]:
                    row[0] = _translate_val(row[0], language)
                    row[1] = _translate_val(row[1], language)
                    row[2] = _translate_val(row[2], language)
                    row[3] = _translate_val(row[3], language)

    def _prose(text: str, written_in: str | None) -> list[dict]:
        """A narrative section; a regional report whose model call fell back to
        the English text says so above it, in the report's language."""
        if regional and written_in != language and text:
            text = f"> {pdf_i18n.label(language, 'english_sections')}\n\n{text}"
        return markdown_blocks(text)

    n_lang, i_lang = narratives.get("written_in"), interpretations.get("written_in")
    varshphal = [[m, markdown_blocks(p)] for m, p in narratives["varshphal"]]
    if regional and n_lang != language and varshphal:
        varshphal[0][1] = _prose(narratives["varshphal"][0][1], n_lang)

    data = {
        "brand": brand,
        "title": texts["title"],
        "subject": cover_subject(meta, language),
        "lang": language,
        "texts": texts,
        "cover": [
            [texts["born"], _translate_val(meta["local_time"], language)],
            [texts["at"], _translate_val(meta["place"], language)],
            [texts["system"], f"{_translate_val(meta['zodiac'], language)} \u00b7 {_translate_val(meta['house_system'], language)}"],
            [texts["generated"], _translate_val(when.strftime("%d %B %Y"), language)],
        ],
        "footer": f"{brand} \u00b7 {site}",
        "birth": birth_rows,
        "note": bundle.get("house_note") or "",
        "d1_north": "d1_north.svg" if "d1_north.svg" in files else "",
        "d1_south": "d1_south.svg" if "d1_south.svg" in files else "",
        "d9_north": "d9_north.svg" if "d9_north.svg" in files else "",
        "d9_south": "d9_south.svg" if "d9_south.svg" in files else "",
        "vargas": vargas_table,
        "yogas": yogas_table,
        "positions": pos_table,
        "houses": houses_table,
        "aspects": aspects_table,
        "dasha": dasha,
        "varshphal": varshphal,
        "upcoming": _prose(narratives["key_periods"], n_lang),
        "house_summary": _prose(narratives["house_summary"], n_lang),
        "houses_detailed": _prose(interpretations["houses_detailed"], i_lang),
        "planets_detailed": _prose(interpretations["planets_detailed"], i_lang),
        "remedies_detailed": _prose(interpretations["yogas_remedies_detailed"], i_lang),
    }
    return _compile(_CHART_BODY, data, files)


def remedies_pdf(session, *, brand: str, site: str, language: str = "en") -> bytes:
    """A full remedies and gemstones PDF report for an active chart session."""
    from .astro.remedies import recommend_remedies
    from .llm import generate_spiritual_guidance

    bundle = session.bundle
    meta = bundle["meta"]
    
    # Calculate remedies and gemstones
    rem = recommend_remedies(session)
    
    # Generate guidance. `remedies` carries the actual gemstones/mantra/charity
    # recommend_remedies() computed, so the guidance prompt is grounded in
    # what this chart was actually given, not just three bare scalars.
    analysis = {
        "meta": meta,
        "lagna": bundle["objects"]["ASC"]["sign"],
        "moon_sign": rem["gemstones"]["life_stone"]["planet"],
        "dasha": {
            "mahadasha": {
                "lord": rem["dasha_remedies"]["mahadasha_lord"]
            }
        },
        "remedies": rem,
    }
    if "Moon" in bundle["objects"]:
        analysis["moon_sign"] = bundle["objects"]["Moon"]["sign"]
        
    guidance_text = generate_spiritual_guidance(analysis, language=language)
    if display_name(meta) is None:
        guidance_text = scrub_placeholder(guidance_text, language)
    
    # Format gemstones table
    gems_rows = []
    for gkey in ["life_stone", "lucky_stone", "fortune_stone"]:
        g = rem["gemstones"][gkey]
        gems_rows.append([
            g["role"],
            g["name"],
            g["metal"],
            g["finger"],
            g.get("alt_herb", "") or "—",
        ])

    gemstones_table = {
        "headers": ["Role", "Gemstone", "Metal", "Finger", "Herb substitute"],
        "cols": [1, 1, 1, 1, 1],
        "rows": gems_rows
    }
    
    birth_rows = [
        *([["Name", display_name(meta)]] if display_name(meta) else []),
        ["Date & time", meta["local_time"]],
        ["Place", meta["place"]],
        ["Lagna (Ascendant)", bundle["objects"]["ASC"]["sign"]],
    ]
    if "Moon" in bundle["objects"]:
        birth_rows.append(["Moon Sign", bundle["objects"]["Moon"]["sign"]])
        
    data = {
        "brand": brand,
        "title": "Remedies & Gemstones Report",
        "subject": cover_subject(meta, "en"),
        "lang": language,
        "cover": [
            ["Born", meta["local_time"]],
            ["At", meta["place"]],
            ["Generated", dt.datetime.now().strftime("%d %B %Y")],
        ],
        "footer": f"{brand} \u00b7 {site}",
        "birth": birth_rows,
        "gemstones": gemstones_table,
        "mahadasha": rem["dasha_remedies"]["mahadasha_lord"],
        "mantra": rem["dasha_remedies"]["mantra"],
        "gayatri_mantra": rem["dasha_remedies"].get("gayatri_mantra", ""),
        "japa_count": (
            f"{rem['dasha_remedies']['japa_count']['base']:,} "
            f"(classically {rem['dasha_remedies']['japa_count']['kali_yuga']:,} in Kali Yuga)"
            if rem["dasha_remedies"].get("japa_count") else ""
        ),
        "charity": rem["dasha_remedies"]["charity"],
        "guidance": markdown_blocks(guidance_text),
    }
    return _compile(_REMEDIES_BODY, data)


_SQ_TEXTS = {
    "en": {
        "birth_details": "Birth details & summary",
        "charts_d1": "Rashi Chart (D1)",
        "charts_d9": "Navamsa Chart (D9)",
        "north": "North Indian Style",
        "south": "South Indian Style",
        "houses_title": "Primary Houses for this Topic",
        "houses_read": "What Your Chart Shows in These Houses",
        "planets_title": "The Planets This Topic Turns On",
        "brief_title": "In Brief",
        "actions_title": "What To Do With This",
        "score": "Score",
        "period_headers": ["Period", "From", "To", "Verdict"],
        "period_key": ("Each period is a major period (mahadasha) with one of its sub-periods (antardasha) "
                       "inside it. Verdict: supportive means the sub-period favours money; demanding means it "
                       "asks for care."),
        "cover_for": "for {name}",
        "career_title": "Career Significators in Your Chart",
        "dasha_title": "Active Dasha",
        "windows_title": "Timing: Sub-periods Over the Next Three Years",
        "windows_note": ("Each line is a real Vimshottari sub-period computed from your birth data. A period is "
                         "marked when its lord rules one of this topic's houses or is its natural significator; "
                         "those are the stretches when this area of life is classically emphasised. "
                         "This is guidance on timing, not a promise of an event."),
        "yogas_title": "Classical Yogas in Your Chart",
        "remedies_title": "Remedies & Recommended Practices",
        "about_title": "About This Report",
        "about": ("Written by our rule engine from your own chart: placements, house lords, dignities and the "
                  "classical results published for them. It is not generated by an AI model and is not a "
                  "substitute for a consultation."),
        "omit_chart": "A chart drawing could not be generated for this copy",
        "omit_delineation": "The classical placement texts are not available for this chart, so planet lines list placements only.",
        "omit_dasha": "The dasha tables could not be generated for this copy (they need a sidereal chart).",
        "marked": "activates this topic",
        "lagna": "Lagna (Ascendant)", "moon": "Moon Sign", "mahadasha": "Current Mahadasha",
        "antardasha": "Current Antardasha", "name": "Name", "when": "Date & time", "place": "Place",
        "topic": "Topic", "born": "Born", "generated": "Generated",
        "houses_headers": ["House", "Sign on cusp", "Cusp", "Ruler", "Occupants"],
        "dasha_headers": ["Mahadasha", "Years", "From", "To", "Status"],
    },
    "hi": {
        "birth_details": "जन्म विवरण एवं कुंडली सारांश",
        "charts_d1": "लग्न कुंडली (D1)",
        "charts_d9": "नवमांश कुंडली (D9)",
        "north": "उत्तर भारतीय शैली",
        "south": "दक्षिण भारतीय शैली",
        "houses_title": "इस विषय से संबंधित मुख्य भाव",
        "houses_read": "इन भावों में आपकी कुंडली क्या दर्शाती है",
        "planets_title": "इस विषय के प्रमुख ग्रह",
        "brief_title": "संक्षेप में",
        "actions_title": "इसका व्यावहारिक उपयोग",
        "score": "अंक",
        "period_headers": ["अवधि", "आरंभ", "समाप्ति", "स्थिति"],
        "period_key": ("हर अवधि एक महादशा है, जिसके भीतर उसकी एक अंतर्दशा चलती है। स्थिति: अनुकूल का अर्थ है "
                       "कि वह अवधि धन के लिए साथ देती है; कठिन का अर्थ है कि उसमें सावधानी चाहिए।"),
        "cover_for": "{name} के लिए",
        "career_title": "आपकी कुंडली में करियर कारक",
        "dasha_title": "सक्रिय दशा",
        "windows_title": "समय-चक्र: आगामी तीन वर्षों की अंतर्दशाएँ",
        "windows_note": ("प्रत्येक पंक्ति आपके जन्म-विवरण से गणना की गई वास्तविक विंशोत्तरी अंतर्दशा है। जिस अवधि का स्वामी "
                         "इस विषय के किसी भाव का स्वामी या कारक है, उसे चिह्नित किया गया है; शास्त्रानुसार इन अवधियों में "
                         "यह क्षेत्र विशेष रूप से सक्रिय रहता है। यह समय का मार्गदर्शन है, किसी घटना का वचन नहीं।"),
        "yogas_title": "आपकी कुंडली के शास्त्रीय योग",
        "remedies_title": "शास्त्रीय उपाय एवं मंत्र परामर्श",
        "about_title": "इस रिपोर्ट के बारे में",
        "about": ("यह रिपोर्ट हमारे नियम-आधारित इंजन ने आपकी कुंडली से बनाई है: ग्रह-स्थिति, भावेश, बल और उनके लिए प्रकाशित "
                  "शास्त्रीय फल। इसे किसी AI मॉडल ने नहीं लिखा, और यह परामर्श का विकल्प नहीं है।"),
        "omit_chart": "इस प्रति में एक कुंडली-चित्र नहीं बन सका",
        "omit_delineation": "इस कुंडली के लिए शास्त्रीय फल-पाठ उपलब्ध नहीं है, इसलिए ग्रह पंक्तियों में केवल स्थितियाँ हैं।",
        "omit_dasha": "इस प्रति में दशा सारणियाँ नहीं बन सकीं (उनके लिए निरयन कुंडली चाहिए)।",
        "marked": "इस विषय को सक्रिय करती है",
        "lagna": "लग्न राशि", "moon": "चंद्र राशि", "mahadasha": "वर्तमान महादशा",
        "antardasha": "वर्तमान अंतर्दशा", "name": "नाम", "when": "जन्म विवरण", "place": "जन्म स्थान",
        "topic": "परामर्श विषय", "born": "जन्म", "generated": "तिथि",
        "houses_headers": ["भाव", "राशि", "आरंभ", "भावेश", "स्थित ग्रह"],
        "dasha_headers": ["महादशा", "वर्ष", "आरंभ", "समाप्ति", "स्थिति"],
    },
}


def single_question_pdf(
    session,
    topic: str,
    *,
    brand: str = "Divine Astro",
    site: dict | None = None,
    language: str = "en",
    when: dt.datetime | None = None,
    sample: bool = False,
) -> bytes:
    """A single-topic report (career, marriage, wealth) from the customer's own chart.

    Written entirely by the rule engine (app/report_text.py): the houses that
    govern the topic, who rules and occupies them, the classical result for each
    planet that matters, and the real sub-periods of the next three years with
    the ones that switch the topic on marked. No model is involved, so it is the
    same with or without one configured.
    """
    log = logging.getLogger(__name__)
    bundle = getattr(session, "bundle", session)
    meta = bundle.get("meta", {})
    when = when or dt.datetime.now()
    omitted: list[str] = []
    language = _report_language(language, omitted)
    hi = language == "hi"
    T = _SQ_TEXTS[language]
    key = report_text.topic_for(topic)
    cfg = report_text.TOPICS[key]
    title = cfg["title_hi"] if hi else cfg["title_en"]

    files: dict[str, str] = {}
    if hasattr(session, "chart"):
        for name, svg in _vedic_svgs(session).items():
            files[f"{name}.svg"] = svg
    for k, label in (("d1_north", "D1 North"), ("d1_south", "D1 South"),
                     ("d9_north", "D9 North"), ("d9_south", "D9 South")):
        if f"{k}.svg" not in files:
            omitted.append(f"{T['omit_chart']}: {label}.")

    pos_table = _positions_table(bundle)
    all_houses = _houses_table(bundle)
    houses_rows_en = [list(r) for r in all_houses["rows"]]
    places = report_text.planet_places(pos_table["rows"])

    delin = None
    try:
        from .astro import delineation
        delin = delineation.delineate(session)
    except Exception as exc:
        log.info("delineation unavailable: %s", exc)
        omitted.append(T["omit_delineation"])
    dignities = ({n: p["dignity"]["state"].replace("_", " ") for n, p in delin["planets"].items()}
                 if delin else {})

    # Primary houses, in the topic's own order of importance. The earlier
    # filter compared "House 10" to the bare "10" in the table and never
    # matched, so every topic printed houses 1-5.
    wanted = cfg["houses"]
    by_house = {str(r[0]).strip(): r for r in houses_rows_en}
    shown = [by_house[str(h)] for h in wanted if str(h) in by_house]
    shown_hi = [[r[0], _translate_val(r[1], language), r[2], _translate_val(r[3], language),
                 _translate_val(r[4], language)] for r in shown] if hi else shown
    houses_tbl = {"headers": T["houses_headers"], "cols": [0, 0, 0, 0, 1], "rows": shown_hi}

    asc_sign_en = bundle["objects"]["ASC"]["sign"]
    planet_facts = (delin or {}).get("planets", {})
    wr = wiki.topic_read(key, asc_sign_en, houses_rows_en, places, planet_facts, hi) \
        if key in wiki.SCORE_HOUSES else None
    key_list, why = report_text.key_planets(key, houses_rows_en, hi)

    if key == "wealth":
        house_cards = wealth_plain.house_cards(asc_sign_en, houses_rows_en, places, planet_facts, wr, hi)
        planet_cards = wealth_plain.planet_cards(key_list, why, places, planet_facts, hi)
        houses_md = planets_md = ""
    else:
        houses_md = "\n".join(
            report_text.house_reading(h, houses_rows_en, places, dignities, hi) for h in wanted)
        if key in wiki.SCORE_HOUSES:
            summary = wiki.topic_summary_md(key, asc_sign_en, houses_rows_en, places, planet_facts, hi)
            houses_md = summary + "\n\n" + houses_md
        planet_lines = []
        for name in key_list:
            line = report_text.planet_reading(name, places, delin["planets"] if delin else None, hi)
            if line:
                planet_lines.append(f"{line}\n  *{why.get(name, '')}*")
        planets_md = "\n".join(planet_lines)
        if hi:
            planets_md = report_text.NOTE_EN_ONLY_HI + "\n\n" + planets_md
    career_md = ""
    if key == "career" and delin and delin.get("career") and not hi:
        career_md = "\n".join(
            f"* **{c['planet']}** ({c['role']}, from the {c['from']}): {c['theme']}."
            for c in delin["career"])

    dasha = None
    windows: list = []
    period_rows: list = []
    running_blocks: list = []
    running_maha = None
    if getattr(session.birth, "zodiac", "sidereal") == "sidereal":
        dasha, _ = _dasha_block(session, when, language)
        if dasha is not None:
            try:
                from .astro.delineation import ANTARDASHA_EFFECTS
                periods = _upcoming_periods(session, when, 365 * 3)
                running_maha = wiki.running_mahadasha(periods, when)
                if key == "wealth":
                    period_rows = wealth_plain.window_rows(periods, when, {k: why[k] for k in key_list}, hi)
                    windows = [[r["name"], markdown_blocks(r["text"])] for r in period_rows]
                    run_md = wealth_plain.running_md(running_maha, planet_facts, hi)
                    classical = wiki.running_dasha_md(running_maha, planet_facts, hi)
                    if run_md and classical:
                        run_md = run_md + "\n\n" + classical
                    running_blocks = markdown_blocks(run_md) if run_md else []
                else:
                    rows = report_text.outlook_rows(
                        periods, ANTARDASHA_EFFECTS, hi, when=when,
                        key_planets={k: why[k] for k in key_list}, key_label=T["marked"])
                    run_md = wiki.running_dasha_md(running_maha, planet_facts, hi)
                    windows = [[lbl, markdown_blocks(md)] for lbl, md in rows]
                    if run_md:
                        windows.insert(0, ["चल रही महादशा" if hi else "Running mahadasha", markdown_blocks(run_md)])
            except Exception as exc:
                log.warning("single report: sub-period windows unavailable: %s", exc)
    if dasha is None:
        omitted.append(T["omit_dasha"])

    dasha_data = None
    if dasha is not None:
        maha = dasha["summary"][2][1]
        antar = dasha["summary"][3][1]
        dasha_data = {
            "summary": [[T["mahadasha"], maha], [T["antardasha"], antar]],
            "table": {"headers": T["dasha_headers"], "cols": [0, 0, 0, 0, 1],
                      "rows": dasha["table"]["rows"][:5]},
        }

    yogas_tbl = _yogas_pdf_table(session, language=language)
    rem = None
    try:
        from .astro.remedies import recommend_remedies
        rem = recommend_remedies(session)
    except Exception as exc:
        log.info("remedies unavailable: %s", exc)
    remedies_md = report_text.remedies_section(rem, hi) if rem else ""

    asc_sign = _translate_val(bundle["objects"]["ASC"]["sign"], language)
    moon_sign = _translate_val(bundle["objects"].get("Moon", {}).get("sign", "—"), language)
    birth_rows = [
        *([[T["name"], display_name(meta)]] if display_name(meta) else []),
        [T["when"], meta.get("local_time", "—")],
        [T["place"], meta.get("place", "—")],
        [T["lagna"], asc_sign],
        [T["moon"], moon_sign],
    ]
    data = {
        "brand": brand,
        "title": title,
        "subject": cover_subject(meta, language),
        "lang": language,
        "cover": [
            [T["topic"], title],
            [T["born"], meta.get("local_time", "—")],
            [T["generated"], dt.datetime.now().strftime("%d %B %Y")],
        ],
        "footer": f"{brand} · divineastro.org",
        "scope": markdown_blocks(cfg["scope_hi"] if hi else cfg["scope_en"]),
        "birth": birth_rows,
        "d1_north": "d1_north.svg" if "d1_north.svg" in files else "",
        "d1_south": "d1_south.svg" if "d1_south.svg" in files else "",
        "d9_north": "d9_north.svg" if "d9_north.svg" in files else "",
        "d9_south": "d9_south.svg" if "d9_south.svg" in files else "",
        "houses": houses_tbl,
        "houses_read": markdown_blocks(houses_md),
        "planets": markdown_blocks(planets_md),
        "career": markdown_blocks(career_md),
        "dasha": dasha_data,
        "windows": windows,
        "windows_note": markdown_blocks(T["windows_note"]) if windows else [],
        "yogas": yogas_tbl,
        "remedies": markdown_blocks(remedies_md),
        "about": markdown_blocks(T["about"] + (("\n\n" + "\n".join(f"* {o}" for o in omitted)) if omitted else "")),
        "texts": T,
        "sample": _sample_block(sample, language),
    }
    if key == "wealth":
        files = {**files, **report_icons.icon_files(), "stars.png": _starfield_png(),
                 "verdict.svg": _verdict_svg(wr["total"])}
        name_txt = display_name(meta) or ""
        data.update({
            "theme": "night",
            "badge": "".join(w[0] for w in brand.split()[:2]).upper(),
            "cover_for": T["cover_for"].format(name=data["subject"]),
            "birth_card": {
                "initials": "".join(w[0] for w in name_txt.split()[:2]).upper() or "·",
                "name": name_txt or data["subject"],
                "rows": [["calendar", T["when"], meta.get("local_time", "—")],
                         ["pin", T["place"], meta.get("place", "—")],
                         ["ascend", T["lagna"], asc_sign],
                         ["moon", T["moon"], moon_sign]],
            },
            "house_cards": _card_data(house_cards),
            "houses_intro": markdown_blocks(wealth_plain.houses_intro(hi)),
            "planet_cards": _card_data(planet_cards),
            "brief": markdown_blocks(wealth_plain.brief_md(wr, places, planet_facts, running_maha, hi)),
            "actions": markdown_blocks(wealth_plain.actions_md(wr, hi)),
            "running": running_blocks,
            "period_key": markdown_blocks(T["period_key"]),
            "period_table": {"headers": T["period_headers"], "cols": [1, 0, 0, 0],
                             "rows": [[r["name"], r["from"], r["to"], r["verdict"]] for r in period_rows]},
            "verdict": {
                "title": wiki.TOPIC_LABEL[key][1 if hi else 0],
                "label": wr["verdict"] if hi else wr["verdict"].capitalize(),
                "score": f"अंक {wr['total']}" if hi else f"Score {wr['total']}",
                "note": ("पैमाना: -1 या कम दबाव में · 0 से 2 मिश्रित · 3 या अधिक अनुकूल।" if hi
                         else "Scale: -1 or lower strained · 0 to 2 mixed · 3 or higher supportive."),
            },
        })
    body = _WEALTH_BODY if key == "wealth" else _SINGLE_QUESTION_BODY
    return _compile(body, data, files)


SAMPLE_TEXTS = {
    "en": {"mark": "SAMPLE",
           "footer": "Sample for illustration, cast for a fictional chart. "
                     "Your report is cast from your own birth details."},
    "hi": {"mark": "नमूना",
           "footer": "उदाहरण के लिए नमूना, एक काल्पनिक कुंडली पर बना। "
                     "आपकी रिपोर्ट आपके अपने जन्म विवरण से बनती है।"},
}


def _sample_block(sample: bool, language: str) -> dict | None:
    """The watermark and footer for a sample PDF (None for a paid report)."""
    return SAMPLE_TEXTS.get(language, SAMPLE_TEXTS["en"]) if sample else None


def _report_language(language: str, notes: list[str]) -> str:
    """The language a paid report is really printed in.

    Hindi needs a Devanagari face. The production image refuses to build
    without one (Dockerfile), but a developer machine or a trimmed image may
    lack it, and Typst would then print empty boxes without a word. Print
    English instead and say so in the report.
    """
    if language == "hi" and not devanagari_font():
        logging.getLogger(__name__).warning(
            "Hindi report requested but no Devanagari font is installed; printing English")
        notes.append("This copy was printed in English because the Hindi font is not "
                     "installed on this server.")
        return "en"
    return language if language in ("en", "hi") else "en"


def _engine_inputs(session) -> dict:
    """Delineation + remedies from the rule engine, each best-effort."""
    out: dict = {"delin": None, "rem": None}
    try:
        from .astro import delineation
        out["delin"] = delineation.delineate(session)
    except Exception as exc:
        logging.getLogger(__name__).info("delineation unavailable: %s", exc)
    try:
        from .astro.remedies import recommend_remedies
        out["rem"] = recommend_remedies(session)
    except Exception as exc:
        logging.getLogger(__name__).info("remedies unavailable: %s", exc)
    return out


def _upcoming_periods(session, when: dt.datetime, days: int):
    periods, when = _mahadasha_periods(session, when)
    return report_text.antardasha_periods(periods, when, days, VIMSHOTTARI, SIDEREAL_YEAR)


def _dasha_block(session, when: dt.datetime, language: str):
    """The dasha summary + ladders both long reports print, or None.

    Returns (block, antardasha_lord). Raises nothing: a chart that cannot
    supply it gets (None, None) and the caller says so on the page."""
    hi = language == "hi"
    try:
        summary = vimshottari(session, when)
        maha, antar = summary.get("mahadasha"), summary.get("antardasha")
        antardasha_lord = antar["lord"] if antar else None

        def _period(p: dict) -> str:
            if not p:
                return "—"
            lord = _PLANETS_HI.get(p["lord"], p["lord"]) if hi else p["lord"]
            start, end = p["start"], p["end"]
            if hi:
                start, end = _month_year_hi(start), _month_year_hi(end)
            return f"{lord}  {start} – {end}"

        nak = summary["nakshatra"]
        nak_label = f"{_NAKSHATRAS_HI.get(nak, nak)} (पाद {summary['pada']})" if hi else f"{nak} (pada {summary['pada']})"

        yogini_summary_rows: list[list[str]] = []
        try:
            from .chart_service import yogini_dasha as _yogini_dasha
            yd = _yogini_dasha(session, when)

            def _yperiod(p: dict | None) -> str:
                if not p:
                    return "—"
                name = _YOGINI_HI.get(p["name"], p["name"]) if hi else p["name"]
                graha = _PLANETS_HI.get(p["graha"], p["graha"]) if hi else p["graha"]
                start, end = p["start"], p["end"]
                if hi:
                    start, end = _month_year_hi(start), _month_year_hi(end)
                return f"{name} — {graha}  {start} – {end}"

            yogini_summary_rows = [
                ["Yogini Dasha" if not hi else "योगिनी दशा", _yperiod(yd.get("mahadasha"))],
                ["Yogini Antardasha" if not hi else "योगिनी अंतर्दशा", _yperiod(yd.get("antardasha"))],
            ]
        except Exception as exc:
            logging.getLogger(__name__).info("yogini dasha unavailable: %s", exc)

        dasha = {
            "summary": [
                ["Moon" if not hi else "चंद्रमा", summary["moon_position"]],
                ["Nakshatra" if not hi else "नक्षत्र", nak_label],
                ["Mahadasha" if not hi else "वर्तमान महादशा", _period(maha)],
                ["Antardasha" if not hi else "वर्तमान अंतर्दशा", _period(antar)],
                *yogini_summary_rows,
                ["As of" if not hi else "तिथि के अनुसार", when.strftime("%d %B %Y")],
            ],
            "table": {
                "headers": ["Mahadasha", "Years", "From", "To", "Status"] if not hi else ["महादशा", "वर्ष", "आरंभ तिथि", "समाप्ति तिथि", "स्थिति"],
                "cols": [0, 0, 0, 0, 1],
                "rows": _dasha_ladder(session, when),
            },
            "antardasha": {
                "headers": ["Antardasha", "From", "To", "Status"] if not hi else ["अंतर्दशा", "आरंभ तिथि", "समाप्ति तिथि", "स्थिति"],
                "cols": [0, 0, 0, 1],
                "rows": _antardasha_ladder(session, when),
            },
        }
        if hi:
            dasha["table"]["rows"] = [[_translate_val(c, language) for c in r] for r in dasha["table"]["rows"]]
            dasha["antardasha"]["rows"] = [[_translate_val(c, language) for c in r] for r in dasha["antardasha"]["rows"]]
            dasha["summary"] = [[r[0], _translate_val(r[1], language)] for r in dasha["summary"]]
        return dasha, antardasha_lord
    except Exception as exc:
        logging.getLogger(__name__).warning("dasha tables unavailable: %s", exc)
        return None, None


def life_book_pdf(
    session,
    *,
    brand: str = "Divine Astro",
    site: str = "divineastro.org",
    when: dt.datetime | None = None,
    language: str = "en",
    sample: bool = False,
) -> bytes:
    """The Vedic Life Book: a long PDF horoscope from the customer's own chart.

    With a narration model configured, the three interpretation sections and
    the 12-month forecast are the model's. Without one (or when its call
    fails) they are built by the rule engine from the chart's own placements
    (app/report_text.py) and say so on the page. Nothing is dropped silently:
    anything the chart cannot supply is listed under "About this edition".
    """
    from .astro.ashtakavarga import calculate_ashtakavarga
    from .llm import generate_kundali_interpretations, generate_kundali_narratives

    log = logging.getLogger(__name__)
    when = when or dt.datetime.now()
    bundle = session.bundle
    birth = session.birth
    meta = bundle["meta"]
    omitted: list[str] = []
    language = _report_language(language, omitted)
    hi = language == "hi"
    texts = _LOCALIZED_TEXTS[language]

    # The four chart drawings (D1 and D9, North and South Indian).
    files: dict[str, str] = {}
    for name, svg in _vedic_svgs(session).items():
        files[f"{name}.svg"] = svg
    for key, label in (("d1_north", "D1 North Indian"), ("d1_south", "D1 South Indian"),
                       ("d9_north", "D9 North Indian"), ("d9_south", "D9 South Indian")):
        if f"{key}.svg" not in files:
            omitted.append(f"{texts['omit_chart']}: {label}.")

    dasha, antardasha_lord = None, None
    if birth.zodiac == "sidereal":
        dasha, antardasha_lord = _dasha_block(session, when, language)
        if dasha is None:
            omitted.append(texts["omit_dasha"])
    else:
        omitted.append(texts["omit_dasha_tropical"])

    av_table = {"headers": [], "cols": [], "rows": []}
    av_note = ""
    av_sav_by_house = None
    try:
        av_data = calculate_ashtakavarga(session, lang=language)
        raw = av_data["table"]
        av_table = {"headers": [str(h) for h in raw["headers"]],
                    "cols": [0] * len(raw["headers"]),
                    "rows": [[str(c) for c in row] for row in raw["rows"]]}
        av_note = av_data["financial_note"]
        av_sav_by_house = av_data["sav_by_house"]
    except Exception as exc:
        log.warning("life book: ashtakavarga unavailable: %s", exc)
        omitted.append(texts["omit_ashtakavarga"])

    vargas_table = _varga_grid(session)
    yogas_table = _yogas_pdf_table(session, language=language)
    pos_table = _positions_table(bundle)
    houses_table = _houses_table(bundle)
    aspects_table = _aspects_table(bundle)

    eng = _engine_inputs(session)
    delin, rem = eng["delin"], eng["rem"]
    if delin is None:
        omitted.append(texts["omit_delineation"])
    places = report_text.planet_places(pos_table["rows"])
    dignities = ({n: p["dignity"]["state"].replace("_", " ") for n, p in delin["planets"].items()}
                 if delin else {})

    analysis_input = {
        "meta": meta,
        "lagna": bundle["objects"]["ASC"]["sign"],
        "dasha": {"mahadasha": _current_mahadasha(dasha), "antardasha": {"lord": antardasha_lord}},
        "placements": pos_table["rows"],
        "houses": houses_table["rows"],
        "vargas": vargas_table,
        "yogas": _yogas_for_prompt(session),
    }
    if av_sav_by_house is not None:
        analysis_input["ashtakavarga"] = av_sav_by_house
    if "Moon" in bundle["objects"]:
        analysis_input["moon_sign"] = bundle["objects"]["Moon"]["sign"]
    if rem:
        analysis_input["remedies"] = rem
    if delin:
        analysis_input["dignities"] = [[n, p["dignity"]["state"].replace("_", " "), p["dignity"]["note"]]
                                       for n, p in delin["planets"].items()]
        analysis_input["house_placements"] = [[n, str(p["house"]), p["house_text"]]
                                              for n, p in delin["planets"].items()]

    # The engine text reads the English tables, so capture them before any
    # Hindi translation of the printed ones.
    houses_rows_en = [list(r) for r in houses_table["rows"]]
    yoga_rows = [list(r) for r in yogas_table["rows"]]

    narratives = generate_kundali_narratives(analysis_input, language=language)
    interpretations = generate_kundali_interpretations(analysis_input, language=language)
    model_outlook = narratives.get("source") == "model"
    model_interp = interpretations.get("source") == "model"

    if hi:
        for tbl in (pos_table, houses_table, aspects_table, vargas_table):
            tbl["headers"] = [_translate_val(h, language) for h in tbl["headers"]]
            tbl["rows"] = [[_translate_val(cell, language) for cell in row] for row in tbl["rows"]]

    # --- the readings: the model when it answered, the rule engine otherwise ---
    if model_interp:
        houses_md = interpretations["houses_detailed"]
        planets_md = interpretations["planets_detailed"]
        remedies_md = interpretations["yogas_remedies_detailed"]
    else:
        note = report_text.NOTE_ENGINE_HI if hi else report_text.NOTE_ENGINE_EN
        extra = ("\n\n" + report_text.NOTE_EN_ONLY_HI) if hi else ""
        houses_md = note + "\n\n" + report_text.houses_section(houses_rows_en, places, dignities, hi)
        planets_md = (note + extra + "\n\n"
                      + report_text.planets_section(places, delin["planets"] if delin else None, hi))
        remedies_md = note + "\n\n" + report_text.yogas_remedies_section(yoga_rows, rem, hi)
        if delin and delin.get("conjunctions") and not hi:
            planets_md += "\n\n### Conjunctions\n" + "\n".join(
                f"* **{' + '.join(c['planets'])} in {c['sign']}**: {report_text._sentence(c['note'])}"
                for c in delin["conjunctions"])

    # --- the 12 months ahead ---------------------------------------------------
    varshphal_title = texts["varshphal_title"]
    upcoming_md = house_summary_md = ""
    varshphal: list = []
    if model_outlook:
        varshphal = [[m, markdown_blocks(p)] for m, p in narratives["varshphal"]]
        upcoming_md, house_summary_md = narratives["key_periods"], narratives["house_summary"]
    elif birth.zodiac == "sidereal":
        try:
            from .astro.delineation import ANTARDASHA_EFFECTS
            periods = _upcoming_periods(session, when, 365)
            rows = report_text.outlook_rows(periods, ANTARDASHA_EFFECTS, hi, when=when)
            varshphal = [[lbl, markdown_blocks(md)] for lbl, md in rows]
            varshphal_title = texts["outlook_title"]
            upcoming_md = texts["outlook_note"]
        except Exception as exc:
            log.warning("life book: dasha outlook unavailable: %s", exc)
    if not varshphal:
        omitted.append(texts["omit_outlook"])

    data = {
        "brand": brand,
        "title": "Vedic Life Horoscope Book" if not hi else "सम्पूर्ण वैदिक जीवन कुंडली महाग्रन्थ",
        "subject": cover_subject(meta, language),
        "lang": language,
        "cover": [
            [texts["born"], meta["local_time"]],
            [texts["at"], meta["place"]],
            [texts["system"], _translate_val(f"{birth.zodiac} / {birth.ayanamsa} / {birth.house_system}", language)],
            [texts["generated"], dt.datetime.now().strftime("%d %B %Y")],
        ],
        "footer": f"{brand} · {site}",
        "birth": [
            [texts["born"], meta["local_time"]],
            [texts["at"], meta["place"]],
            [texts["system"], _translate_val(f"{birth.zodiac} / {birth.ayanamsa} / {birth.house_system}", language)],
            ["Lagna (Ascendant)" if not hi else "लग्न राशि", _translate_val(bundle["objects"]["ASC"]["sign"], language)],
            ["Moon Sign" if not hi else "चंद्र राशि", _translate_val(bundle["objects"].get("Moon", {}).get("sign", "—"), language)],
        ],
        "d1_north": "d1_north.svg" if "d1_north.svg" in files else "",
        "d1_south": "d1_south.svg" if "d1_south.svg" in files else "",
        "d9_north": "d9_north.svg" if "d9_north.svg" in files else "",
        "d9_south": "d9_south.svg" if "d9_south.svg" in files else "",
        "positions": pos_table,
        "houses": houses_table,
        "aspects": aspects_table,
        "ashtakavarga": av_table,
        "ashtakavarga_note": av_note,
        "vargas": vargas_table,
        "yogas": yogas_table,
        "dasha": dasha,
        "houses_detailed": markdown_blocks(houses_md),
        "planets_detailed": markdown_blocks(planets_md),
        "varshphal": varshphal,
        "varshphal_title": varshphal_title,
        "upcoming": markdown_blocks(upcoming_md),
        "house_summary": markdown_blocks(house_summary_md),
        "remedies_detailed": markdown_blocks(remedies_md),
        "omitted": markdown_blocks("\n".join(f"* {o}" for o in omitted)) if omitted else [],
        "texts": texts,
        "sample": _sample_block(sample, language),
    }
    return _compile(_LIFE_BOOK_BODY, data, files=files)


# --------------------------------------------------------------------------
# Filenames
# --------------------------------------------------------------------------

_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


def safe_filename(*parts: str, suffix: str = ".pdf") -> str:
    """An ASCII filename safe for a Content-Disposition header."""
    stem = "-".join(p for p in (_UNSAFE.sub("-", (p or "").strip()).strip("-")
                                for p in parts) if p)
    return (stem or "report")[:80] + suffix


__all__ = [
    "chart_pdf", "devanagari_font", "font_paths", "inline_spans",
    "life_book_pdf", "markdown_blocks", "pdf_font_report", "questions_pdf",
    "remedies_pdf", "single_question_pdf", "safe_filename",
]

