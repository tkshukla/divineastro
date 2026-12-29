"""Plain-language wealth report text: what each house, planet and period means for money.

Every sentence is built from facts the rule engine already has (house lords,
where they sit, dignity, life stage, the running dasha). The classical notes
stay in the report as cited quotations underneath; these functions write the
sentences a reader meets first, in everyday words.
"""

from __future__ import annotations

import datetime as dt

from . import report_text as rt
from . import wiki

HOUSE_PLAIN = {
    2: {"en": ("Savings and the money you keep",
               "It covers your savings, the cash you hold, family money and how you talk about money.",
               "keep an eye on how you hold on to what you earn"),
        "hi": ("बचत और संचित धन",
               "इसमें आपकी बचत, हाथ में रखा नकद, परिवार का धन और धन के बारे में आपकी बातचीत आती है।",
               "देखें कि जो कमाते हैं, उसे कैसे सँभालकर रखते हैं")},
    5: {"en": ("Judgement, speculation and past merit",
               "It covers how you handle risk and investments, your taste for speculation, and the results of good deeds from the past.",
               "be careful with speculation and unverified tips"),
        "hi": ("विवेक, सट्टा और पूर्व-पुण्य",
               "इसमें जोखिम और निवेश को संभालने का ढंग, सट्टे की प्रवृत्ति और पूर्व कर्मों का फल आता है।",
               "सट्टे और बिना जाँचे टिप्स से सावधान रहें")},
    9: {"en": ("Fortune and support",
               "It covers luck, the blessings of elders and teachers, and long-term good fortune.",
               "do not rely on luck alone; seek advice from elders and mentors"),
        "hi": ("भाग्य और सहारा",
               "इसमें भाग्य, बड़ों और गुरुओं का आशीर्वाद और दीर्घकालिक शुभ-फल आते हैं।",
               "केवल भाग्य पर न छोड़ें; बड़ों और मार्गदर्शकों से सलाह लें")},
    10: {"en": ("Livelihood and career",
                "It covers your profession, your business and the way you make a living.",
                "build your skills and reputation for steady work"),
         "hi": ("आजीविका और कर्म",
                "इसमें आपका पेशा, व्यवसाय और जीविका कमाने का तरीका आता है।",
                "स्थिर काम के लिए अपना कौशल और साख बढ़ाएँ")},
    11: {"en": ("Income and gains",
                "It covers what comes in from work, business and friends, and the gains you collect.",
                "chase your dues and build more than one source of income"),
         "hi": ("आय और लाभ",
                "इसमें काम, व्यवसाय और मित्रों से आने वाली आय और आपके लाभ आते हैं।",
                "बकाया वसूलें और आय के एक से अधिक स्रोत बनाएँ")},
}

DIGNITY_PLAIN = {
    "exaltation": ("at its best, in its exalted sign", "उच्च राशि में, पूरे बल के साथ", True),
    "moolatrikona": ("strong, in its special zone (moolatrikona)", "मूलत्रिकोण में, बलवान", True),
    "own_sign": ("comfortable, in its own sign", "अपनी स्वराशि में, सहज", True),
    "friendly_sign": ("fairly comfortable, in a friend's sign", "मित्र राशि में, ठीक-ठाक सहज", None),
    "neutral_sign": ("steady, in a neutral sign", "सम राशि में, सामान्य", None),
    "enemy_sign": ("uneasy, in an enemy's sign", "शत्रु राशि में, असहज", False),
    "debilitation": ("weak, in its debilitated sign", "नीच राशि में, कमजोर", False),
}

AVASTHA_PLAIN = {
    "Bala": ("young, so its results come slowly", "बाल्य अवस्था में, फल धीरे आते हैं"),
    "Kumara": ("growing, so its results build up over time", "कुमार अवस्था में, फल धीरे-धीरे बढ़ते हैं"),
    "Yuva": ("in its prime, so it gives results in full", "युवा अवस्था में, पूरे फल देता है"),
    "Vriddha": ("past its peak, so its results come more slowly", "वृद्ध अवस्था में, फल धीमे आते हैं"),
    "Mrita": ("weakened, and it wakes up only in a stronger period", "मृत अवस्था में, किसी बलवान दशा में ही सक्रिय होता है"),
}

