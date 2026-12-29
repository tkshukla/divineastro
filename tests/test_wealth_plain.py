"""Plain-language wealth text (app/wealth_plain.py): houses, planets, brief, actions and periods."""

import datetime as dt

from app import wealth_plain, wiki

ROWS = [
    ["1", "Aries", "", "Mars", "—"],
    ["2", "Scorpio", "", "Mars", "Saturn, Uranus"],
    ["5", "Aquarius", "", "Saturn", "Jupiter"],
    ["9", "Gemini", "", "Mercury", "—"],
    ["10", "Cancer", "", "Moon", "Mercury"],
    ["11", "Leo", "", "Sun", "Sun"],
]
PLACES = {
    "Mars": {"sign": "Sagittarius", "house": 3, "retro": False},
    "Saturn": {"sign": "Scorpio", "house": 2, "retro": False},
    "Jupiter": {"sign": "Aquarius", "house": 5, "retro": False},
    "Mercury": {"sign": "Cancer", "house": 10, "retro": False},
    "Moon": {"sign": "Cancer", "house": 10, "retro": False},
    "Sun": {"sign": "Leo", "house": 11, "retro": False},
    "Uranus": {"sign": "Scorpio", "house": 2, "retro": False},
}
PLANETS = {
    "Mars": {"dignity": {"state": "friendly_sign"}, "avastha": {"state": "Yuva"}},
    "Saturn": {"dignity": {"state": "enemy_sign"}},
    "Jupiter": {"dignity": {"state": "exaltation"}},
    "Mercury": {"dignity": {"state": "debilitation"}},
    "Moon": {"dignity": {"state": "neutral_sign"}},
    "Sun": {"dignity": {"state": "own_sign"}},
}


def _read(hi=False):
    return wiki.topic_read("wealth", "Aries", ROWS, PLACES, PLANETS, hi=hi)


def _houses(points):
    total = sum(points.values())
    return {"total": total, "score": wiki.score_of(total),
            "houses": [{"house": h, "lord": None, "points": p, "reasons": []} for h, p in points.items()]}


def test_house_card_is_plain_and_scored():
    cards = wealth_plain.house_cards("Aries", ROWS, PLACES, PLANETS, _read(), hi=False)
    card = next(c for c in cards if c["title"] == "Income and gains")
    assert "The ruler of this house is Sun, placed in Leo in the eleventh house" in card["body"]
    assert card["score"] == "+1"
    assert all("Uranus" not in c["body"] for c in cards)


def test_hindi_house_card_has_no_english_scaffolding():
    cards = wealth_plain.house_cards("Aries", ROWS, PLACES, PLANETS, _read(hi=True), hi=True)
    text = " ".join(c["body"] for c in cards)
    assert "The ruler" not in text and "Score" not in text
    assert "इस भाव के स्वामी" in text
    assert all(c["score"][0] in "+-0123456789" for c in cards)


def test_brief_gives_the_verdict_the_strongest_and_weakest_house_and_the_period():
    wr = _read()
    brief = wealth_plain.brief_md(wr, PLACES, PLANETS, "Mars", hi=False)
    assert f"Your wealth score is {wr['score']} out of 100" in brief
    assert "Your current major period is Mars" in brief
    assert "Your strongest money house is the" in brief or "No single money house stands out" in brief


def test_brief_admits_when_no_house_stands_out():
    brief = wealth_plain.brief_md(_houses({h: 0 for h in (2, 5, 9, 10, 11)}), PLACES, PLANETS, None, hi=False)
    assert "No single money house stands out" in brief


def test_actions_follow_the_verdict_and_name_the_weak_house():
    strained = wealth_plain.actions_md(_houses({2: -2, 5: 0, 9: 0, 10: 0, 11: 0}), hi=False)
    assert "avoid large speculative bets" in strained.lower()
    assert "Your second house needs the most care" in strained
    assert "not financial advice" in strained
    supportive = wealth_plain.actions_md(_houses({2: 1, 5: 1, 9: 1, 10: 1, 11: 1}), hi=False)
    assert "build savings" in supportive
    assert "needs the most care" not in supportive


def test_planet_cards_describe_condition_in_plain_words():
    cards = wealth_plain.planet_cards(["Mercury", "Jupiter", "Saturn"], {"Mercury": "lord of the 2nd house"},
                                      PLACES, PLANETS, hi=False)
    body = {c["title"]: c["body"] for c in cards}
    assert "weak, in its debilitated sign" in body["Mercury"]
    assert "at its best, in its exalted sign" in body["Jupiter"]
    assert "uneasy, in an enemy's sign" in body["Saturn"]
    assert "Why it matters here: lord of the 2nd house." in body["Mercury"]


def test_window_rows_mark_running_period_and_key_periods():
    when = dt.datetime(2026, 6, 1)
    periods = [("Mars", "Venus", dt.datetime(2026, 1, 1), dt.datetime(2026, 9, 1)),
               ("Mars", "Saturn", dt.datetime(2026, 9, 1), dt.datetime(2027, 3, 1))]
    rows = wealth_plain.window_rows(periods, when, {"Saturn": "lord of the 2nd house"}, hi=False)
    assert "running now" in rows[0]["name"]
    assert "supportive for money" in rows[0]["text"]
    assert rows[1]["verdict"] == "demanding"
    assert "demanding for money" in rows[1]["text"]
    assert "This period switches the topic on (Saturn: lord of the 2nd house)" in rows[1]["text"]


def test_career_cards_use_career_houses_and_wording():
    wr = wiki.topic_read("career", "Aries", ROWS, PLACES, PLANETS, hi=False)
    cards = wealth_plain.house_cards("Aries", ROWS, PLACES, PLANETS, wr, hi=False, topic="career")
    titles = {c["title"] for c in cards}
    assert "Career and profession" in titles and "Gains and results" in titles
    assert "Income and gains" not in titles
    assert all("money" not in c["body"].lower() for c in cards if c["title"] == "Career and profession")
    brief = wealth_plain.brief_md(wr, PLACES, PLANETS, "Mars", hi=False, topic="career")
    assert f"Your career score is {wr['score']} out of 100" in brief
    assert "Your strongest career house is the" in brief or "No single career house stands out" in brief


def test_marriage_window_rows_use_marriage_wording():
    when = dt.datetime(2026, 6, 1)
    periods = [("Venus", "Jupiter", dt.datetime(2026, 1, 1), dt.datetime(2026, 9, 1)),
               ("Venus", "Saturn", dt.datetime(2026, 9, 1), dt.datetime(2027, 3, 1))]
    rows = wealth_plain.window_rows(periods, when, {}, hi=False, topic="marriage")
    assert "supportive for relationships and marriage" in rows[0]["text"]
    assert "demanding for relationships and marriage" in rows[1]["text"]
    assert "money" not in " ".join(r["text"] for r in rows).lower()


def test_hindi_topic_headers_follow_the_topic():
    wr = wiki.topic_read("marriage", "Aries", ROWS, PLACES, PLANETS, hi=True)
    assert "विवाह-स्कोर" in wealth_plain.brief_md(wr, PLACES, PLANETS, None, hi=True, topic="marriage")
    assert "इच्छापूर्ति" in " ".join(
        c["title"] for c in wealth_plain.house_cards("Aries", ROWS, PLACES, PLANETS, wr, hi=True, topic="marriage"))


def test_band_thresholds_match_the_scoring():
    assert wiki.band(2) == "supportive"
    assert wiki.band(1) == "mixed" and wiki.band(0) == "mixed"
    assert wiki.band(-1) == "mixed"
    assert wiki.band(-2) == "strained"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
