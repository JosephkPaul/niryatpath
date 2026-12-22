"""Countries and cities in three languages, as people say them."""

from __future__ import annotations

from niryat_api.assistant.understanding.lexicon import Lexicon
from niryat_api.language import Text

#: The 27 countries of the EU with the codes of the EU itself (Greece is EL), and the words that point to them.
_EU: dict[str, tuple[Text, str]] = {
    "AT": (Text(en="Austria", hi="ऑस्ट्रिया", ta="ஆஸ்திரியா"), "austrian, vienna, wien, वियना, வியன்னா"),
    "BE": (
        Text(en="Belgium", hi="बेल्जियम", ta="பெல்ஜியம்"),
        "belgian, antwerp, antwerpen, brussels, ghent, zeebrugge, एंटवर्प, ब्रसेल्स, ஆண்ட்வெர்ப், ஆன்ட்வெர்ப், பிரஸ்ஸல்ஸ்",
    ),
    "BG": (Text(en="Bulgaria", hi="बुल्गारिया", ta="பல்கேரியா"), "bulgarian, sofia, varna, सोफिया, சோபியா"),
    "CY": (Text(en="Cyprus", hi="साइप्रस", ta="சைப்ரஸ்"), "limassol, nicosia, लिमासोल, லிமாசோல்"),
    "CZ": (Text(en="Czechia", hi="चेकिया", ta="செக்கியா"), "czech, prague, चेक, प्राग, செக், பிராக்"),
    "DE": (
        Text(en="Germany", hi="जर्मनी", ta="ஜெர்மனி"),
        "german, deutschland, jarmani, hamburg, berlin, munich, frankfurt, cologne, bremen, bremerhaven, stuttgart, dusseldorf,"
        " जर्मन, हैम्बर्ग, हैंबर्ग, हेमबर्ग, हैमबर्ग, बर्लिन, म्यूनिख, फ्रैंकफर्ट, कोलोन, ஜெர்மன், ஜெர்மன்*, ஜர்மனி, ஹாம்பர்க், ஹம்பர்க்,"
        " ஹாம்பெர்க், ஆம்பர்க், பெர்லின், மியூனிக், முனிச், பிராங்பர்ட், ஃபிராங்க்ஃபர்ட்",
    ),
    "DK": (Text(en="Denmark", hi="डेनमार्क", ta="டென்மார்க்"), "danish, copenhagen, aarhus, कोपेनहेगन, கோபன்ஹேகன்"),
    "EE": (Text(en="Estonia", hi="एस्टोनिया", ta="எஸ்டோனியா"), "estonian, tallinn, टालिन, தாலின்"),
    "EL": (Text(en="Greece", hi="यूनान", ta="கிரீஸ்"), "greek, athens, piraeus, ग्रीस, एथेंस, ஏதென்ஸ், கிரேக்கம்"),
    "ES": (
        Text(en="Spain", hi="स्पेन", ta="ஸ்பெயின்"),
        "spanish, madrid, barcelona, valencia, algeciras, मैड्रिड, बार्सिलोना, वालेंसिया, மாட்ரிட், பார்சிலோனா, வலென்சியா",
    ),
    "FI": (Text(en="Finland", hi="फ़िनलैंड", ta="பின்லாந்து"), "finnish, helsinki, हेलसिंकी, ஃபின்லாந்து, ஹெல்சின்கி"),
    "FR": (
        Text(en="France", hi="फ़्रांस", ta="பிரான்ஸ்"),
        "french, paris, marseille, lyon, le havre, फ्रेंच, पेरिस, मार्सेल, ஃபிரான்ஸ், பிரெஞ்சு, பாரிஸ், மார்சேய்",
    ),
    "HR": (Text(en="Croatia", hi="क्रोएशिया", ta="குரோஷியா"), "croatian, zagreb, rijeka, ज़ाग्रेब, ஜாக்ரெப்"),
    "HU": (Text(en="Hungary", hi="हंगरी", ta="ஹங்கேரி"), "hungarian, budapest, बुडापेस्ट, புடாபெஸ்ட்"),
    "IE": (Text(en="Ireland", hi="आयरलैंड", ta="அயர்லாந்து"), "irish, dublin, डबलिन, டப்ளின்"),
    "IT": (
        Text(en="Italy", hi="इटली", ta="இத்தாலி"),
        "italian, itli, milan, milano, rome, genoa, naples, venice, florence, turin, इतालवी, इटैलियन, मिलान, रोम, जेनोआ, நேபிள்ஸ்,"
        " இத்தாலிய, மிலன், மிலான், ரோம், ஜெனோவா, நேப்பிள்ஸ்",
    ),
    "LT": (Text(en="Lithuania", hi="लिथुआनिया", ta="லித்துவேனியா"), "lithuanian, vilnius, klaipeda"),
    "LU": (Text(en="Luxembourg", hi="लक्ज़मबर्ग", ta="லக்சம்பர்க்"), ""),
    "LV": (Text(en="Latvia", hi="लातविया", ta="லாட்வியா"), "latvian, riga, रीगा, ரிகா"),
    "MT": (Text(en="Malta", hi="माल्टा", ta="மால்டா"), "maltese, valletta"),
    "NL": (
        Text(en="Netherlands", hi="नीदरलैंड", ta="நெதர்லாந்து"),
        "the netherlands, holland, dutch, rotterdam, amsterdam, हॉलैंड, रॉटरडैम, रोटरडम, एम्स्टर्डम, நெதர்லாண்ட்ஸ், ஹாலந்து, ஹாலந்த்,"
        " ராட்டர்டாம், ரோட்டர்டாம், ரொட்டர்டாம், ஆம்ஸ்டர்டாம்",
    ),
    "PL": (Text(en="Poland", hi="पोलैंड", ta="போலந்து"), "polish buyer, warsaw, gdansk, वारसॉ, வார்சா"),
    "PT": (
        Text(en="Portugal", hi="पुर्तगाल", ta="போர்ச்சுகல்"),
        "portuguese, lisbon, porto, लिस्बन, லிஸ்பன், போர்த்துகல்",
    ),
    "RO": (
        Text(en="Romania", hi="रोमानिया", ta="ருமேனியா"),
        "romanian, bucharest, constanta, बुखारेस्ट, புகாரெஸ்ட்",
    ),
    "SE": (
        Text(en="Sweden", hi="स्वीडन", ta="ஸ்வீடன்"),
        "swedish, stockholm, gothenburg, स्टॉकहोम, சுவீடன், ஸ்டாக்ஹோம்",
    ),
    "SI": (Text(en="Slovenia", hi="स्लोवेनिया", ta="ஸ்லோவேனியா"), "slovenian, ljubljana, koper"),
    "SK": (Text(en="Slovakia", hi="स्लोवाकिया", ta="ஸ்லோவாக்கியா"), "slovak, bratislava"),
}

