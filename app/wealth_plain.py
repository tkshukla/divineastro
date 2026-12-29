"""Plain-language report text for the career, marriage and wealth reports.

Every sentence is built from facts the rule engine already has (house lords,
where they sit, dignity, life stage, the running dasha). The classical notes
stay in the report as cited quotations underneath; these functions write the
sentences a reader meets first, in everyday words. Each topic has its own
wording: the houses it reads, what each planet does for it, and what each
sub-period means for it.
"""

from __future__ import annotations

import datetime as dt

from . import report_text as rt
from . import wiki

_WEALTH = {
    "score": ("wealth score", "धन-स्कोर"),
    "intro": ("Each card is one part of your money life. The score shows how it is doing: +1 or more is "
              "helpful, -1 or less is under pressure, and 0 is neutral.",
              "हर कार्ड आपके धन-जीवन का एक हिस्सा है। अंक बताता है कि वह कैसा है: +1 या अधिक सहायक, "
              "-1 या कम दबाव में, 0 सम।"),
    "lead": "Your strongest money house is the",
    "best_tail": ("so that is where your money is most likely to come from",
                  "इसलिए आमदनी का सबसे संभावित स्रोत वहीं से दिखता है"),
    "stand_out": ("No single money house stands out; they are all roughly alike.",
                  "कोई एक भाव अलग से नहीं उभरता; सभी भाव लगभग एक-जैसे हैं।"),
    "tone": {"supportive": ("supportive for money", "धन के लिए अनुकूल"),
             "demanding": ("demanding for money", "धन के लिए कठिन")},
    "period_key": ("Each period is a major period (mahadasha) with one of its sub-periods (antardasha) "
                   "inside it. Verdict: supportive means the sub-period favours money; demanding means it "
                   "asks for care.",
                   "हर अवधि एक महादशा है, जिसके भीतर उसकी एक अंतर्दशा चलती है। स्थिति: अनुकूल का अर्थ है "
                   "कि वह अवधि धन के लिए साथ देती है; कठिन का अर्थ है कि उसमें सावधानी चाहिए।"),
    "disclaimer": ("These are general points drawn from the rules applied to your chart. They are not financial "
                   "advice; please speak to a qualified adviser before any large decision.",
                   "ये आपकी कुंडली के नियमों से निकले सामान्य संकेत हैं। ये वित्तीय सलाह नहीं हैं; "
                   "किसी बड़े फैसले से पहले किसी योग्य सलाहकार से बात करें।"),
    "houses": {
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
    },
    "planets": {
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
    },
    "antar": {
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
    },
    "verdict": {
        "supportive": ("a supportive picture: money tends to grow with steady effort",
                       "अनुकूल स्थिति: स्थिर प्रयास से धन बढ़ने की संभावना है"),
        "mixed": ("a mixed picture: money comes, but it takes effort and some of it can leak away",
                  "मिश्रित स्थिति: धन आता है, पर प्रयास चाहिए और कुछ धन निकल भी सकता है"),
        "strained": ("a strained picture: money tends to come slowly, so spending and risk need care",
                     "दबाव वाली स्थिति: धन धीरे आता है, इसलिए खर्च और जोखिम पर ध्यान ज़रूरी है"),
    },
    "actions": {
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
    },
}

