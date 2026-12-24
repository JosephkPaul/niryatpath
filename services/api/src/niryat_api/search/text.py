"""Turning text into search terms, for English, Hindi, Tamil and the way people type and speak product names."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from functools import lru_cache

#: ``\w`` alone would split Hindi and Tamil words at vowel signs, so both blocks are listed too.
_TOKEN = re.compile(r"[\w\u0900-\u097F\u0B80-\u0BFF]+")

_STOP_WORDS = frozenset(
    "a an and are as at be by can do does for from has have how i if in into is it its may me"
    " must my no not of on or our so than that the their them there these they this to was we"
    " what when where which who why will with you your का की के को में से है हैं और या क्या कैसे"
    " मेरा मेरी मेरे पर मैं हम हमारा हमारे लिए कौन सा सी कर करना करते करें सकता सकते हूँ हूं चाहिए".split()
)

#: "T-shirt" in Indian letters. Alone, the same letters mean tea.
T_SHIRT = re.compile(r"(?:टी|टि|டீ|டி)[\s-]*(?=शर्ट|ஷர்ட|சர்ட)")

#: "चीनी" (sugar) would become "चीन" (China).
_KEEP = frozenset({"चीनी"})
_HINDI_ENDINGS = ("ियों", "ियाँ", "ियां", "ाओं", "ाएँ", "ाएं", "ुओं", "ों", "ें", "ो", "े", "ी", "ा", "ि")


def _stem_hindi(token: str) -> str:
    """Hindi nouns change their ending: खिलौना, खिलौने and खिलौनों are all "toy"."""
    if token in _KEEP:
        return token
    ending = next((e for e in _HINDI_ENDINGS if token.endswith(e) and len(token) - len(e) >= 2), "")
    return token.removesuffix(ending)


#: Trade words in Hindi, so that search over the English notes also works without a language model.
HINDI_TERMS = {
    _stem_hindi(hindi): english
    for hindi, english in {
        "शुल्क": "duty tariff",
        "टैरिफ": "duty tariff",
        "ड्यूटी": "duty",
        "बचत": "saving",
        "मूल": "origin",
        "नियम": "rule",
        "दस्तावेज़": "document",
        "दस्तावेज": "document",
        "निर्यात": "export",
        "आयात": "import",
        "यूरोप": "eu",
        "कब": "when start",
        "लागू": "force start",
        "समझौता": "agreement",
        "कपड़ा": "fabric textile",
        "धागा": "yarn",
        "चमड़ा": "leather",
        "बैग": "bag",
        "जूता": "shoe footwear",
        "गहना": "jewellery",
        "सोना": "gold",
        "दवा": "medicine",
        "दवाई": "medicine",
        "चावल": "rice",
        "चीनी": "sugar",
        "चीन": "china chinese",
        "कालीन": "carpet",
        "झींगा": "shrimp",
        "मछली": "fish",
        "मसाला": "spices",
        "हल्दी": "turmeric",
        "चाय": "tea",
        "शराब": "wine spirits",
        "खिलौना": "toy",
        "मशीन": "machinery",
        "फर्नीचर": "furniture",
        "कोटा": "quota",
        "प्रमाण": "proof statement origin",
        "प्रमाणपत्र": "certificate requirement",
        "जाँच": "test check",
        "जांच": "test check",
        "पैकेजिंग": "packaging",
        "लेबल": "label",
        "कार्बन": "carbon cbam",
        "इस्पात": "steel",
        "स्टील": "steel",
        "जंगल": "deforestation",
        "छोटा": "small",
        "बाज़ार": "market",
        "बाजार": "market",
        "प्रतिस्पर्धी": "competitor",
        "हस्ताक्षर": "sign",
        "रिकॉर्ड": "record",
        "वापस": "refund back",
    }.items()
}


#: English trade words as people write and speech recognition hears them in Devanagari and Tamil letters.
SPOKEN_TERMS = {
    "cotton": "कॉटन सूती काटन காட்டன் காடன்",
    "tea": "टी டீ",
    "shirt": "शर्ट कमीज़ कमीज ஷர்ட் சர்ட்",
    "polo": "पोलो போலோ",
    "trouser": "ट्राउज़र ட்ரவுசர்",
    "jean": "जींस ஜீன்ஸ்",
    "dress": "ड्रेस டிரஸ்",
    "saree": "साड़ी சேலை புடவை",
    "garment": "गारमेंट கார்மெண்ட் கார்மென்ட்ஸ்",
    "silk": "सिल्क रेशमी சில்க்",
    "wool": "वूल ऊनी உல்லன்",
    "polyester": "पॉलिएस्टर पॉलिस्टर பாலியஸ்டர் பாலிஸ்டர்",
    "viscose": "विस्कोस விஸ்கோஸ்",
    "yarn": "यार्न யார்ன்",
    "fabric": "फैब्रिक फेब्रिक ஃபேப்ரிக் பேப்ரிக்",
    "thread": "थ्रेड த்ரெட்",
    "zip": "ज़िप चेन ஜிப் ஜிப்பர்",
    "button": "बटन பட்டன் பட்டன்ஸ்",
    "leather": "लेदर லெதர்",
    "bag": "बैग பேக் பேக்ஸ்",
    "handbag bag": "हैंडबैग ஹேண்ட்பேக் ஹேன்ட்பேக்",
    "wallet": "वॉलेट பர்ஸ்",
    "belt": "बेल्ट பெல்ட்",
    "shoe": "शूज़ शू ஷூ ஷூஸ்",
    "sandal": "सैंडल செப்பல்",
    "towel": "तौलिया टॉवल டவல் துண்டு",
    "carpet": "कारपेट கார்பெட் கம்பளம்",
    "shrimp": "श्रिम्प ஷ்ரிம்ப்",
    "prawn": "प्रॉन பிரான்",
    "frozen": "फ्रोजन ஃப்ரோசன்",
    "rice": "राइस ரைஸ்",
    "basmati rice": "बासमती பாஸ்மதி பாசுமதி",
    "turmeric": "टर्मरिक டர்மரிக்",
    "pepper": "पेपर பெப்பர்",
    "chilli": "चिली சில்லி",
    "coffee": "कॉफ़ी காபி காஃபி",
    "cashew": "कैश्यू முந்திரி கேஷ்யூ",
    "steel": "ஸ்டீல்",
    "stainless steel": "स्टेनलेस ஸ்டெயின்லெஸ் எவர்சில்வர்",
    "bottle": "बोतल बॉटल பாட்டில்",
    "utensil": "பாத்திரம்",
    "aluminium": "एल्युमिनियम அலுமினியம்",
    "copper": "कॉपर காப்பர்",
    "brass": "ब्रास பித்தளை",
    "plastic": "प्लास्टिक பிளாஸ்டிக்",
    "rubber": "रबर ரப்பர்",
    "tyre": "टायर டயர்",
    "gold": "गोल्ड கோல்ட்",
    "silver": "सिल्वर சில்வர்",
    "diamond": "डायमंड டைமண்ட்",
    "jewellery": "ज्वेलरी ज्वैलरी ஜுவல்லரி ஜூவல்லரி ஜுவல்லரீஸ்",
    "medicine": "मेडिसिन மெடிசின்",
    "tablet": "टैबलेट டேப்லெட்",
    "tile": "टाइल टाइल्स டைல் டைல்ஸ்",
    "ceramic": "सिरेमिक செராமிக்",
    "granite": "ग्रेनाइट கிரானைட்",
    "furniture": "ஃபர்னிச்சர் பர்னிச்சர்",
    "toy": "टॉय டாய்ஸ்",
    "pump": "पंप பம்ப்",
    "valve": "वाल्व வால்வு",
    "motor": "मोटर மோட்டார்",
    "auto part": "ऑटोपार्ट ஆட்டோபார்ட்ஸ்",
    "vehicle": "गाड़ी வாகனம்",
    "car": "कार கார்",
    "auto": "ऑटो ஆட்டோ",
    "part": "पार्ट पार्ट्स पुर्ज़ा பார்ட்ஸ் பார்ட் பாகம் உதிரிபாகம்",
    "machinery": "மெஷின்",
    "chemical": "केमिकल கெமிக்கல்",
    "dye": "डाई சாயம்",
    "duty": "டியூட்டி",
    "tariff": "டாரிஃப்",
    "tax duty": "टैक्स டேக்ஸ்",
    "certificate requirement": "सर्टिफिकेट சர்டிபிகேட் சர்டிஃபிகேட்",
    "label": "லேபிள்",
    "packaging": "பேக்கேஜிங்",
    "origin": "ओरिजिन ஒரிஜின்",
    "market": "मार्केट மார்க்கெட்",
    "export": "एक्सपोर्ट எக்ஸ்போர்ட்",
    "import": "इंपोर्ट इम्पोर्ट இம்போர்ட்",
    "invoice": "इनवॉइस இன்வாய்ஸ்",
    "quota": "கோட்டா",
}

#: Trade words in Tamil itself, for the same reason as ``HINDI_TERMS``.
TAMIL_TERMS = {
    "duty tariff": "வரி தீர்வை",
    "saving": "சேமிப்பு மிச்சம்",
    "origin": "தோற்றம்",
    "rule": "விதி",
    "document": "ஆவணம்",
    "export": "ஏற்றுமதி",
    "import": "இறக்குமதி",
    "eu": "ஐரோப்பா",
    "when start": "எப்போது",
    "force start": "நடைமுறை தொடக்கம்",
    "agreement": "ஒப்பந்தம்",
    "fabric textile": "துணி",
    "garment": "ஆடை",
    "yarn": "நூல்",
    "cotton": "பருத்தி",
    "silk": "பட்டு",
    "shirt": "சட்டை",
    "leather": "தோல்",
    "bag": "பை",
    "shoe footwear": "காலணி செருப்பு",
    "jewellery": "நகை ஆபரணம்",
    "gold": "தங்கம்",
    "silver": "வெள்ளி",
    "diamond": "வைரம்",
    "medicine": "மருந்து மாத்திரை",
    "rice": "அரிசி",
    "sugar": "சர்க்கரை",
    "china chinese": "சீனா",
    "shrimp prawn": "இறால்",
    "fish": "மீன்",
    "spices": "மசாலா",
    "turmeric": "மஞ்சள்",
    "pepper": "மிளகு",
    "chilli": "மிளகாய்",
    "cardamom": "ஏலக்காய்",
    "tea": "தேயிலை",
    "coconut": "தேங்காய்",
    "mango": "மாம்பழம்",
    "toy": "பொம்மை",
    "machinery": "இயந்திரம்",
    "tile": "ஓடு",
    "steel iron": "இரும்பு எஃகு",
    "quota": "கோட்டா",
    "certificate requirement": "சான்றிதழ்",
    "test check": "சோதனை",
    "market": "சந்தை",
    "competitor": "போட்டியாளர்",
}

# --- Tamil spelling -------------------------------------------------------------------------------------------------

#: Letters that speech recognition and people mix up get one sound: long and short vowels, the kinds of n, l and r.
_CONSONANTS = (
    dict.fromkeys("க", "k")
    | dict.fromkeys("சஜஶஷஸ", "s")
    | dict.fromkeys("ட", "d")
    | dict.fromkeys("த", "t")
    | dict.fromkeys("ஙஞணநன", "n")
    | dict.fromkeys("ப", "p")
    | dict.fromkeys("ம", "m")
    | dict.fromkeys("ய", "y")
    | dict.fromkeys("ரற", "r")
    | dict.fromkeys("லளழ", "l")
    | dict.fromkeys("வ", "v")
    | dict.fromkeys("ஹ", "h")
)
_VOWELS = (
    dict.fromkeys("அஆ", "a")
    | dict.fromkeys("இஈ\u0bbf\u0bc0", "i")
    | dict.fromkeys("உஊ\u0bc1\u0bc2", "u")
    | dict.fromkeys("எஏ\u0bc6\u0bc7\u0bc8", "e")
    | dict.fromkeys("ஐ", "E")
    | dict.fromkeys("ஒஓஔ\u0bca\u0bcb\u0bcc", "o")
)
_PULLI = "\u0bcd"

#: Case endings that are glued to a word, as sounds: -க்கு, -இல், -இலிருந்து, -ஐ, -இன், -உம், -உடன், -ஆல், plural -கள்.
_CASE_ENDING = re.compile(
    r"(?:kl)?(?:[vy]|t|n)?(?:ilirntu|irntu|iliruntu|iruntu|uku|iku|ku|ile|il|in|e|um|udn|udiy|l|n|u|i)?(?:m|um|e)?"
)


@lru_cache(maxsize=4096)
def tamil_sound(word: str) -> str:
    """How a Tamil word sounds, roughly. The inherent "a" is left out, because people write it long or short."""
    letters: list[str] = []
    after_pulli = False
    for char in unicodedata.normalize("NFC", word):
        if consonant := _CONSONANTS.get(char):
            if not (after_pulli and letters and letters[-1] == consonant):
                letters.append(consonant)
        elif (vowel := _VOWELS.get(char)) and not (vowel == "a" and letters):
            letters.append(vowel)
        after_pulli = char == _PULLI
    return "".join(letters)


def is_tamil(token: str) -> bool:
    return any("\u0b80" <= char <= "\u0bff" for char in token)


def tamil_keys(words: str) -> list[str]:
    """The sounds under which ``find_tamil`` finds each of these words, also without a final -u."""
    return [
        key for word in words.split() if (sound := tamil_sound(word)) for key in {sound, sound.rstrip("u")}
    ]


#: Common words that sound like a trade word with an ending: business (leather), woman (bag), outside (silver).
_OTHER_WORDS = ("தொழி", "பெண்", "வெளி")


def find_tamil[T](token: str, table: Mapping[str, T]) -> T | None:
    """The entry of a word in a table that was built with ``tamil_keys``, whatever case ending it carries."""
    sound = tamil_sound(token)
    for length in range(len(sound), 1, -1):
        base, ending = sound[:length], sound[length:]
        if base in table and _CASE_ENDING.fullmatch(ending):
            return table[base]
        # தங்கம் becomes தங்கத்தில், தங்கத்தை, தங்கத்துக்கு
        if ending.startswith("t") and f"{base}m" in table and _CASE_ENDING.fullmatch(ending):
            return table[f"{base}m"]
    return None


_TAMIL_TO_ENGLISH = {
    key: english
    for table in (SPOKEN_TERMS, TAMIL_TERMS)
    for english, words in table.items()
    for key in tamil_keys(" ".join(filter(is_tamil, words.split())))
}
HINDI_TERMS |= {
    _stem_hindi(word): english
    for english, words in SPOKEN_TERMS.items()
    for word in words.split()
    if not is_tamil(word) and _stem_hindi(word) not in HINDI_TERMS
}
# Speech recognition and quick typing leave out the dot: चमडा for चमड़ा.
HINDI_TERMS = {hindi.replace("\u093c", ""): english for hindi, english in HINDI_TERMS.items()} | HINDI_TERMS


def english_terms(token: str) -> str:
    """The English words for a stemmed Hindi token or a Tamil token, or nothing."""
    if is_tamil(token):
        return "" if token.startswith(_OTHER_WORDS) else find_tamil(token, _TAMIL_TO_ENGLISH) or ""
    return HINDI_TERMS.get(token, "")


def stem(token: str) -> str:
    """Enough stemming to match "duties" with "duty" and "shirts" with "shirt"."""
    if is_tamil(token):
        return token  # its endings are handled by find_tamil
    if not token.isascii():
        return _stem_hindi(token)
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 4 and token.endswith(("sses", "shes", "ches", "xes")):
        return token[:-2]
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def tokenize(text: str) -> list[str]:
    tokens = []
    for raw in _TOKEN.findall(T_SHIRT.sub("t ", text.lower())):
        if raw in _STOP_WORDS:
            continue
        tokens.append(token := stem(raw))
        if not token.isascii():
            tokens.extend(english_terms(token).split())
    return tokens


def replace_words(text: str, replacements: Mapping[str, str]) -> str:
    """Exchange words by their stem and leave the rest of the text as it is."""
    if not replacements:
        return text
    return _TOKEN.sub(lambda match: replacements.get(stem(match[0].lower()), match[0]), text)


def english_keywords(text: str) -> str:
    """The notes are in English. For a question in Hindi or Tamil, search with the English words for its terms."""
    if not re.search(r"[\u0900-\u097F\u0B80-\u0BFF]", text):
        return text
    words = dict.fromkeys(token for token in tokenize(text) if token.isascii())
    return " ".join(words) or text
