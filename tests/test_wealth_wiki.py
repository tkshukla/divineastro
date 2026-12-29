"""Wealth summary scoring and book-based placement lookups (app/wiki.py)."""

from app import wiki


def _rows(lords_occ):
    return [[str(h), "Sign", "", lord, "—"] for h, lord in lords_occ.items()]


def test_supportive_when_good_lords_and_benefics():
    rows = _rows({2: "Venus", 9: "Jupiter", 11: "Mercury"})
    places = {
        "Venus": {"sign": "Taurus", "house": 2, "retro": False},
        "Jupiter": {"sign": "Sagittarius", "house": 9, "retro": False},
        "Mercury": {"sign": "Virgo", "house": 11, "retro": False},
    }
    dig = {n: {"dignity": {"state": "own_sign"}} for n in ("Venus", "Jupiter", "Mercury")}
    r = wiki.wealth_read("Aries", rows, places, dig, hi=False)
    assert r["verdict"] == "supportive", r
    assert r["total"] >= 3


def test_strained_when_weak_lords_and_malefics_in_wealth_houses():
    rows = _rows({2: "Saturn", 9: "Mars", 11: "Rahu"})
    places = {
        "Saturn": {"sign": "Aries", "house": 8, "retro": False},
        "Mars": {"sign": "Cancer", "house": 9, "retro": False},
        "Rahu": {"sign": "Libra", "house": 11, "retro": False},
        "Ketu": {"sign": "Aries", "house": 2, "retro": False},
    }
    dig = {"Saturn": {"dignity": {"state": "debilitation"}}}
    r = wiki.wealth_read("Aries", rows, places, dig, hi=False)
    assert r["verdict"] == "strained", r


def test_lookup_names_its_source():
    text, source = wiki.placement("Aries", "Sun", 1)
    assert text
    assert source == wiki.SOURCE_BHRIGU


def test_hindi_verdict_label():
    rows = _rows({2: "Venus", 9: "Jupiter", 11: "Mercury"})
    places = {"Venus": {"sign": "Taurus", "house": 2, "retro": False}}
    dig = {"Venus": {"dignity": {"state": "exaltation"}}}
    r = wiki.wealth_read("Aries", rows, places, dig, hi=True)
    assert r["verdict"] in ("अनुकूल", "मिश्रित", "दबाव में")


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