_CAREER = {
    "score": ("career score", "करियर-स्कोर"),
    "intro": ("Each card is one part of your career life. The score shows how it is doing: +1 or more is "
              "helpful, -1 or less is under pressure, and 0 is neutral.",
              "हर कार्ड आपके करियर-जीवन का एक हिस्सा है। अंक बताता है कि वह कैसा है: +1 या अधिक सहायक, "
              "-1 या कम दबाव में, 0 सम।"),
    "lead": "Your strongest career house is the",
    "best_tail": ("so that is where your work is most likely to bring results",
                  "इसलिए काम में फल सबसे अधिक वहीं से मिलने की संभावना दिखती है"),
    "stand_out": ("No single career house stands out; they are all roughly alike.",
                  "कोई एक भाव अलग से नहीं उभरता; सभी भाव लगभग एक-जैसे हैं।"),
    "tone": {"supportive": ("supportive for work and career", "करियर के लिए अनुकूल"),
             "demanding": ("demanding for work and career", "करियर के लिए कठिन")},
    "period_key": ("Each period is a major period (mahadasha) with one of its sub-periods (antardasha) "
                   "inside it. Verdict: supportive means the sub-period favours work and career; demanding "
                   "means it asks for care.",
                   "हर अवधि एक महादशा है, जिसके भीतर उसकी एक अंतर्दशा चलती है। स्थिति: अनुकूल का अर्थ है "
                   "कि वह अवधि करियर के लिए साथ देती है; कठिन का अर्थ है कि उसमें सावधानी चाहिए।"),
    "disclaimer": ("These are general points drawn from the rules applied to your chart. They are not career "
                   "counselling; weigh them with your own judgement and the advice of people who know your field.",
                   "ये आपकी कुंडली के नियमों से निकले सामान्य संकेत हैं। ये करियर-परामर्श नहीं हैं; इन्हें अपनी "
                   "समझ और अपने क्षेत्र के जानकारों की सलाह के साथ तौलें।"),
    "houses": {
        2: {"en": ("Speech, family support and earning power",
                   "It covers how you present yourself and speak at work, the support of family, and your earning capacity.",
                   "work on clear communication and keep your commitments"),
            "hi": ("वाणी, कुटुंब का सहारा और अर्जन-क्षमता",
                   "इसमें काम में आपका बोलना और प्रस्तुति, परिवार का सहारा और आपकी कमाने की क्षमता आती है।",
                   "स्पष्ट संवाद पर काम करें और दिए वचन निभाएँ")},
        10: {"en": ("Career and profession",
                    "It covers your work, your profession, your standing in society and how your effort is recognised.",
                    "keep building skills and a reputation for steady work"),
             "hi": ("कर्म और पेशा",
                    "इसमें आपका काम, पेशा, समाज में आपका स्थान और आपके प्रयास की पहचान आती है।",
                    "स्थिर काम के लिए अपना कौशल और साख बढ़ाते रहें")},
        11: {"en": ("Gains and results",
                    "It covers the rewards of your work, promotions, income from your profession and the goals you reach.",
                    "set clear targets and follow up on what you are owed"),
             "hi": ("लाभ और फल",
                    "इसमें काम के फल, पदोन्नति, पेशे से आय और पूरे हुए लक्ष्य आते हैं।",
                    "स्पष्ट लक्ष्य रखें और जो फल मिलना है उसका पीछा करें")},
    },
    "planets": {
        "Sun": {"en": ("authority, leadership and recognition at work",
                       "Senior people notice you, and leadership roles come your way.",
                       "Pride or clashes with a boss can stall your progress."),
                "hi": ("सत्ता, नेतृत्व और काम में मान-सम्मान",
                       "वरिष्ठ लोग आपको देखते हैं, और नेतृत्व की भूमिकाएँ आपके पास आती हैं।",
                       "अहंकार या बॉस से टकराव आपकी प्रगति रोक सकता है।")},
        "Moon": {"en": ("the public, service and the mind at work",
                        "Work that serves people, and public-facing roles, suit you well.",
                        "Mood swings can make your work unsteady."),
                 "hi": ("जनसेवा, सार्वजनिक काम और मन",
                        "लोगों की सेवा वाला काम और जनता से जुड़ी भूमिकाएँ आपके अनुकूल हैं।",
                        "मन की अस्थिरता से आपका काम डगमगा सकता है।")},
        "Mars": {"en": ("drive, competition and technical or physical effort",
                        "Energy and courage win contests and get things built.",
                        "Impatience and quarrels with colleagues can cost you."),
                 "hi": ("ऊर्जा, प्रतिस्पर्धा और तकनीकी या शारीरिक परिश्रम",
                        "ऊर्जा और साहस प्रतियोगिताएँ जीतते हैं और काम पूरा कराते हैं।",
                        "अधीरता और सहकर्मियों से झगड़े आपको नुकसान पहुँचा सकते हैं।")},
        "Mercury": {"en": ("skills, trade, writing and communication",
                           "Clear communication, writing and trade skills are rewarded.",
                           "Careless work or unclear agreements can hurt your reputation."),
                    "hi": ("कौशल, व्यापार, लेखन और संवाद",
                           "स्पष्ट संवाद, लेखन और व्यापारिक कौशल का फल मिलता है।",
                           "लापरवाह काम या अस्पष्ट समझौते से साख को नुकसान हो सकता है।")},
        "Jupiter": {"en": ("teaching, advice, growth and good judgement",
                           "Mentors and teachers help you grow, and advisory work suits you.",
                           "Over-promising or taking on too much can waste the gains."),
                    "hi": ("शिक्षण, सलाह, वृद्धि और अच्छा विवेक",
                           "गुरु और मार्गदर्शक आपकी वृद्धि में सहायक होते हैं, और सलाह वाला काम आपके अनुकूल है।",
                           "अधिक वादे या अधिक ज़िम्मेदारी लेने से लाभ बर्बाद हो सकता है।")},
        "Venus": {"en": ("arts, design, partnerships and the comforts of work",
                         "Creative and client-facing work brings pleasant rewards.",
                         "Distraction by pleasures can slow your career."),
                  "hi": ("कला, डिज़ाइन, साझेदारी और काम की सुविधाएँ",
                         "रचनात्मक और ग्राहकों से जुड़ा काम सुखद फल देता है।",
                         "सुख-विलास में ध्यान बँटने से करियर धीमा हो सकता है।")},
        "Saturn": {"en": ("steady, disciplined work and long service",
                          "Patient, disciplined work builds a lasting career.",
                          "Delays, heavy workloads and slow promotions are likely."),
                   "hi": ("नियमित, अनुशासित काम और लंबी सेवा",
                          "धैर्य और अनुशासन से किया गया काम स्थायी करियर बनाता है।",
                          "देरी, भारी काम और धीमी पदोन्नति की संभावना है।")},
        "Rahu": {"en": ("unconventional paths, technology and ambition",
                        "Unusual or new fields can open sudden chances.",
                        "Restlessness and shortcuts can put your career at risk."),
                 "hi": ("असामान्य राहें, तकनीक और महत्वाकांक्षा",
                        "असामान्य या नए क्षेत्र अचानक अवसर खोल सकते हैं।",
                        "बेचैनी और शॉर्टकट से करियर जोखिम में पड़ सकता है।")},
        "Ketu": {"en": ("detachment, research and specialised skill",
                        "Deep specialist skill and research work suit you.",
                        "Unexpected changes or a loss of direction can unsettle work."),
                 "hi": ("वैराग्य, शोध और विशेष कौशल",
                        "गहरा विशेषज्ञ कौशल और शोध का काम आपके अनुकूल है।",
                        "अप्रत्याशित बदलाव या दिशा खोने से काम अस्थिर हो सकता है।")},
    },
    "antar": {
        "Sun": ("more visibility and dealings with authority, but a risk of clashes with superiors",
                "अधिकारियों से अधिक संपर्क और दृश्यता, पर वरिष्ठों से टकराव का खतरा"),
        "Moon": ("public-facing work and a settled routine, with support from colleagues",
                 "जनसंपर्क वाला काम और स्थिर दिनचर्या, सहकर्मियों का सहारा"),
        "Mars": ("a push for results and new projects, and a risk of conflicts at work",
                 "परिणामों के लिए ज़ोर और नई परियोजनाएँ, पर कार्यस्थल पर विवाद का खतरा"),
        "Mercury": ("good for skills, documentation and new learning; proposals and deals go well",
                    "कौशल, दस्तावेज़ और नई पढ़ाई के लिए अच्छा; प्रस्ताव और सौदे ठीक चलते हैं"),
        "Jupiter": ("promotion, respect and recognition for your work, with more responsibility",
                    "पदोन्नति, सम्मान और काम की पहचान, जिम्मेदारी में वृद्धि"),
        "Venus": ("pleasant work, creative projects and good relations with clients or colleagues",
                  "सुखद काम, रचनात्मक परियोजनाएँ और ग्राहकों-सहकर्मियों से अच्छे संबंध"),
        "Saturn": ("a heavy workload, slow progress and friction with bosses or juniors",
                   "भारी काम, धीमी प्रगति और वरिष्ठों या अधीनस्थों से खटास"),
        "Rahu": ("sudden job changes or new fields, but weak judgement, so decisions need slowing down",
                 "नौकरी में अचानक बदलाव या नए क्षेत्र, पर निर्णय कमज़ोर हो सकते हैं, इसलिए धीमे चलें"),
        "Ketu": ("a break from old work, a sense of detachment, and a need to let go of what is not working",
                 "पुराने काम से अलगाव, उदासीनता और जो नहीं चल रहा उसे छोड़ने की ज़रूरत"),
    },
    "verdict": {
        "supportive": ("a supportive picture: your work tends to be recognised and to grow with steady effort",
                       "अनुकूल स्थिति: स्थिर प्रयास से आपके काम को पहचान और वृद्धि मिलने की संभावना है"),
        "mixed": ("a mixed picture: progress comes, but it takes effort and some setbacks along the way",
                  "मिश्रित स्थिति: प्रगति होती है, पर प्रयास चाहिए और बीच में कुछ रुकावटें भी आ सकती हैं"),
        "strained": ("a strained picture: progress tends to come slowly, so take care with new commitments at work",
                     "दबाव वाली स्थिति: प्रगति धीरे आती है, इसलिए नई जिम्मेदारियाँ सोच-समझकर लें"),
    },
    "actions": {
        "supportive": (
            ("Use this phase to take on visible work, ask for responsibility and build your skills. Steady "
             "effort tends to be noticed now.",
             "इस समय दृश्य काम लें, जिम्मेदारी माँगें और कौशल बढ़ाएँ। स्थिर प्रयास अभी ध्यान में आता है।"),
            ("Keep a record of your achievements, so they are easy to show at review time.",
             "अपनी उपलब्धियों का रिकॉर्ड रखें, ताकि मूल्यांकन के समय उन्हें दिखाना आसान हो।")),
        "mixed": (
            ("Keep working steadily, but take on only what you can finish well. Review your goals every quarter.",
             "स्थिर काम जारी रखें, पर उतना ही लें जितना अच्छे से पूरा कर सकें। हर तिमाही लक्ष्यों की समीक्षा करें।"),
            ("Before switching jobs or starting a venture, talk it through with mentors and get the terms in writing.",
             "नौकरी बदलने या नया काम शुरू करने से पहले मार्गदर्शकों से बात करें और शर्तें लिखित में लें।")),
        "strained": (
            ("For now, avoid risky career moves, such as leaving a stable job or starting a venture without savings.",
             "अभी जोखिम भरे कदम, जैसे स्थिर नौकरी छोड़ना या बचत के बिना नया काम शुरू करना, टालें।"),
            ("Focus on the skills that make you hard to replace, and keep your work quality high in difficult months.",
             "ऐसे कौशल पर ध्यान दें जिनसे आपकी जगह लेना कठिन हो, और कठिन महीनों में काम की गुणवत्ता ऊँची रखें।")),
    },
}

