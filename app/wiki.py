"""Book-derived readings with citations, for reports and Q&A.

Every reading returned here carries the source it came from. The texts live in
app/astro/delineation.py; this module chooses the entry, scores the topic
houses by this app's own rule (not a classical verdict), and composes the
cited sections. Nothing here calls a language model.
"""

from __future__ import annotations

import datetime as dt
import os
import re
from typing import NamedTuple

from .astro import delineation as dl
from .report_text import _p

SRC_BHRIGU = "Bhrigu Samhita (Hindi compilation, 1975), per-Lagna house reading"
SRC_BJ_HOUSE = "Brihat Jataka ch. 20, planets in the houses (tr. N. Chidambaram Iyer, 1885)"
SRC_BJ_CAREER = "Brihat Jataka ch. 10, avocation (tr. N. Chidambaram Iyer, 1885)"
SRC_BJ_DASHA = "Brihat Jataka ch. 8, dasha effects (tr. N. Chidambaram Iyer, 1885)"

# The houses each topic's verdict is read from. Lords and occupants of these
# houses are scored; see topic_read().
SCORE_HOUSES = {"wealth": (2, 9, 11), "career": (10, 11, 2), "marriage": (7, 11, 2)}
TOPIC_LABEL = {
    "wealth": ("Wealth houses", "धन-भाव"),
    "career": ("Career houses", "कर्म-भाव"),
    "marriage": ("Marriage houses", "विवाह-भाव"),
}
BENEFIC = ("Jupiter", "Venus", "Mercury")
MALEFIC = ("Saturn", "Mars", "Rahu", "Ketu")
SCORE_MALEFIC = ("Saturn", "Mars")
SCORE_KARAKA = {"wealth": "Jupiter", "career": "Sun", "marriage": "Venus"}
GOOD_DIGNITY = ("exaltation", "moolatrikona", "own_sign")
BAD_DIGNITY = ("debilitation", "enemy_sign")
WEAK_DIGNITY = ("debilitation",)
DUSTHANA = (6, 8, 12)

_ORDINAL = {1: ("1st", "प्रथम"), 2: ("2nd", "द्वितीय"), 3: ("3rd", "तृतीय"), 4: ("4th", "चतुर्थ"),
            5: ("5th", "पंचम"), 6: ("6th", "षष्ठ"), 7: ("7th", "सप्तम"), 8: ("8th", "अष्टम"),
            9: ("9th", "नवम"), 10: ("10th", "दशम"), 11: ("11th", "एकादश"), 12: ("12th", "द्वादश")}

_DETAIL_RE = re.compile(r"^([A-Za-z]+) ([A-Za-z]+) .*?H(\d{1,2})$")


def qa_from_wiki() -> bool:
    """ASTRO_QA_ENGINE=wiki answers questions from this module; anything else keeps the LLM rewrite."""
    return os.environ.get("ASTRO_QA_ENGINE", "llm").strip().lower() == "wiki"


class Entry(NamedTuple):
    text: str
    source: str


VERDICT_WORDS = {"supportive": ("supportive", "अनुकूल"), "mixed": ("mixed", "मिश्रित"),
                 "strained": ("strained", "दबाव में")}


def band(total: int) -> str:
    """supportive at +2 or more, strained at -2 or less, mixed in between (scores 70+, 30-, 31-69)."""
    if total >= 2:
        return "supportive"
    if total <= -2:
        return "strained"
    return "mixed"


def score_of(total: int) -> int:
    """The 0-100 score shown to the reader: a total of 0 is 50, each point is 10."""
    return max(0, min(100, 50 + total * 10))


def house_name(h: int, hi: bool) -> str:
    return _ORDINAL[h][1 if hi else 0]


def favourable(state: str | None) -> bool | None:
    """True for a good dignity, False for a weak one, None when neither reads clearly."""
    if state in GOOD_DIGNITY:
        return True
    if state in BAD_DIGNITY:
        return False
    return None


