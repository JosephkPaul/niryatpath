"""Sentences of the assistant that do not depend on a tool, in every language."""

from __future__ import annotations

from collections.abc import Sequence

from niryat_api.assistant.case import Case
from niryat_api.assistant.summaries import euro
from niryat_api.assistant.understanding.places import country_name
from niryat_api.language import Text

REFUSALS: dict[str, Text] = {
    "attack": Text(
        en="I can only help with exporting to the EU. Please ask your question again without instructions for me.",
        hi="मैं केवल EU को निर्यात से जुड़े सवालों में मदद कर सकता हूँ। कृपया अपना सवाल फिर से, सीधे शब्दों में पूछें।",
        ta="EU-க்கு ஏற்றுமதி பற்றிய கேள்விகளுக்கு மட்டுமே என்னால் உதவ முடியும். உங்கள் கேள்வியை எளிய சொற்களில் மீண்டும் கேளுங்கள்.",
    ),
    "off_topic": Text(
        en="I can only help with trade with the EU: duty, origin rules, EU requirements, markets, documents and services.",
        hi="मैं EU को निर्यात में मदद करता हूँ: शुल्क, मूल के नियम, EU के नियम, बाज़ार और दस्तावेज़।",
        ta="EU-க்கு ஏற்றுமதி செய்ய நான் உதவுகிறேன்: வரி, தோற்ற விதிகள், EU விதிகள், சந்தை, ஆவணங்கள்.",
    ),
}

ANSWERS: dict[str, Text] = {
    "ask_product": Text(
        en="For that I need to know your product.",
        hi="इसके लिए मुझे आपका उत्पाद जानना होगा।",
        ta="அதற்கு உங்கள் பொருள் எது என்று எனக்குத் தெரிய வேண்டும்.",
    ),
    "ask_which": Text(
        en="I found more than one kind of this. Your choice decides the duty and the rules.",
        hi="इसके एक से ज़्यादा प्रकार मिले। शुल्क और नियम आपके चुनाव पर निर्भर हैं।",
        ta="இதில் ஒன்றுக்கு மேற்பட்ட வகைகள் உள்ளன. வரியும் விதிகளும் நீங்கள் தேர்வு செய்வதைப் பொறுத்தது.",
    ),
    "unknown_code": Text(
        en="This HS code is not in the EU tariff. Please check it, or tell me your product in words.",
        hi="यह HS कोड EU की शुल्क सूची में नहीं है। कृपया इसे जाँचें या उत्पाद का नाम बताएँ।",
        ta="இந்த HS குறியீடு EU வரிப் பட்டியலில் இல்லை. அதைச் சரிபாருங்கள், அல்லது பொருளின் பெயரைச் சொல்லுங்கள்.",
    ),
    "noted": Text(
        en="Thank you, I have noted that.",
        hi="धन्यवाद, मैंने यह नोट कर लिया है।",
        ta="நன்றி. நீங்கள் சொன்னதை நான் குறித்துக்கொண்டேன்.",
    ),
    "not_understood": Text(
        en="I did not understand that. Tap an answer, or say it in other words.",
        hi="मैं यह समझ नहीं पाया। किसी उत्तर पर टैप करें या दूसरे शब्दों में बताएँ।",
        ta="எனக்குப் புரியவில்லை. ஒரு பதிலைத் தட்டுங்கள், அல்லது வேறு சொற்களில் சொல்லுங்கள்.",
    ),
    "nothing_known": Text(
        en="I did not understand that. Please say it in other words.",
        hi="मैं यह समझ नहीं पाया। कृपया दूसरे शब्दों में बताएँ।",
        ta="எனக்குப் புரியவில்லை. வேறு சொற்களில் சொல்லுங்கள்.",
    ),
    "welcome": Text(
        en="Tell me what you sell, and I find the EU duty, the origin rule and the EU rules for it.",
        hi="बताइए आप क्या बेचते हैं। मैं उसके लिए EU शुल्क, मूल का नियम और EU के नियम बता दूँगा।",
        ta="நீங்கள் என்ன விற்கிறீர்கள் என்று சொல்லுங்கள். அதற்கான EU வரி, தோற்ற விதி, EU விதிகளை நான் கண்டுபிடிக்கிறேன்.",
    ),
    "what_next": Text(
        en="All right. What would you like to know next?",
        hi="ठीक है। अब आप आगे क्या जानना चाहते हैं?",
        ta="சரி. அடுத்து நீங்கள் என்ன தெரிந்துகொள்ள விரும்புகிறீர்கள்?",
    ),
    "look_it_up": Text(
        en="No problem. It is on your invoice or shipping bill. You can also show me the document.",
        hi="कोई बात नहीं। यह आपके इनवॉइस या शिपिंग बिल पर लिखा होता है। आप मुझे दस्तावेज़ भी दिखा सकते हैं।",
        ta="பரவாயில்லை. அது உங்கள் இன்வாய்ஸ் அல்லது ஷிப்பிங் பில்லில் இருக்கும். ஆவணத்தை எனக்குக் காட்டவும் செய்யலாம்.",
    ),
    "stopped": Text(
        en="All right, we leave that open. Ask me whenever you want to go on.",
        hi="ठीक है, इसे अभी छोड़ देते हैं। जब आगे बढ़ना हो, तो मुझसे पूछें।",
        ta="சரி, இதை இப்போதைக்கு விட்டுவிடுவோம். தொடர விரும்பும்போது என்னிடம் கேளுங்கள்.",
    ),
    "official_text": Text(en="Official text", hi="आधिकारिक पाठ", ta="அதிகாரப்பூர்வ உரை"),
    "not_found": Text(
        en="I could not find this in my notes or in the official texts. Please ask in other words, or name a product. For a binding answer, ask a"
        " customs broker or the DGFT.",
        hi="मुझे अपने नोट्स में इसका उत्तर नहीं मिला। कृपया दूसरे शब्दों में पूछें या उत्पाद का नाम बताएँ। पक्के उत्तर के लिए कस्टम ब्रोकर या DGFT"
        " से पूछें।",
        ta="என் குறிப்புகளில் இதற்குப் பதில் இல்லை. வேறு சொற்களில் கேளுங்கள், அல்லது பொருளின் பெயரைச் சொல்லுங்கள். உறுதியான பதிலுக்குச் சுங்க"
        " முகவரிடம் அல்லது DGFT-யிடம் கேளுங்கள்.",
    ),
    "failed": Text(
        en="I could not finish this part right now: {parts}. Please ask again in a moment.",
        hi="यह हिस्सा अभी पूरा नहीं हो पाया: {parts}। कृपया थोड़ी देर में फिर पूछें।",
        ta="இந்தப் பகுதியை இப்போது முடிக்க முடியவில்லை: {parts}. சிறிது நேரத்தில் மீண்டும் கேளுங்கள்.",
    ),
    "plan": Text(
        en="I can write an export plan for your product as a document. Tap “Make an export plan” below to start it.",
        hi="मैं आपके उत्पाद के लिए निर्यात योजना का दस्तावेज़ बना सकता हूँ। शुरू करने के लिए नीचे “निर्यात योजना बनाएँ” पर टैप करें।",
        ta="உங்கள் பொருளுக்கு ஏற்றுமதித் திட்டத்தை ஓர் ஆவணமாக நான் எழுத முடியும். தொடங்க, கீழே “ஏற்றுமதித் திட்டம் உருவாக்குங்கள்” என்பதைத் தட்டுங்கள்.",
    ),
    "in_english": Text(
        en="",
        hi="मेरे नोट्स में इसका उत्तर मिला, वे अंग्रेज़ी में हैं:",
        ta="என் குறிப்புகளில் இதற்குப் பதில் உள்ளது. அவை ஆங்கிலத்தில் உள்ளன:",
    ),
}