_MARRIAGE = {
    "score": ("marriage score", "विवाह-स्कोर"),
    "intro": ("Each card is one part of your marriage and partnership picture. The score shows how it is doing: "
              "+1 or more is helpful, -1 or less is under pressure, and 0 is neutral.",
              "हर कार्ड आपके विवाह और साझेदारी का एक हिस्सा है। अंक बताता है कि वह कैसा है: +1 या अधिक सहायक, "
              "-1 या कम दबाव में, 0 सम।"),
    "lead": "Your strongest house for marriage is the",
    "best_tail": ("so that is where the picture for the relationship looks brightest",
                  "इसलिए संबंध की दिशा में शुभ संकेत वहीं सबसे स्पष्ट दिखते हैं"),
    "stand_out": ("No single house for marriage stands out; they are all roughly alike.",
                  "कोई एक भाव अलग से नहीं उभरता; सभी भाव लगभग एक-जैसे हैं।"),
    "tone": {"supportive": ("supportive for relationships and marriage", "विवाह और संबंधों के लिए अनुकूल"),
             "demanding": ("demanding for relationships and marriage", "विवाह और संबंधों के लिए कठिन")},
    "period_key": ("Each period is a major period (mahadasha) with one of its sub-periods (antardasha) "
                   "inside it. Verdict: supportive means the sub-period favours relationships and marriage; "
                   "demanding means it asks for care.",
                   "हर अवधि एक महादशा है, जिसके भीतर उसकी एक अंतर्दशा चलती है। स्थिति: अनुकूल का अर्थ है "
                   "कि वह अवधि विवाह और संबंधों के लिए साथ देती है; कठिन का अर्थ है कि उसमें सावधानी चाहिए।"),
    "disclaimer": ("These are general points drawn from the rules applied to your chart. They are not a substitute "
                   "for your own judgement or for personal counselling; decisions about marriage and relationships "
                   "are yours to make.",
                   "ये आपकी कुंडली के नियमों से निकले सामान्य संकेत हैं। ये आपकी अपनी समझ या व्यक्तिगत परामर्श का "
                   "विकल्प नहीं हैं; विवाह और संबंधों के फैसले आपके अपने हैं।"),
    "houses": {
        2: {"en": ("Family and household",
                   "It covers the family you build, the home and the speech within it, and the support of relatives.",
                   "keep family and in-law relations patient and respectful"),
            "hi": ("कुटुंब और गृहस्थी",
                   "इसमें आपका बनाया परिवार, घर और उसके भीतर की वाणी, तथा रिश्तेदारों का सहारा आता है।",
                   "परिवार और ससुराल के संबंधों में धैर्य और सम्मान बनाए रखें")},
        7: {"en": ("Marriage and partnership",
                   "It covers your spouse, marriage and close partnerships, and how you relate to a partner in daily life.",
                   "invest time in the relationship and talk openly about expectations"),
            "hi": ("विवाह और साझेदारी",
                   "इसमें जीवनसाथी, विवाह और निकट साझेदारी, तथा रोज़मर्रा में साथी से आपका संबंध आता है।",
                   "रिश्ते में समय दें और अपेक्षाओं पर खुलकर बात करें")},
        11: {"en": ("Fulfilment of desires",
                    "It covers the wishes a marriage and partnership bring, the friends and circle that support them, and the gains they bring.",
                    "let shared goals and friendships grow alongside the relationship"),
             "hi": ("इच्छापूर्ति",
                    "इसमें विवाह और साझेदारी से पूरी होने वाली इच्छाएँ, उन्हें सहारा देने वाले मित्र व परिवेश, और उनसे मिलने वाला लाभ आता है।",
                    "साझा लक्ष्य और मैत्री को संबंध के साथ बढ़ने दें")},
    },
    "planets": {
        "Sun": {"en": ("self-image, pride and the spouse's standing",
                       "Mutual respect and a sense of dignity strengthen the bond.",
                       "Ego and pride can strain the relationship."),
                "hi": ("आत्म-छवि, अभिमान और जीवनसाथी का मान",
                       "आपसी सम्मान और गरिमा का भाव संबंध को मज़बूत करता है।",
                       "अहंकार और अभिमान से संबंध में खिंचाव आ सकता है।")},
        "Moon": {"en": ("the heart, emotional bonding and family comfort",
                        "Warmth and emotional closeness come easily.",
                        "Moods and sensitivity can create misunderstandings."),
                 "hi": ("मन, भावनात्मक जुड़ाव और पारिवारिक सुख",
                        "स्नेह और भावनात्मक निकटता सहज आती है।",
                        "मन के उतार-चढ़ाव से गलतफ़हमियाँ हो सकती हैं।")},
        "Mars": {"en": ("passion, desire and energy in a relationship",
                        "Passion and energy bring vitality to the bond.",
                        "Anger and quarrels can harm the relationship."),
                 "hi": ("उत्साह, इच्छा और संबंध की ऊर्जा",
                        "उत्साह और ऊर्जा संबंध में जीवंतता लाते हैं।",
                        "गुस्सा और झगड़े संबंध को नुकसान पहुँचा सकते हैं।")},
        "Mercury": {"en": ("conversation, understanding and friendly give-and-take",
                           "Good conversation and understanding keep the bond light.",
                           "Misunderstandings and unclear words can cause distance."),
                    "hi": ("संवाद, समझ और मैत्रीपूर्ण लेन-देन",
                           "अच्छा संवाद और समझ संबंध को हल्का रखते हैं।",
                           "गलतफ़हमी और अस्पष्ट बातें दूरी ला सकती हैं।")},
        "Jupiter": {"en": ("blessings, values, wisdom and a stable family life",
                           "Blessings, shared values and wise elders support the marriage.",
                           "Over-indulgence or too much advice from others can strain things."),
                    "hi": ("आशीर्वाद, मूल्य, ज्ञान और स्थिर पारिवारिक जीवन",
                           "आशीर्वाद, साझा मूल्य और बुज़ुर्गों की समझ विवाह को सहारा देते हैं।",
                           "अति-सुविधा या दूसरों की अधिक सलाह से खिंचाव आ सकता है।")},
        "Venus": {"en": ("love, romance, harmony and the pleasures of partnership",
                         "Love, harmony and affection grow naturally.",
                         "Indulgence and jealousy can disturb harmony."),
                  "hi": ("प्रेम, रोमांस, सामंजस्य और साझेदारी का सुख",
                         "प्रेम, सामंजस्य और स्नेह स्वाभाविक रूप से बढ़ते हैं।",
                         "भोग-विलास और ईर्ष्या सामंजस्य बिगाड़ सकते हैं।")},
        "Saturn": {"en": ("duty, commitment, endurance and delayed fulfilment",
                          "Patience and commitment make the bond strong over time.",
                          "Delay, duty and coldness can create distance."),
                   "hi": ("कर्तव्य, प्रतिबद्धता, धैर्य और विलंब से मिलने वाला सुख",
                          "धैर्य और प्रतिबद्धता समय के साथ संबंध को मज़बूत करते हैं।",
                          "विलंब, कर्तव्य का बोझ और ठंडापन दूरी ला सकते हैं।")},
        "Rahu": {"en": ("unconventional choices and strong, sudden attractions",
                        "Unusual connections can come into your life.",
                        "Impulsive choices or hidden secrets can disturb the bond."),
                 "hi": ("असामान्य चुनाव और अचानक तीव्र आकर्षण",
                        "असामान्य संबंध आपके जीवन में आ सकते हैं।",
                        "जल्दबाज़ी के फैसले या छिपी बातें संबंध को अस्थिर कर सकती हैं।")},
        "Ketu": {"en": ("detachment, a spiritual outlook and past connections",
                        "A calm, detached outlook keeps you from clinging.",
                        "Withdrawal or sudden separations are possible."),
                 "hi": ("वैराग्य, आध्यात्मिक दृष्टि और पूर्व संबंध",
                        "शांत और अनासक्त दृष्टि आपको चिपकने से बचाती है।",
                        "दूरी या अचानक अलगाव संभव है।")},
    },
    "antar": {
        "Sun": ("tension with a spouse or in-laws, and a need for patience at home",
                "जीवनसाथी या ससुराल से तनाव, घर में धैर्य की ज़रूरत"),
        "Moon": ("a warm, settled home life and closer emotional bonds",
                 "गर्म, स्थिर गृहस्थी और निकट भावनात्मक संबंध"),
        "Mars": ("quarrels and friction with a partner, though passion runs high",
                 "साथी से झगड़े और खटास, हालाँकि उत्साह अधिक"),
        "Mercury": ("good conversation, understanding and friendly give-and-take with a partner",
                    "अच्छा संवाद, समझ और साथी से मैत्रीपूर्ण लेन-देन"),
        "Jupiter": ("blessings, family celebrations and a sense of shared growth",
                    "आशीर्वाद, पारिवारिक उत्सव और साझा वृद्धि का भाव"),
        "Venus": ("romance, harmony and affection, with pleasant time together",
                  "प्रेम, सामंजस्य और स्नेह, साथ में सुखद समय"),
        "Saturn": ("duty, distance or delay in matters of the heart, and a need for patience",
                   "कर्तव्य, दूरी या विलंब, और धैर्य की ज़रूरत"),
        "Rahu": ("sudden changes or new attractions, but confusion, so take time before big decisions",
                 "अचानक बदलाव या नए आकर्षण, पर भ्रम, इसलिए बड़े फैसलों से पहले समय लें"),
        "Ketu": ("distance, withdrawal or a sense of letting go in relationships",
                 "संबंधों में दूरी, अलगाव का भाव या कुछ छोड़ने की ज़रूरत"),
    },
    "verdict": {
        "supportive": ("a supportive picture: the bond tends to grow warmer with patience and shared effort",
                       "अनुकूल स्थिति: धैर्य और साझा प्रयास से संबंध और गहरा होने की संभावना है"),
        "mixed": ("a mixed picture: the relationship has good and difficult phases, and both need attention",
                  "मिश्रित स्थिति: संबंध में अच्छे और कठिन दौर दोनों आ सकते हैं, दोनों पर ध्यान चाहिए"),
        "strained": ("a strained picture: the relationship may need extra patience and open talk right now",
                     "दबाव वाली स्थिति: इस समय संबंध को अतिरिक्त धैर्य और खुली बातचीत की ज़रूरत है"),
    },
    "actions": {
        "supportive": (
            ("Use this phase to talk openly about plans, goals and family expectations.",
             "इस समय योजनाओं, लक्ष्यों और परिवार की अपेक्षाओं पर खुलकर बात करें।"),
            ("Spend unhurried time together; small, regular gestures build trust.",
             "साथ में बिना जल्दी का समय बिताएँ; छोटे, नियमित प्रयास भरोसा बढ़ाते हैं।")),
        "mixed": (
            ("Keep communication calm, and settle disagreements before they grow.",
             "बातचीत शांत रखें, और मतभेद बढ़ने से पहले सुलझाएँ।"),
            ("If a major decision such as a wedding or a move is near, give it time and involve the people it affects.",
             "यदि विवाह या स्थानांतरण जैसा बड़ा फैसला सामने हो, तो उसे समय दें और प्रभावित लोगों को साथ लें।")),
        "strained": (
            ("For now, avoid rushing big decisions, such as an engagement, a separation or a major move, in anger or fear.",
             "अभी गुस्से या डर में आकर सगाई, अलगाव या बड़े स्थानांतरण जैसे फैसले जल्दी में न लें।"),
            ("If tensions persist, seek calm, neutral counsel from a trusted elder or a qualified counsellor.",
             "तनाव बना रहे तो किसी विश्वसनीय बड़े या योग्य परामर्शदाता से शांत, निष्पक्ष सलाह लें।")),
    },
}