#: Countries that materials often come from.
_OTHERS: dict[str, tuple[Text, str]] = {
    "CN": (
        Text(en="China", hi="चीन", ta="சீனா"),
        "chinese, chaina, cheen, chin, चाइना, चायना, चाइनीज़, சைனா, சீன, சைனீஸ், shanghai, guangzhou",
    ),
    "HK": (Text(en="Hong Kong", hi="हांगकांग", ta="ஹாங்காங்"), "hongkong"),
    "TW": (Text(en="Taiwan", hi="ताइवान", ta="தைவான்"), "taiwanese"),
    "KR": (Text(en="South Korea", hi="दक्षिण कोरिया", ta="தென் கொரியா"), "korea, korean, कोरिया, கொரியா"),
    "JP": (Text(en="Japan", hi="जापान", ta="ஜப்பான்"), "japanese, जापानी"),
    "VN": (Text(en="Vietnam", hi="वियतनाम", ta="வியட்நாம்"), "vietnamese"),
    "BD": (
        Text(en="Bangladesh", hi="बांग्लादेश", ta="வங்காளதேசம்"),
        "bangladeshi, dhaka, बंगलादेश, பங்களாதேஷ், வங்கதேசம்",
    ),
    "PK": (Text(en="Pakistan", hi="पाकिस्तान", ta="பாகிஸ்தான்"), "pakistani"),
    "LK": (Text(en="Sri Lanka", hi="श्रीलंका", ta="இலங்கை"), "srilanka, lankan, ஸ்ரீலங்கா"),
    "NP": (Text(en="Nepal", hi="नेपाल", ta="நேபாளம்"), "nepali, nepalese"),
    "MM": (Text(en="Myanmar", hi="म्यांमार", ta="மியான்மர்"), "burma, burmese"),
    "TH": (Text(en="Thailand", hi="थाईलैंड", ta="தாய்லாந்து"), "thai"),
    "MY": (Text(en="Malaysia", hi="मलेशिया", ta="மலேசியா"), "malaysian"),
    "ID": (Text(en="Indonesia", hi="इंडोनेशिया", ta="இந்தோனேசியா"), "indonesian"),
    "SG": (Text(en="Singapore", hi="सिंगापुर", ta="சிங்கப்பூர்"), ""),
    "TR": (Text(en="Türkiye", hi="तुर्की", ta="துருக்கி"), "turkey, turkiye, turkish"),
    "AE": (Text(en="UAE", hi="यूएई", ta="ஐக்கிய அரபு அமீரகம்"), "dubai, emirates, abu dhabi, दुबई, துபாய்"),
    "SA": (Text(en="Saudi Arabia", hi="सऊदी अरब", ta="சவுதி அரேபியா"), "saudi, सऊदी, சவுதி"),
    "US": (Text(en="USA", hi="अमेरिका", ta="அமெரிக்கா"), "america, american, united states"),
    "GB": (
        Text(en="United Kingdom", hi="ब्रिटेन", ta="இங்கிலாந்து"),
        "uk, england, british, london, यूके, यूनाइटेड किंगडम",
    ),
    "CH": (Text(en="Switzerland", hi="स्विट्ज़रलैंड", ta="சுவிட்சர்லாந்து"), "swiss, स्विस"),
    "RU": (Text(en="Russia", hi="रूस", ta="ரஷ்யா"), "russian, रशिया"),
    "UA": (Text(en="Ukraine", hi="यूक्रेन", ta="உக்ரைன்"), "ukrainian"),
    "BR": (Text(en="Brazil", hi="ब्राज़ील", ta="பிரேசில்"), "brazilian"),
    "AU": (Text(en="Australia", hi="ऑस्ट्रेलिया", ta="ஆஸ்திரேலியா"), "australian"),
    "NZ": (Text(en="New Zealand", hi="न्यूज़ीलैंड", ta="நியூசிலாந்து"), ""),
    "ZA": (Text(en="South Africa", hi="दक्षिण अफ़्रीका", ta="தென்னாப்பிரிக்கா"), ""),
    "CI": (Text(en="Ivory Coast", hi="आइवरी कोस्ट", ta="ஐவரி கோஸ்ட்"), "cote d'ivoire"),
    "GH": (Text(en="Ghana", hi="घाना", ta="கானா"), ""),
    "TZ": (Text(en="Tanzania", hi="तंज़ानिया", ta="தான்சானியா"), "tanzanian"),
    "EC": (Text(en="Ecuador", hi="इक्वाडोर", ta="ஈக்வடார்"), ""),
}