# role, good sentence, demanding sentence: what a planet does to money.
PLANET_MONEY = {
    "Sun": {"en": ("authority, government ties and recognition",
                   "Recognition and help from people in authority come your way.",
                   "Pride or friction with authority can cost money."),
            "hi": ("सत्ता, सरकारी संबंध और मान-सम्मान",
                   "सत्ता में बैठे लोगों से मान और सहायता मिलती है।",
                   "अहंकार या सत्ता से टकराव से धन की हानि हो सकती है।")},
    "Moon": {"en": ("the mind, public dealings and household comfort",
                    "Steady income comes from the public and from household trade.",
                    "Mood swings can lead to impulsive spending."),
             "hi": ("मन, जनसंपर्क और घरेलू सुख",
                    "जनता और घरेलू व्यापार से स्थिर आय मिलती है।",
                    "मन की अस्थिरता से जल्दबाज़ी में खर्च हो सकता है।")},
    "Mars": {"en": ("energy, property and bold action",
                    "Courage and effort are rewarded, and property matters tend to go well.",
                    "Impatience and quarrels can cause losses or legal costs."),
             "hi": ("ऊर्जा, भूमि-संपत्ति और साहसिक कर्म",
                    "साहस और परिश्रम का फल मिलता है, और ज़मीन-संपत्ति के काम बनते हैं।",
                    "अधीरता और झगड़ों से नुकसान या कानूनी खर्च हो सकता है।")},
    "Mercury": {"en": ("trade, communication, accounts and learning",
                       "Trade, writing and well-documented deals go well.",
                       "Careless calculations or unclear contracts can cause losses."),
                "hi": ("व्यापार, संवाद, हिसाब-किताब और विद्या",
                       "व्यापार, लेखन और लिखित सौदे अच्छे चलते हैं।",
                       "लापरवाह हिसाब या अस्पष्ट अनुबंध से नुकसान हो सकता है।")},
    "Jupiter": {"en": ("wisdom, fortune, teachers and long-term growth",
                       "Growth, good advice and help from elders come easily.",
                       "Over-optimism or overspending can waste the gains."),
                "hi": ("ज्ञान, भाग्य, गुरु और दीर्घकालिक वृद्धि",
                       "वृद्धि, अच्छी सलाह और बड़ों की सहायता सहज मिलती है।",
                       "अति-आशावाद या अधिक खर्च से लाभ बर्बाद हो सकता है।")},
    "Venus": {"en": ("comfort, luxury, partnerships and the arts",
                     "Pleasant income and gains come through partnerships and the arts.",
                     "Indulgence and spending on pleasures can drain money."),
              "hi": ("सुख-सुविधा, साझेदारी और कला",
                     "साझेदारी और कला से सुखद आय और लाभ मिलते हैं।",
                     "भोग-विलास पर खर्च से धन घटता है।")},
    "Saturn": {"en": ("steady work, discipline and slow but lasting gains",
                      "Patient, disciplined work brings lasting results.",
                      "Delays, extra burdens and a slow recovery of money are likely."),
               "hi": ("नियमित कर्म, अनुशासन और धीमे पर स्थायी लाभ",
                      "धैर्य और अनुशासन से किया गया काम स्थायी फल देता है।",
                      "देरी, अतिरिक्त बोझ और धन की धीमी वापसी की संभावना रहती है।")},
    "Rahu": {"en": ("sudden change, unconventional gains and worldly desire",
                    "Sudden gains can come from new or distant sources.",
                    "It pulls toward shortcuts and speculation, so the risk is higher."),
             "hi": ("अचानक बदलाव, असामान्य लाभ और सांसारिक इच्छा",
                    "नए या दूर के स्रोतों से अचानक लाभ आ सकता है।",
                    "यह शॉर्टकट और सट्टे की ओर खींचता है, इसलिए जोखिम अधिक है।")},
    "Ketu": {"en": ("detachment, past effects and sudden losses",
                    "It helps you let go of what is not working.",
                    "Unexpected expenses or sudden losses are possible."),
             "hi": ("वैराग्य, पूर्व कर्मों का फल और अचानक हानि",
                    "जो काम नहीं चल रहा, उसे छोड़ने में मदद करता है।",
                    "अप्रत्याशित खर्च या अचानक हानि संभव है।")},
}