TOPIC_PLAIN = {"wealth": _WEALTH, "career": _CAREER, "marriage": _MARRIAGE}

HOUSE_ICON = {2: "coin", 5: "trend", 9: "star", 10: "briefcase", 11: "gem"}
PLANET_ICON = {"Sun": "sun", "Moon": "moon"}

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

ANTAR_SUPPORTIVE = ("Jupiter", "Venus", "Mercury", "Moon")

LEVEL_PLAIN = {
    "strong": ("This house is well supported: results here tend to build with steady effort.",
               "यह भाव अच्छी तरह सहारा पाता है: स्थिर प्रयास से यहाँ फल बढ़ते हैं।"),
    "fair": ("This house is mildly supported: results are fair and depend on your effort.",
             "यह भाव हल्का सहारा पाता है: फल ठीक-ठाक हैं और आपके प्रयास पर निर्भर हैं।"),
    "neutral": ("This house is neutral: results depend on timing and your own choices.",
                "यह भाव सम है: फल समय और आपके निर्णयों पर निर्भर हैं।"),
    "pressed": ("This house is under some pressure: results here can come slowly, so take care before committing.",
                "इस भाव पर कुछ दबाव है: फल धीरे आ सकते हैं, इसलिए आगे बढ़ने से पहले सोच-समझकर कदम रखें।"),
    "heavy": ("This house is under clear pressure: be careful with new commitments here until things improve.",
              "इस भाव पर स्पष्ट दबाव है: स्थिति सुधरने तक इस क्षेत्र में नई प्रतिबद्धताओं से सावधान रहें।"),
}