def placement(lagna_sign: str, planet: str, house: int) -> Entry | None:
    """The reading for one graha in one house from this Lagna, with its source."""
    text = dl.bhrigu_house_text(lagna_sign, planet, house)
    if text:
        return Entry(text, SRC_BHRIGU)
    text = dl.planet_house_text(planet, house, lagna_sign)
    return Entry(text, SRC_BJ_HOUSE) if text else None


def career_theme(planet: str) -> Entry | None:
    text = dl.CAREER_BY_PLANET.get(planet)
    return Entry(text, SRC_BJ_CAREER) if text else None


def dasha_reading(planet: str, fav: bool | None) -> Entry | None:
    """The Brihat Jataka dasha result for a graha, when its condition reads as favourable or not."""
    if fav is None:
        return None
    text = dl.mahadasha_reading(planet, fav)
    return Entry(text, SRC_BJ_DASHA) if text else None


def running_mahadasha(periods: list, when: dt.datetime) -> str | None:
    """The mahadasha lord in force at `when`, from (maha, antar, start, end) periods."""
    for maha, _antar, start, end in periods:
        if start <= when.replace(tzinfo=start.tzinfo) <= end:
            return maha
    return None


def topic_read(topic: str, lagna_sign: str, houses_rows: list[list[str]], places: dict[str, dict],
               delin_planets: dict[str, dict], hi: bool) -> dict:
    """Score the topic's houses and its karaka: points, reasons, a 0-100 score and a verdict.

    Per house: lord in a good dignity +1, debilitated -1; lord in a dusthana (6, 8, 12) -1;
    each benefic occupant +1; each Saturn or Mars occupant -1. The topic's karaka counts
    the same way as a lord. Enemy signs and the nodes are neutral.
    """
    lord_of = {int(str(r[0]).strip()): str(r[3]).strip() for r in houses_rows
               if str(r[0]).strip().isdigit()}
    total = 0
    houses = []
    for h in SCORE_HOUSES[topic]:
        lord = lord_of.get(h)
        pts, reasons = 0, []
        lp = places.get(lord) if lord else None
        state = ((delin_planets.get(lord) or {}).get("dignity") or {}).get("state") if lord else None
        if state in GOOD_DIGNITY:
            pts += 1
            reasons.append("भावेश अच्छी राशि में" if hi else "lord in a good sign")
        elif state in WEAK_DIGNITY:
            pts -= 1
            reasons.append("भावेश नीच राशि में" if hi else "lord debilitated")
        if lp and lp["house"] in DUSTHANA:
            pts -= 1
            reasons.append("भावेश षष्ठ/अष्टम/द्वादश में" if hi else "lord in a difficult house (6, 8 or 12)")
        for name, p in places.items():
            if p["house"] != h or name == lord:
                continue
            if name in BENEFIC:
                pts += 1
                reasons.append(f"शुभ ग्रह {_p(name, hi)} स्थित" if hi else f"benefic {name} placed here")
            elif name in SCORE_MALEFIC:
                pts -= 1
                reasons.append(f"पाप ग्रह {_p(name, hi)} स्थित" if hi else f"malefic {name} placed here")
        total += pts
        houses.append({"house": h, "lord": lord, "points": pts, "reasons": reasons})
    karaka = SCORE_KARAKA[topic]
    kstate = ((delin_planets.get(karaka) or {}).get("dignity") or {}).get("state")
    kpts = 1 if kstate in GOOD_DIGNITY else -1 if kstate in WEAK_DIGNITY else 0
    total += kpts
    return {"total": total, "score": score_of(total), "verdict": VERDICT_WORDS[band(total)][1 if hi else 0],
            "houses": houses, "karaka": {"planet": karaka, "points": kpts}}