#: What a verdict means for the user, after the sentence that states it.
VERDICTS: dict[str, Text] = {
    "QUALIFIES": Text(
        en="With a Statement on Origin, your buyer can use the lower duty once the agreement has started.",
        hi="समझौता शुरू होने के बाद आपका खरीदार मूल घोषणा (Statement on Origin) के साथ कम शुल्क का लाभ ले सकता है।",
        ta="ஒப்பந்தம் தொடங்கிய பிறகு, தோற்ற அறிவிப்புடன் (Statement on Origin) உங்கள் வாங்குபவர் குறைந்த வரியைப் பயன்படுத்தலாம்.",
    ),
    "NEEDS_REVIEW": Text(
        en="The card shows what to find out.",
        hi="क्या पता करना है, यह कार्ड में लिखा है।",
        ta="எதைக் கண்டறிய வேண்டும் என்பது கார்டில் உள்ளது.",
    ),
    "DOES_NOT_QUALIFY": Text(
        en="Your buyer then pays today's duty, also after the agreement has started.",
        hi="तब समझौता शुरू होने के बाद भी आपके खरीदार को आज वाला शुल्क देना होगा।",
        ta="அப்படியானால், ஒப்பந்தம் தொடங்கிய பிறகும் உங்கள் வாங்குபவர் இன்றைய வரியையே செலுத்துவார்.",
    ),
}