ANTAR_PLAIN = {
    "Sun": ("time away from home, worry, and a risk of losing savings through carelessness",
            "घर से दूरी, चिंता और लापरवाही से बचत खोने का खतरा"),
    "Moon": ("comfort and steady material gains, with wins over rivals",
             "सुख-सुविधा और स्थिर भौतिक लाभ, प्रतिस्पर्धियों पर जीत"),
    "Mars": ("friction with authority, a risk of theft or accidents, and a harder run of effort",
             "अधिकारियों से टकराव, चोरी या दुर्घटना का खतरा और कठिन परिश्रम"),
    "Mercury": ("comfort, gains in money and valuables, and more interest in reflection",
                "सुख, धन और मूल्यवान वस्तुओं में लाभ, चिंतन में रुचि"),
    "Jupiter": ("rising standing, steady growth in wealth, and good health",
                "बढ़ती प्रतिष्ठा, धन में स्थिर वृद्धि और अच्छा स्वास्थ्य"),
    "Venus": ("gains in property, comfort and status, and growing family wealth",
              "भूमि-संपत्ति, सुख और प्रतिष्ठा में लाभ, परिवार के धन में वृद्धि"),
    "Saturn": ("setbacks at work, financial loss, and friction with friends and family",
               "काम में रुकावट, आर्थिक हानि और मित्रों-परिवार से खटास"),
    "Rahu": ("confusion and poor judgement, so money decisions need slowing down",
             "भ्रम और कमज़ोर निर्णय, इसलिए धन के फैसले धीमे और जाँचकर लें"),
    "Ketu": ("money losses or unexpected expenses, and a need to let go of what is not working",
             "धन की हानि या अप्रत्याशित खर्च, और जो नहीं चल रहा उसे छोड़ने की ज़रूरत"),
}
ANTAR_SUPPORTIVE = ("Jupiter", "Venus", "Mercury", "Moon")

LEVEL_PLAIN = {
    "strong": ("This house is well supported: money here tends to build up with steady effort.",
               "यह भाव अच्छी तरह सहारा पाता है: स्थिर प्रयास से यहाँ धन बढ़ता है।"),
    "fair": ("This house is mildly supported: results are fair and depend on your effort.",
             "यह भाव हल्का सहारा पाता है: फल ठीक-ठाक हैं और आपके प्रयास पर निर्भर हैं।"),
    "neutral": ("This house is neutral: results depend on timing and your own choices.",
                "यह भाव सम है: फल समय और आपके निर्णयों पर निर्भर हैं।"),
    "pressed": ("This house is under some pressure: money can come slowly or leak out, so watch spending here.",
                "इस भाव पर कुछ दबाव है: धन धीरे आ सकता है या निकल सकता है, इसलिए खर्च पर नज़र रखें।"),
    "heavy": ("This house is under clear pressure: be careful with new commitments here until things improve.",
              "इस भाव पर स्पष्ट दबाव है: स्थिति सुधरने तक इस क्षेत्र में नई प्रतिबद्धताओं से सावधान रहें।"),
}

VERDICT_PLAIN = {
    "supportive": ("a supportive picture: money tends to grow with steady effort",
                   "अनुकूल स्थिति: स्थिर प्रयास से धन बढ़ने की संभावना है"),
    "mixed": ("a mixed picture: money comes, but it takes effort and some of it can leak away",
              "मिश्रित स्थिति: धन आता है, पर प्रयास चाहिए और कुछ धन निकल भी सकता है"),
    "strained": ("a strained picture: money tends to come slowly, so spending and risk need care",
                 "दबाव वाली स्थिति: धन धीरे आता है, इसलिए खर्च और जोखिम पर ध्यान ज़रूरी है"),
}

ACTIONS = {
    "supportive": (
        ("Use this phase to build savings and a steady income base. Small, regular investments tend to "
         "work better than large one-time bets.",
         "इस समय बचत और स्थिर आय का आधार बनाएँ। छोटे, नियमित निवेश अक्सर बड़े एक-बारगी दांव से बेहतर रहते हैं।"),
        ("Write down your income and expenses every month, so the gains are not lost.",
         "हर महीने आय और खर्च लिखें, ताकि लाभ व्यर्थ न जाए।")),
    "mixed": (
        ("Keep earning steadily, but review your spending every month. Avoid large new loans or partnerships "
         "without written agreements.",
         "स्थिर कमाई जारी रखें, पर हर महीने खर्च की समीक्षा करें। लिखित समझौते के बिना बड़े नए कर्ज़ या साझेदारी से बचें।"),
        ("Review investments twice a year rather than reacting to short-term moves.",
         "छोटे उतार-चढ़ाव पर तुरंत प्रतिक्रिया देने के बजाय निवेश की समीक्षा साल में दो बार करें।")),
    "strained": (
        ("For now, avoid large speculative bets, new debt and co-signing loans for others.",
         "अभी बड़े सट्टा-दांव, नए कर्ज़ और दूसरों के कर्ज़ की ज़मानत से बचें।"),
        ("Protect what you have: keep an emergency fund and insurance up to date, and focus on skills "
         "that bring steady income.",
         "जो है उसे सँभालें: आपातकालीन निधि और बीमा अद्यतन रखें, और स्थिर आय देने वाले कौशल पर ध्यान दें।")),
}