#: The usual places of exporters. One of them alone is an answer to "where do you sign?".
_INDIAN_CITIES = {
    "Tiruppur": "tirupur, तिरुपुर, திருப்பூர்",
    "Coimbatore": "कोयंबटूर, கோயம்புத்தூர், கோவை",
    "Chennai": "madras, चेन्नई, சென்னை",
    "Karur": "करूर, கரூர்",
    "Erode": "इरोड, ஈரோடு",
    "Salem": "सेलम, சேலம்",
    "Madurai": "मदुरै, மதுரை",
    "Ambur": "अंबूर, ஆம்பூர்",
    "Vellore": "वेल्लोर, வேலூர்",
    "Sivakasi": "शिवकाशी, சிவகாசி",
    "Thoothukudi": "tuticorin, तूतीकोरिन, தூத்துக்குடி",
    "Mumbai": "bombay, मुंबई, மும்பை",
    "Pune": "पुणे, புனே",
    "Delhi": "new delhi, दिल्ली, नई दिल्ली, டெல்லி",
    "Noida": "नोएडा, நொய்டா",
    "Gurugram": "gurgaon, गुरुग्राम, गुड़गाँव",
    "Faridabad": "फरीदाबाद",
    "Agra": "आगरा, ஆக்ரா",
    "Kanpur": "कानपुर, கான்பூர்",
    "Moradabad": "मुरादाबाद",
    "Varanasi": "banaras, वाराणसी, बनारस, வாரணாசி",
    "Bhadohi": "भदोही",
    "Lucknow": "लखनऊ, லக்னோ",
    "Jaipur": "जयपुर, ஜெய்ப்பூர்",
    "Jodhpur": "जोधपुर, ஜோத்பூர்",
    "Ludhiana": "लुधियाना, லூதியானா",
    "Panipat": "पानीपत, பானிபட்",
    "Karnal": "करनाल",
    "Amritsar": "अमृतसर",
    "Surat": "सूरत, சூரத்",
    "Ahmedabad": "अहमदाबाद, அகமதாபாத்",
    "Rajkot": "राजकोट, ராஜ்கோட்",
    "Morbi": "मोरबी, மோர்பி",
    "Vadodara": "baroda, वडोदरा",
    "Kolkata": "calcutta, कोलकाता, கொல்கத்தா",
    "Hyderabad": "हैदराबाद, ஹைதராபாத்",
    "Visakhapatnam": "vizag, विशाखापत्तनम, விசாகப்பட்டினம்",
    "Bengaluru": "bangalore, बेंगलुरु, बैंगलोर, பெங்களூரு, பெங்களூர்",
    "Kochi": "cochin, कोच्चि, கொச்சி",
}
_INDIA_WORDS = (
    "india, indian, bharat, bharatiya, desi, local, locally, domestic, भारत, भारतीय, इंडिया, इंडियन, देसी, देश, लोकल,"
    " இந்தியா, இந்திய, இந்தியன், உள்நாடு, உள்நாட்டு, உள்ளூர், tamil nadu, gujarat, punjab, rajasthan, kerala, maharashtra,"
    " haryana, andhra, karnataka, bengal, assam, गुजरात, पंजाब, केरल, राजस्थान, தமிழ்நாடு, கேரளா, குஜராத்"
)

INDIA = "IN"
EU_CODES = frozenset(_EU)
_NAMES = {code: name for code, (name, _) in (_EU | _OTHERS).items()} | {
    INDIA: Text(en="India", hi="भारत", ta="இந்தியா")
}

COUNTRIES: Lexicon[str] = Lexicon(
    {code: f"{name.en}, {name.hi}, {name.ta}, {words}" for code, (name, words) in (_EU | _OTHERS).items()}
    | {INDIA: f"{_INDIA_WORDS}, {', '.join(f'{city}, {w}' for city, w in _INDIAN_CITIES.items())}"}
)
CITIES: Lexicon[str] = Lexicon({city: f"{city}, {words}" for city, words in _INDIAN_CITIES.items()})


def country_name(code: str) -> Text:
    """The name of a country in every language, or its code if we do not know it."""
    return _NAMES.get(code, Text(en=code))
