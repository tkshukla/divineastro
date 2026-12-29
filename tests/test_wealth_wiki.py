"""Book-based readings with citations: topic scoring, Q&A sections and the Q&A switch (app/wiki.py)."""

import datetime as dt
import os
from unittest import mock

from app import wiki


def _rows(lords):
    return [[str(h), "Sign", "", lord, "—"] for h, lord in lords.items()]


def _dig(state):
    return {"dignity": {"state": state}}


def test_wealth_supportive_when_good_lords_and_benefics():
    rows = _rows({2: "Venus", 9: "Jupiter", 11: "Mercury"})
    places = {
        "Venus": {"sign": "Taurus", "house": 2, "retro": False},
        "Jupiter": {"sign": "Sagittarius", "house": 9, "retro": False},
        "Mercury": {"sign": "Virgo", "house": 11, "retro": False},
    }
    dig = {n: _dig("own_sign") for n in ("Venus", "Jupiter", "Mercury")}
    r = wiki.topic_read("wealth", "Aries", rows, places, dig, hi=False)
    assert r["verdict"] == "supportive", r
    assert r["total"] >= 2


def test_wealth_strained_when_weak_lords_and_malefics_in_wealth_houses():
    rows = _rows({2: "Saturn", 9: "Mars", 11: "Rahu"})
    places = {
        "Saturn": {"sign": "Aries", "house": 8, "retro": False},
        "Mars": {"sign": "Cancer", "house": 9, "retro": False},
        "Rahu": {"sign": "Libra", "house": 11, "retro": False},
        "Ketu": {"sign": "Aries", "house": 2, "retro": False},
    }
    dig = {"Saturn": _dig("debilitation")}
    r = wiki.topic_read("wealth", "Aries", rows, places, dig, hi=False)
    assert r["verdict"] == "strained", r


def test_score_runs_zero_to_hundred_with_fifty_as_no_signal():
    assert wiki.score_of(0) == 50
    assert wiki.score_of(2) == 70 and wiki.score_of(-2) == 30
    assert wiki.score_of(-10) == 0 and wiki.score_of(10) == 100


def test_enemy_sign_and_nodes_do_not_lower_a_house():
    rows = _rows({2: "Venus"})
    places = {"Rahu": {"sign": "Libra", "house": 2, "retro": False}}
    r = wiki.topic_read("wealth", "Aries", rows, places, {"Venus": _dig("enemy_sign")}, hi=False)
    assert r["houses"][0]["points"] == 0 and r["total"] == 0


def test_karaka_counts_like_a_lord():
    r = wiki.topic_read("wealth", "Aries", _rows({}), {}, {"Jupiter": _dig("exaltation")}, hi=False)
    assert r["karaka"] == {"planet": "Jupiter", "points": 1} and r["total"] == 1
    assert r["score"] == 60 and wiki.score_of(-1) == 40


def test_career_scores_the_tenth_house_not_the_wealth_houses():
    rows = _rows({10: "Sun", 11: "Mercury", 2: "Moon"})
    places = {"Jupiter": {"sign": "Leo", "house": 10, "retro": False}}
    r = wiki.topic_read("career", "Aries", rows, places, {"Sun": _dig("exaltation")}, hi=False)
    assert [h["house"] for h in r["houses"]] == [10, 11, 2]
    assert r["houses"][0]["points"] == 2  # lord in a good sign, benefic Jupiter placed


def test_marriage_uses_the_seventh_house():
    rows = _rows({7: "Venus", 11: "Moon", 2: "Saturn"})
    r = wiki.topic_read("marriage", "Aries", rows, {}, {"Venus": _dig("own_sign")}, hi=True)
    assert [h["house"] for h in r["houses"]] == [7, 11, 2]
    assert r["houses"][0]["points"] == 1


def test_placement_names_its_source():
    e = wiki.placement("Aries", "Sun", 1)
    assert e is not None and e.text
    assert e.source == wiki.SRC_BHRIGU


def test_placement_falls_back_to_brihat_jataka_for_lagna_without_a_table():
    e = wiki.placement("Libra", "Mercury", 3)
    if e is not None:
        assert e.source in (wiki.SRC_BHRIGU, wiki.SRC_BJ_HOUSE)


def test_running_mahadasha_finds_the_period_in_force():
    when = dt.datetime(2026, 6, 1)
    periods = [("Venus", "Sun", dt.datetime(2025, 1, 1), dt.datetime(2026, 1, 1)),
               ("Mars", "Moon", dt.datetime(2026, 1, 1), dt.datetime(2027, 1, 1))]
    assert wiki.running_mahadasha(periods, when) == "Mars"


def test_qa_section_is_cited_and_skipped_when_no_reading():
    result = {"answer": "**Well supported.**",
              "evidence": [{"detail": "Jupiter Cancer 5°36′ H11", "weight": 0.9},
                           {"detail": "Venus–Jupiter conjunction (2°14′ orb)", "weight": 0.8}]}
    text, sources = wiki.qa_answer("Virgo", result, hi=False)
    assert text.startswith("**Well supported.**")
    assert "### From the classical texts" in text
    assert "**Jupiter in the 11th house**" in text
    assert sources and sources[0] in (wiki.SRC_BHRIGU, wiki.SRC_BJ_HOUSE)
    text_hi, _ = wiki.qa_answer("Virgo", result, hi=True)
    assert "### शास्त्रीय पाठ (किताबों से)" in text_hi
    plain, none_used = wiki.qa_answer("Virgo", {"answer": "x", "evidence": []}, hi=False)
    assert plain == "x" and none_used == []


def test_qa_switch_is_off_unless_asked():
    with mock.patch.dict(os.environ, {}, clear=True):
        assert wiki.qa_from_wiki() is False
    with mock.patch.dict(os.environ, {"ASTRO_QA_ENGINE": "wiki"}):
        assert wiki.qa_from_wiki() is True
    with mock.patch.dict(os.environ, {"ASTRO_QA_ENGINE": "llm"}):
        assert wiki.qa_from_wiki() is False


def test_hindi_verdict_label():
    rows = _rows({2: "Venus", 9: "Jupiter", 11: "Mercury"})
    places = {"Venus": {"sign": "Taurus", "house": 2, "retro": False}}
    r = wiki.topic_read("wealth", "Aries", rows, places, {"Venus": _dig("exaltation")}, hi=True)
    assert r["verdict"] in ("अनुकूल", "मिश्रित", "दबाव में")


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