DISCLAIMER = ("These are general points drawn from the rules applied to your chart. They are not financial advice; "
              "please speak to a qualified adviser before any large decision.")
DISCLAIMER_HI = ("ये आपकी कुंडली के नियमों से निकले सामान्य संकेत हैं। ये वित्तीय सलाह नहीं हैं; "
                 "किसी बड़े फैसले से पहले किसी योग्य सलाहकार से बात करें।")


def _lang(hi: bool) -> str:
    return "hi" if hi else "en"


def _kind(name: str, hi: bool) -> str:
    if name in wiki.BENEFIC:
        return "सहायक ग्रह" if hi else "a helpful planet"
    if name in wiki.MALEFIC:
        return "कठिन ग्रह" if hi else "a demanding planet"
    return "तटस्थ ग्रह" if hi else "a neutral planet"


def _dignity(planets: dict, name: str, hi: bool) -> tuple[str, bool | None]:
    state = ((planets.get(name) or {}).get("dignity") or {}).get("state")
    if state not in DIGNITY_PLAIN:
        return "", None
    en, hi_txt, fav = DIGNITY_PLAIN[state]
    return (hi_txt if hi else en), fav


def _avastha(planets: dict, name: str, hi: bool) -> str:
    state = ((planets.get(name) or {}).get("avastha") or {}).get("state")
    if state not in AVASTHA_PLAIN:
        return ""
    return AVASTHA_PLAIN[state][1 if hi else 0]


def _level_key(points: int) -> str:
    if points >= 2:
        return "strong"
    if points == 1:
        return "fair"
    if points == 0:
        return "neutral"
    if points == -1:
        return "pressed"
    return "heavy"


HOUSE_ICON = {2: "coin", 5: "trend", 9: "star", 10: "briefcase", 11: "gem"}
PLANET_ICON = {"Sun": "sun", "Moon": "moon"}
HOUSES_INTRO = {
    "en": ("Each card is one part of your money life. The score shows how it is doing: +1 or more is "
           "helpful, -1 or less is under pressure, and 0 is neutral."),
    "hi": ("हर कार्ड आपके धन-जीवन का एक हिस्सा है। अंक बताता है कि वह कैसा है: +1 या अधिक सहायक, "
           "-1 या कम दबाव में, 0 सम।"),
}
WINDOW_VERDICT = {"supportive": ("supportive", "अनुकूल"), "demanding": ("demanding", "कठिन")}


def houses_intro(hi: bool) -> str:
    return HOUSES_INTRO[_lang(hi)]


def _house_classical(lagna_sign: str, places: dict, h: int, hi: bool) -> list[str]:
    notes = []
    for name, p in places.items():
        if p["house"] != h or name not in rt.PLANET_ORDER:
            continue
        e = wiki.placement(lagna_sign, name, h)
        if e is None:
            continue
        if hi:
            notes.append(f"शास्त्रीय पाठ, {rt._p(name, True)}: {e.text} *({e.source})*")
        else:
            notes.append(f"Classical note on {name}: {e.text} *({e.source})*")
    return notes