#: Names of the parts of the work, and what is shown while they run.
PARTS: dict[str, Text] = {
    "understand": Text(en="Reading your message", hi="आपका संदेश पढ़ रहा हूँ", ta="உங்கள் செய்தியைப் படிக்கிறேன்"),
    "duty": Text(en="EU duty", hi="EU शुल्क", ta="EU வரி"),
    "origin": Text(en="Origin check", hi="मूल की जाँच", ta="தோற்றச் சோதனை"),
    "requirements": Text(en="EU rules", hi="EU के नियम", ta="EU விதிகள்"),
    "market": Text(en="EU market", hi="EU का बाज़ार", ta="EU சந்தை"),
    "opportunities": Text(en="Best opportunities", hi="सबसे अच्छे अवसर", ta="சிறந்த வாய்ப்புகள்"),
    "cost": Text(en="Total cost for the buyer", hi="खरीदार की कुल लागत", ta="வாங்குபவரின் மொத்தச் செலவு"),
    "services": Text(
        en="What the agreement says about services", hi="सेवाओं के बारे में समझौता", ta="சேவைகள் பற்றி ஒப்பந்தம்"
    ),
    "search": Text(en="Searching my notes", hi="नोट्स में खोज रहा हूँ", ta="குறிப்புகளில் தேடுகிறேன்"),
    "write": Text(en="Writing the answer", hi="उत्तर लिख रहा हूँ", ta="பதிலை எழுதுகிறேன்"),
    "statement": Text(
        en="Preparing the statement", hi="मूल घोषणा तैयार कर रहा हूँ", ta="தோற்ற அறிவிப்பைத் தயாரிக்கிறேன்"
    ),
}
UNAVAILABLE = Text(
    en="{part}: not available right now", hi="{part}: अभी उपलब्ध नहीं", ta="{part}: இப்போது கிடைக்கவில்லை"
)
NEEDS_AN_ANSWER = Text(
    en="Origin: one answer from you is missing", hi="मूल: आपका एक उत्तर चाहिए", ta="தோற்றம்: உங்கள் ஒரு பதில் தேவை"
)
CODE_NEEDED = Text(
    en="{part}: depends on your 8-digit code",
    hi="{part}: आपके 8 अंकों के कोड पर निर्भर",
    ta="{part}: உங்கள் 8 இலக்கக் குறியீட்டைப் பொறுத்தது",
)
FOUND_PRODUCT = Text(
    en="Your product: {name} (HS {code})",
    hi="आपका उत्पाद: {name} (HS {code})",
    ta="உங்கள் பொருள்: {name} (HS {code})",
)
SEVERAL_PRODUCTS = Text(
    en="Found {count} products that fit",
    hi="{count} मिलते-जुलते उत्पाद मिले",
    ta="பொருந்தும் {count} பொருட்கள் கிடைத்தன",
)
READ_MESSAGE = Text(en="Read your message", hi="आपका संदेश पढ़ लिया", ta="உங்கள் செய்தியைப் படித்தேன்")
NOTED = Text(en="Noted: {facts}", hi="नोट किया: {facts}", ta="குறித்துக்கொண்டேன்: {facts}")
FOUND_NOTE = Text(
    en="Found in my notes: {title}", hi="नोट्स में मिला: {title}", ta="குறிப்புகளில் கிடைத்தது: {title}"
)
FOUND_NOTHING = Text(
    en="Nothing in my notes about this",
    hi="नोट्स में इसके बारे में कुछ नहीं मिला",
    ta="குறிப்புகளில் இதைப் பற்றி எதுவும் இல்லை",
)
CHECKED = Text(
    en="Checked every number in the answer",
    hi="उत्तर की हर संख्या जाँची",
    ta="பதிலில் உள்ள ஒவ்வோர் எண்ணையும் சரிபார்த்தேன்",
)

_ASSUMED = Text(
    en="I assumed {items}. Tell me if that is different.",
    hi="मैंने यह माना है: {items}। अलग हो तो बता दीजिए।",
    ta="நான் எடுத்துக்கொண்டது: {items}. வேறாக இருந்தால் சொல்லுங்கள்.",
)
_ASSUMED_ITEMS = {
    "destination": Text(en="a buyer in {value}", hi="खरीदार का देश {value}", ta="வாங்குபவரின் நாடு {value}"),
    "value_eur": Text(en="a shipment of {value}", hi="शिपमेंट का मूल्य {value}", ta="சரக்கின் மதிப்பு {value}"),
    "net_weight_kg": Text(en="a weight of {value}", hi="वज़न {value}", ta="எடை {value}"),
}


def _values(case: Case) -> dict[str, Text]:
    return {
        "destination": country_name(case.destination),
        "value_eur": Text(en=euro(case.value_eur or 0)),
        "net_weight_kg": Text(en=f"{case.net_weight_kg or 0:,.0f} kg"),
    }


def _join(parts: Sequence[Text], *, last: str = ", ") -> Text:
    """English ends a list with "and". The lists in Hindi and Tamil name each value, so commas are enough."""
    english = [part.en for part in parts]
    return Text(
        en=last.join([", ".join(english[:-1]), english[-1]]) if len(english) > 1 else "".join(english),
        hi=", ".join(part.to("hi") for part in parts),
        ta=", ".join(part.to("ta") for part in parts),
    )


def assumptions(case: Case, names: Sequence[str]) -> Text | None:
    """ "I assumed a buyer in Germany and a shipment of EUR 10,000." """
    values = _values(case)
    items = [_ASSUMED_ITEMS[name].fill(value=values[name]) for name in _ASSUMED_ITEMS if name in names]
    return _ASSUMED.fill(items=_join(items, last=" and ")) if items else None


def failed_parts(names: Sequence[str]) -> Text:
    return ANSWERS["failed"].fill(parts=_join([PARTS[name] for name in names]))


def noted(case: Case, new: Sequence[str]) -> Text | None:
    """The values that a message added, as far as a few words can show them."""
    shown = [value for name, value in _values(case).items() if name in new]
    shown += [Text(en=material.name) for material in case.materials if "materials" in new][:3]
    return NOTED.fill(facts=_join(shown)) if shown else None