WINDOW_VERDICT = {"supportive": ("supportive", "अनुकूल"), "demanding": ("demanding", "कठिन")}


def _lang(hi: bool) -> str:
    return "hi" if hi else "en"


def _t(topic: str) -> dict:
    return TOPIC_PLAIN[topic]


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


def houses_intro(hi: bool, topic: str = "wealth") -> str:
    return _t(topic)["intro"][1 if hi else 0]


def period_key(hi: bool, topic: str = "wealth") -> str:
    return _t(topic)["period_key"][1 if hi else 0]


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
                planets: dict, wr: dict, hi: bool, topic: str = "wealth") -> list[dict]:
    """One card per scored house: meaning, lord, occupants, score, watch point and cited notes."""
    t = _t(topic)
    rows = {str(r[0]).strip(): r for r in houses_rows}
    cards = []
    for hs in wr["houses"]:
        h, lord, pts = hs["house"], hs["lord"], hs["points"]
        row = rows.get(str(h))
        if row is None:
            continue
        name, meaning, tip = t["houses"][h][_lang(hi)]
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
            watch = f"संकेत: {tip}।"
        else:
            lord_txt = (f"The ruler of this house is {lord}, placed in {lord_place['sign']} in the "
                        f"{rt._ORD_EN[lord_place['house']]} house" + (f", {phrase}" if phrase else "") + ".") \
                if lord_place else (f"The ruler of this house is {lord}." if lord else "")
            occ_txt = ("Sitting here: " + ", ".join(f"{o} ({_kind(o, False)})" for o in occupants) + ".") \
                if occupants else "No planet sits here."
            kicker = f"{rt._ORD_EN[h].capitalize()} house · {sign}"
            watch = f"Watch point: {tip}."
        cards.append({
            "kicker": kicker, "title": name, "icon": HOUSE_ICON.get(h, "star"), "score": f"{pts:+d}",
            "body": f"{meaning} {lord_txt} {occ_txt} {level}", "watch": watch,
            "classical": _house_classical(lagna_sign, places, h, hi),
        })
    return cards