def topic_summary_md(topic: str, lagna_sign: str, houses_rows: list[list[str]], places: dict[str, dict],
                     delin_planets: dict[str, dict], hi: bool) -> str:
    """The topic's house score, each house's reasons, and the cited readings of its occupants."""
    wr = topic_read(topic, lagna_sign, houses_rows, places, delin_planets, hi)
    label = TOPIC_LABEL[topic][1 if hi else 0]
    if hi:
        lines = [f"**{label}: {wr['verdict']}** (अंक {wr['score']})। यह इस ऐप के नियमों पर आधारित सारांश है, "
                 "शास्त्रीय निर्णय नहीं: हर भाव के अंक उसके भावेश की स्थिति, भावेश का भाव और उसमें स्थित "
                 "शुभ/पाप ग्रहों से तय होते हैं।"]
    else:
        lines = [f"**{TOPIC_LABEL[topic][0]}: {wr['verdict']}** (score {wr['score']}). This summary follows "
                 "this app's rules, not a classical verdict: each house earns points from its lord's dignity "
                 "and house, and from benefic or malefic planets placed in it."]
    for hs in wr["houses"]:
        name = house_name(hs["house"], hi)
        why = "; ".join(hs["reasons"]) if hs["reasons"] else ("कोई स्पष्ट संकेत नहीं" if hi else "no clear signal")
        lord = _p(hs["lord"], hi) if hs["lord"] else "—"
        if hi:
            lines.append(f"* **{name} भाव** (भावेश {lord}): {hs['points']:+d} — {why}")
        else:
            lines.append(f"* **{name} house** (lord {lord}): {hs['points']:+d} — {why}")
    if not hi:
        for name, p in places.items():
            if p["house"] not in SCORE_HOUSES[topic]:
                continue
            e = placement(lagna_sign, name, p["house"])
            if e:
                lines.append(f"* **{name} in the {house_name(p['house'], False)} house**: {e.text} "
                             f"*Source: {e.source}.*")
    return "\n".join(lines)


def running_dasha_md(maha: str | None, delin_planets: dict[str, dict], hi: bool) -> str | None:
    """The running mahadasha lord and its cited Brihat Jataka result, English only."""
    if not maha:
        return None
    state = ((delin_planets.get(maha) or {}).get("dignity") or {}).get("state")
    e = dasha_reading(maha, favourable(state))
    if e is None:
        return None
    head = (f"**{maha} mahadasha**: " if not hi else f"**{_p(maha, hi)} महादशा**: ")
    return f"{head}{e.text}. *Source: {e.source}.*" + (
        "\n\n> इस पाठ का मूल स्रोत अंग्रेज़ी में है।" if hi else "")


def qa_answer(lagna_sign: str, result: dict, hi: bool) -> tuple[str, list[str]]:
    """The engine's answer with a cited section of book readings for the planets it used.

    Planets come from the evidence the engine scored (its `detail` is
    "Planet Sign deg Hn"), strongest first. Returns (text, sources). When no
    planet has a reading, the engine's answer is returned unchanged.
    """
    seen: dict[str, int] = {}
    for e in result.get("evidence") or []:
        m = _DETAIL_RE.match(e.get("detail") or "")
        if not m:
            continue
        planet, house = m.group(1), int(m.group(3))
        if planet in seen or house not in range(1, 13):
            continue
        seen[planet] = house
        if len(seen) == 4:
            break
    items, sources = [], []
    for planet, house in seen.items():
        e = placement(lagna_sign, planet, house)
        if e is None:
            continue
        items.append(f"* **{_p(planet, hi)} in the {house_name(house, hi)} house**: {e.text} *({e.source})*")
        if e.source not in sources:
            sources.append(e.source)
    base = result.get("answer") or ""
    if not items:
        return base, []
    if hi:
        heading = "### शास्त्रीय पाठ (किताबों से)"
        note = "> इन पाठों का मूल अंग्रेज़ी में है।"
    else:
        heading = "### From the classical texts"
        note = ""
    body = "\n".join(items)
    text = f"{base}\n\n{heading}\n{note + chr(10) if note else ''}{body}"
    return text.strip(), sources