def house_cards(lagna_sign: str, houses_rows: list[list[str]], places: dict[str, dict],
                planets: dict, wr: dict, hi: bool) -> list[dict]:
    """One card per money house: meaning, lord, occupants, score, watch point and cited notes."""
    rows = {str(r[0]).strip(): r for r in houses_rows}
    cards = []
    for hs in wr["houses"]:
        h, lord, pts = hs["house"], hs["lord"], hs["points"]
        row = rows.get(str(h))
        if row is None:
            continue
        name, meaning, tip = HOUSE_PLAIN[h][_lang(hi)]
        sign, occ = row[1], str(row[4])
        lord_place = places.get(lord) if lord else None
        phrase, _ = _dignity(planets, lord, hi) if lord else ("", None)
        occupants = [o.strip() for o in occ.split(",")
                     if o.strip() and o.strip() not in ("—",) and o.strip() in rt.PLANET_ORDER]
        level = LEVEL_PLAIN[_level_key(pts)][1 if hi else 0]
        if hi:
            lord_txt = (f"इस भाव के स्वामी {rt._p(lord, True)} हैं, जो {rt._s(lord_place['sign'], True)} में "
                        f"{rt._ORD_HI[lord_place['house']]} भाव में स्थित हैं" + (f", {phrase}" if phrase else "")
                        + "।") if lord_place else (f"इस भाव के स्वामी {rt._p(lord, True)} हैं।" if lord else "")
            occ_txt = ("यहाँ स्थित ग्रह: " + ", ".join(f"{rt._p(o, True)} ({_kind(o, True)})" for o in occupants)
                       + "।") if occupants else "यहाँ कोई ग्रह स्थित नहीं है।"
            kicker = f"{rt._ORD_HI[h]} भाव · {rt._s(sign, True)}"
            score = f"{pts:+d}"
            watch = f"संकेत: {tip}।"
        else:
            lord_txt = (f"The ruler of this house is {lord}, placed in {lord_place['sign']} in the "
                        f"{rt._ORD_EN[lord_place['house']]} house" + (f", {phrase}" if phrase else "") + ".") \
                if lord_place else (f"The ruler of this house is {lord}." if lord else "")
            occ_txt = ("Sitting here: " + ", ".join(f"{o} ({_kind(o, False)})" for o in occupants) + ".") \
                if occupants else "No planet sits here."
            kicker = f"{rt._ORD_EN[h].capitalize()} house · {sign}"
            score = f"{pts:+d}"
            watch = f"Watch point: {tip}."
        cards.append({
            "kicker": kicker, "title": name, "icon": HOUSE_ICON.get(h, "star"), "score": score,
            "body": f"{meaning} {lord_txt} {occ_txt} {level}", "watch": watch,
            "classical": _house_classical(lagna_sign, places, h, hi),
        })
    return cards


def planet_cards(key_list: list[str], why: dict[str, str], places: dict[str, dict],
                 planets: dict, hi: bool) -> list[dict]:
    """One card per money planet: its role, its condition, the result and why it matters here."""
    cards = []
    for name in key_list:
        pl = places.get(name)
        if pl is None or name not in PLANET_MONEY:
            continue
        role, good, tough = PLANET_MONEY[name][_lang(hi)]
        phrase, fav = _dignity(planets, name, hi)
        avas = _avastha(planets, name, hi)
        retro = pl.get("retro")
        if hi:
            cond = (f"आपकी कुंडली में इसकी स्थिति: {phrase}" + (f"; {avas}" if avas else "") + "। ") if phrase else ""
            res = good if fav else tough if fav is False else "इसके फल स्थिर हैं और समय पर निर्भर हैं।"
            why_txt = f"यह आपके लिए क्यों मायने रखता है: {why[name]}।" if why.get(name) else ""
            body = f"यह {role} का कारक है। {cond}{res} {why_txt}".strip()
            kicker = f"{rt._s(pl['sign'], True)} · {rt._ORD_HI[pl['house']]} भाव" + (" · वक्री" if retro else "")
            title = rt._p(name, True)
            classical = []
        else:
            cond = (f"Its condition in your chart: {phrase}" + (f", {avas}" if avas else "") + ". ") if phrase else ""
            res = good if fav else tough if fav is False else "Its results are steady and depend on the period it runs in."
            why_txt = f"Why it matters here: {why[name]}." if why.get(name) else ""
            body = f"It governs {role}. {cond}{res} {why_txt}".strip()
            kicker = f"{pl['sign']} · {rt._ORD_EN[pl['house']]} house" + (" · retrograde" if retro else "")
            title = name
            note = ((planets.get(name) or {}).get("dignity") or {}).get("note")
            classical = [f"Classical note: {rt._sentence(note)}"] if note else []
        cards.append({"kicker": kicker, "title": title,
                      "icon": PLANET_ICON.get(name, "shield" if name in wiki.MALEFIC else "star"),
                      "body": body, "classical": classical})
    return cards