def planet_cards(key_list: list[str], why: dict[str, str], places: dict[str, dict],
                 planets: dict, hi: bool, topic: str = "wealth",
                 extra: dict[str, str] | None = None) -> list[dict]:
    """One card per key planet: its role, its condition, the result and why it matters here."""
    t = _t(topic)
    cards = []
    for name in key_list:
        pl = places.get(name)
        if pl is None or name not in t["planets"]:
            continue
        role, good, tough = t["planets"][name][_lang(hi)]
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
            if extra and name in extra:
                classical.append(extra[name])
        cards.append({"kicker": kicker, "title": title,
                      "icon": PLANET_ICON.get(name, "shield" if name in wiki.MALEFIC else "star"),
                      "body": body, "classical": classical})
    return cards


def brief_md(wr: dict, places: dict[str, dict], planets: dict, maha: str | None, hi: bool,
             topic: str = "wealth") -> str:
    """The first paragraph a reader sees after the gauge: the score and what it means, in plain words."""
    t = _t(topic)
    band = wiki.band(wr["total"])
    verdict = t["verdict"][band][1 if hi else 0]
    best = max(wr["houses"], key=lambda h: h["points"])
    worst = min(wr["houses"], key=lambda h: h["points"])
    score_name = t["score"][1 if hi else 0]
    if hi:
        parts = [f"आपका {score_name} {wr['score']} है, यानी {verdict}।"]
        if best["points"] != worst["points"]:
            parts.append(f"सबसे मज़बूत भाव {rt._ORD_HI[best['house']]} ({t['houses'][best['house']]['hi'][0]}) है, "
                         f"{t['best_tail'][1]}। सबसे अधिक दबाव "
                         f"{rt._ORD_HI[worst['house']]} ({t['houses'][worst['house']]['hi'][0]}) भाव पर है: "
                         f"{t['houses'][worst['house']]['hi'][2]}।")
        else:
            parts.append(t["stand_out"][1])
        if maha:
            parts.append(_maha_sentence(maha, planets, True, topic))
    else:
        parts = [f"Your {t['score'][0]} is {wr['score']} out of 100, which is {verdict}."]
        if best["points"] != worst["points"]:
            parts.append(f"{t['lead']} {rt._ORD_EN[best['house']]} "
                         f"({t['houses'][best['house']]['en'][0].lower()}), {t['best_tail'][0]}. "
                         f"The house under most pressure is the {rt._ORD_EN[worst['house']]} "
                         f"({t['houses'][worst['house']]['en'][0].lower()}): "
                         f"{t['houses'][worst['house']]['en'][2]}.")
        else:
            parts.append(t["stand_out"][0])
        if maha:
            parts.append(_maha_sentence(maha, planets, False, topic))
    return " ".join(parts)


