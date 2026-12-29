"""Book-derived lookups for reports. Every reading says which source it came from.

The text lives in app/astro/delineation.py (the Brihat Jataka tables and a
traditional Bhrigu-school per-Lagna table). This module finds the right entry
for a placement and scores how the wealth houses are held. The score is this
app's own summary rule, not a classical verdict, and the report says so.
"""

from __future__ import annotations

from .astro import delineation as dl
from .report_text import _p

WEALTH_HOUSES = (2, 9, 11)
BENEFIC = ("Jupiter", "Venus", "Mercury")
MALEFIC = ("Saturn", "Mars", "Rahu", "Ketu")
GOOD_DIGNITY = ("exaltation", "moolatrikona", "own_sign")
BAD_DIGNITY = ("debilitation", "enemy_sign")
DUSTHANA = (6, 8, 12)

SOURCE_BHRIGU = "a traditional Bhrigu-school per-Lagna table"
SOURCE_BJ = "Brihat Jataka ch. 20 (Varaha Mihira, tr. Chidambaram Iyer, 1885)"

_HOUSE_NAME = {2: ("2nd", "द्वितीय"), 9: ("9th", "नवम"), 11: ("11th", "एकादश")}


def placement(lagna_sign: str, planet: str, house: int) -> tuple[str | None, str]:
    """The reading for one planet in one house, and where it comes from."""
    text = dl.bhrigu_house_text(lagna_sign, planet, house)
    if text:
        return text, SOURCE_BHRIGU
    text = dl.planet_house_text(planet, house, lagna_sign)
    return (text or None), SOURCE_BJ


def wealth_read(lagna_sign: str, houses_rows: list[list[str]], places: dict[str, dict],
                delin_planets: dict[str, dict], hi: bool) -> dict:
    """Score the 2nd, 9th and 11th houses. Points, reasons and an overall verdict.

    Per house: lord in a good dignity +1, in a bad one -1; lord in a dusthana
    (6, 8, 12) -1; each benefic occupant +1; each malefic occupant -1.
    Total of +3 or more is supportive, -1 or less is strained, else mixed.
    """
    lord_of = {int(str(r[0]).strip()): str(r[3]).strip() for r in houses_rows
               if str(r[0]).strip().isdigit()}
    total = 0
    houses = []
    for h in WEALTH_HOUSES:
        lord = lord_of.get(h)
        pts, reasons = 0, []
        lp = places.get(lord) if lord else None
        state = ((delin_planets.get(lord) or {}).get("dignity") or {}).get("state") if lord else None
        if state in GOOD_DIGNITY:
            pts += 1
            reasons.append("भावेश अच्छी राशि में" if hi else "lord in a good sign")
        elif state in BAD_DIGNITY:
            pts -= 1
            reasons.append("भावेश नीच या शत्रु राशि में" if hi else "lord debilitated or in an enemy's sign")
        if lp and lp["house"] in DUSTHANA:
            pts -= 1
            reasons.append("भावेश षष्ठ/अष्टम/द्वादश में" if hi else "lord in a difficult house (6, 8 or 12)")
        for name, p in places.items():
            if p["house"] != h or name == lord:
                continue
            if name in BENEFIC:
                pts += 1
                reasons.append(f"शुभ ग्रह {_p(name, hi)} स्थित" if hi else f"benefic {name} placed here")
            elif name in MALEFIC:
                pts -= 1
                reasons.append(f"पाप ग्रह {_p(name, hi)} स्थित" if hi else f"malefic {name} placed here")
        total += pts
        houses.append({"house": h, "lord": lord, "points": pts, "reasons": reasons})
    if total >= 3:
        verdict = "अनुकूल" if hi else "supportive"
    elif total <= -1:
        verdict = "दबाव में" if hi else "strained"
    else:
        verdict = "मिश्रित" if hi else "mixed"
    return {"total": total, "verdict": verdict, "houses": houses}


def occupants_of(houses: list[int], places: dict[str, dict]) -> list[tuple[str, int]]:
    """Planets placed in any of the given houses, as (planet, house)."""
    return [(name, p["house"]) for name, p in places.items() if p["house"] in houses]


def house_name(h: int, hi: bool) -> str:
    return _HOUSE_NAME[h][1 if hi else 0]