def brief_md(wr: dict, places: dict[str, dict], planets: dict, maha: str | None, hi: bool) -> str:
    """The first paragraph a reader sees after the gauge: the score and what it means, in plain words."""
    band = wiki.band(wr["total"])
    verdict = VERDICT_PLAIN[band][1 if hi else 0]
    best = max(wr["houses"], key=lambda h: h["points"])
    worst = min(wr["houses"], key=lambda h: h["points"])
    if hi:
        parts = [f"आपका धन-स्कोर {wr['total']} है, यानी {verdict}।"]
        if best["points"] != worst["points"]:
            parts.append(f"सबसे मज़बूत भाव {rt._ORD_HI[best['house']]} ({HOUSE_PLAIN[best['house']]['hi'][0]}) है, "
                         f"इसलिए आमदनी का सबसे संभावित स्रोत वहीं से दिखता है। सबसे अधिक दबाव "
                         f"{rt._ORD_HI[worst['house']]} ({HOUSE_PLAIN[worst['house']]['hi'][0]}) भाव पर है: "
                         f"{HOUSE_PLAIN[worst['house']]['hi'][2]}।")
        else:
            parts.append("कोई एक भाव अलग से नहीं उभरता; सभी भाव लगभग एक-जैसे हैं।")
        if maha:
            parts.append(_maha_sentence(maha, planets, True))
    else:
        parts = [f"Your wealth score is {wr['total']}, which is {verdict}."]
        if best["points"] != worst["points"]:
            parts.append(f"Your strongest money house is the {rt._ORD_EN[best['house']]} "
                         f"({HOUSE_PLAIN[best['house']]['en'][0].lower()}), so that is where your money is most "
                         f"likely to come from. The house under most pressure is the {rt._ORD_EN[worst['house']]} "
                         f"({HOUSE_PLAIN[worst['house']]['en'][0].lower()}): {HOUSE_PLAIN[worst['house']]['en'][2]}.")
        else:
            parts.append("No single money house stands out; they are all roughly alike.")
        if maha:
            parts.append(_maha_sentence(maha, planets, False))
    return " ".join(parts)


def _maha_sentence(maha: str, planets: dict, hi: bool) -> str:
    role, good, tough = PLANET_MONEY.get(maha, {"en": ("", "", ""), "hi": ("", "", "")})[_lang(hi)]
    fav = _dignity(planets, maha, hi)[1]
    res = good if fav else tough if fav is False else ""
    if hi:
        return f"आपकी चल रही मुख्य दशा {rt._p(maha, True)} की है, जो {role} का कारक है। {res}".strip()
    return f"Your current major period is {maha}, which governs {role}. {res}".strip()


def actions_md(wr: dict, hi: bool) -> str:
    """A short plan: what the verdict suggests, and one point for the weakest money house."""
    band = wiki.band(wr["total"])
    lines = [f"* {text[1 if hi else 0]}" for text in ACTIONS[band]]
    worst = min(wr["houses"], key=lambda h: h["points"])
    if worst["points"] < 0:
        h = worst["house"]
        tip = HOUSE_PLAIN[h][_lang(hi)][2]
        if hi:
            lines.append(f"* {rt._ORD_HI[h]} भाव पर सबसे अधिक दबाव है: {tip}।")
        else:
            lines.append(f"* Your {rt._ORD_EN[h]} house needs the most care: {tip}.")
    lines.append(f"\n*{DISCLAIMER_HI if hi else DISCLAIMER}*")
    return "\n".join(lines)


def running_md(maha: str | None, planets: dict, hi: bool) -> str | None:
    if not maha:
        return None
    return _maha_sentence(maha, planets, hi)


def window_rows(periods, when: dt.datetime, key_planets: dict[str, str], hi: bool) -> list[dict]:
    """One row per sub-period: its name, dates, a verdict word for money and the plain meaning."""
    rows = []
    for m, a, start, end in periods:
        now = start <= when.replace(tzinfo=start.tzinfo) <= end
        supportive = a in ANTAR_SUPPORTIVE
        word = WINDOW_VERDICT["supportive" if supportive else "demanding"][1 if hi else 0]
        if hi:
            name = f"{rt._p(m, True)} – {rt._p(a, True)}" + (" · चल रही" if now else "")
            tone = "धन के लिए अनुकूल" if supportive else "धन के लिए कठिन"
            text = f"यह अवधि {tone} है। सरल भाषा में: {ANTAR_PLAIN[a][1]}।"
            if a in key_planets:
                text += f" इस अवधि में यह विषय सक्रिय होता है ({rt._p(a, True)}: {key_planets[a]})।"
        else:
            name = f"{m} – {a}" + (" · running now" if now else "")
            tone = "supportive for money" if supportive else "demanding for money"
            text = f"This sub-period is {tone}. In plain words: {ANTAR_PLAIN[a][0]}."
            if a in key_planets:
                text += f" This period switches the topic on ({a}: {key_planets[a]})."
        rows.append({"name": name, "from": rt.month_year(start, hi), "to": rt.month_year(end, hi),
                     "verdict": word, "text": text})
    return rows