def _maha_sentence(maha: str, planets: dict, hi: bool, topic: str = "wealth") -> str:
    t = _t(topic)
    role, good, tough = t["planets"].get(maha, {"en": ("", "", ""), "hi": ("", "", "")})[_lang(hi)]
    fav = _dignity(planets, maha, hi)[1]
    res = good if fav else tough if fav is False else ""
    if hi:
        return f"आपकी चल रही मुख्य दशा {rt._p(maha, True)} की है, जो {role} का कारक है। {res}".strip()
    return f"Your current major period is {maha}, which governs {role}. {res}".strip()


def actions_md(wr: dict, hi: bool, topic: str = "wealth") -> str:
    """A short plan: what the verdict suggests, and one point for the weakest house."""
    t = _t(topic)
    band = wiki.band(wr["total"])
    lines = [f"* {pair[1 if hi else 0]}" for pair in t["actions"][band]]
    worst = min(wr["houses"], key=lambda h: h["points"])
    if worst["points"] < 0:
        h = worst["house"]
        tip = t["houses"][h][_lang(hi)][2]
        if hi:
            lines.append(f"* {rt._ORD_HI[h]} भाव पर सबसे अधिक दबाव है: {tip}।")
        else:
            lines.append(f"* Your {rt._ORD_EN[h]} house needs the most care: {tip}.")
    disclaimer = t["disclaimer"][1 if hi else 0]
    lines.append(f"\n*{disclaimer}*")
    return "\n".join(lines)


def running_md(maha: str | None, planets: dict, hi: bool, topic: str = "wealth") -> str | None:
    if not maha:
        return None
    return _maha_sentence(maha, planets, hi, topic)


def window_rows(periods, when: dt.datetime, key_planets: dict[str, str], hi: bool,
                topic: str = "wealth") -> list[dict]:
    """One row per sub-period: its name, dates, a verdict word and the plain meaning."""
    t = _t(topic)
    rows = []
    for m, a, start, end in periods:
        now = start <= when.replace(tzinfo=start.tzinfo) <= end
        supportive = a in ANTAR_SUPPORTIVE
        word = WINDOW_VERDICT["supportive" if supportive else "demanding"][1 if hi else 0]
        tone = t["tone"]["supportive" if supportive else "demanding"]
        if hi:
            name = f"{rt._p(m, True)} – {rt._p(a, True)}" + (" · चल रही" if now else "")
            text = f"यह अवधि {tone[1]} है। सरल भाषा में: {t['antar'][a][1]}।"
            if a in key_planets:
                text += f" इस अवधि में यह विषय सक्रिय होता है ({rt._p(a, True)}: {key_planets[a]})।"
        else:
            name = f"{m} – {a}" + (" · running now" if now else "")
            text = f"This sub-period is {tone[0]}. In plain words: {t['antar'][a][0]}."
            if a in key_planets:
                text += f" This period switches the topic on ({a}: {key_planets[a]})."
        rows.append({"name": name, "from": rt.month_year(start, hi), "to": rt.month_year(end, hi),
                     "verdict": word, "text": text})
    return rows
