"""The questions of the origin check, in simple words of each product, with answers to tap."""

from __future__ import annotations

from collections.abc import Sequence
from itertools import pairwise

from tradecore.hs import matches_any

from niryat_api.assistant.case import UNNAMED_MATERIAL, Case, CaseFacts, Choice, Material, NextQuestion
from niryat_api.assistant.production import (
    FOOD_CHAPTERS,
    Point,
    exact_steps,
    is_textile,
    needs_exact_steps,
    rules_for,
    start_material,
)
from niryat_api.language import Text
from niryat_api.search.products import ProductHit

UNSURE = Text(en="I am not sure", hi="मुझे पक्का नहीं पता", ta="எனக்கு உறுதியாகத் தெரியவில்லை")

#: What to find out when a point stays open. The user takes this list to the workshop or the supplier.
FIND_OUT: dict[Point, Text] = {
    "grown": Text(
        en="Find out where the main ingredient was grown, farmed or caught.",
        hi="पता करें कि मुख्य सामग्री कहाँ उगाई, पाली या पकड़ी गई है।",
        ta="முக்கியப் பொருள் எங்கே விளைந்தது, வளர்க்கப்பட்டது அல்லது பிடிக்கப்பட்டது என்று கேட்டுத் தெரிந்துகொள்ளுங்கள்.",
    ),
    "imports": Text(
        en="Ask your suppliers which of your materials come from outside India.",
        hi="अपने सप्लायर से पूछें कि आपकी कौन सी सामग्री भारत के बाहर से आती है।",
        ta="உங்கள் மூலப்பொருட்களில் எவை வெளிநாட்டிலிருந்து வருகின்றன என்று சப்ளையரிடம் கேளுங்கள்.",
    ),
    "material_origin": Text(
        en="Ask your supplier in which country the material was made.",
        hi="अपने सप्लायर से पूछें कि सामग्री किस देश में बनी है।",
        ta="மூலப்பொருள் எந்த நாட்டில் தயாரிக்கப்பட்டது என்று சப்ளையரிடம் கேளுங்கள்.",
    ),
    "materials": Text(
        en="Make a list of the imported parts and materials. Their invoices show the names.",
        hi="विदेशी पुर्ज़ों और सामग्री की सूची बनाएँ। नाम उनके इनवॉइस में लिखे होते हैं।",
        ta="இறக்குமதி செய்த பாகங்களையும் மூலப்பொருட்களையும் பட்டியலிடுங்கள். அவற்றின் இன்வாய்ஸில் பெயர்கள் இருக்கும்.",
    ),
    "material_code": Text(
        en="Find the HS code of the imported material. It is on the supplier's invoice or bill of entry.",
        hi="विदेशी सामग्री का HS कोड पता करें। यह सप्लायर के इनवॉइस या बिल ऑफ़ एंट्री पर होता है।",
        ta="இறக்குமதி செய்த மூலப்பொருளின் HS குறியீட்டைக் கண்டறியுங்கள். அது சப்ளையரின் இன்வாய்ஸில் அல்லது bill of entry-இல் இருக்கும்.",
    ),
    "steps": Text(
        en="Write down which production steps are done in India, also by job workers.",
        hi="लिख लें कि कौन से काम भारत में होते हैं, जॉब वर्क वाले काम भी।",
        ta="எந்த வேலைகள் இந்தியாவில் நடக்கின்றன என்று எழுதி வையுங்கள். ஜாப் வொர்க் வேலைகளையும் சேருங்கள்.",
    ),
    "share": Text(
        en="Work out how much of your factory price is spent on foreign materials.",
        hi="हिसाब लगाएँ कि आपकी फ़ैक्टरी कीमत का कितना हिस्सा विदेशी सामग्री पर जाता है।",
        ta="உங்கள் தொழிற்சாலை விலையில் வெளிநாட்டு மூலப்பொருட்களுக்கு எவ்வளவு செலவாகிறது என்று கணக்கிடுங்கள்.",
    ),
    "rule": Text(
        en="Ask your customs broker which description in the agreement fits your product.",
        hi="अपने कस्टम ब्रोकर से पूछें कि समझौते का कौन सा विवरण आपके उत्पाद पर लागू होता है।",
        ta="ஒப்பந்தத்தில் எந்த விவரம் உங்கள் பொருளுக்குப் பொருந்தும் என்று சுங்க முகவரிடம் கேளுங்கள்.",
    ),
}

_WHY_ORIGIN = Text(
    en="It decides whether your buyer gets the lower duty.",
    hi="इसी से तय होता है कि आपके खरीदार को कम शुल्क मिलेगा या नहीं।",
    ta="உங்கள் வாங்குபவருக்குக் குறைந்த வரி கிடைக்குமா என்பதை இதுதான் முடிவு செய்கிறது.",
)

#: Parts that are often imported, by chapter of the product.
_USUAL_IMPORTS = {
    "30": Text(en="active ingredients (API)", hi="API जैसी सामग्री", ta="API போன்ற மூலப்பொருட்கள்"),
    "42": Text(en="zips, buckles or leather", hi="ज़िप, बकल या चमड़ा", ta="ஜிப், பக்கிள் அல்லது தோல்"),
    "64": Text(en="soles, buckles or leather", hi="सोल, बकल या चमड़ा", ta="சோல், பக்கிள் அல்லது தோல்"),
    "69": Text(en="clay, glaze or colours", hi="मिट्टी, ग्लेज़ या रंग", ta="களிமண், கிளேஸ் அல்லது நிறமிகள்"),
    "71": Text(en="gold, silver or stones", hi="सोना, चाँदी या रत्न", ta="தங்கம், வெள்ளி அல்லது கற்கள்"),
    "73": Text(en="steel sheets or lids", hi="स्टील शीट या ढक्कन", ta="ஸ்டீல் தகடு அல்லது மூடிகள்"),
    "84": Text(
        en="castings, bearings or motors", hi="कास्टिंग, बेयरिंग या मोटर", ta="வார்ப்புகள், பேரிங் அல்லது மோட்டார்"
    ),
    "85": Text(en="chips, cells or connectors", hi="चिप, सेल या कनेक्टर", ta="சிப், செல் அல்லது கனெக்டர்"),
    "87": Text(
        en="bearings, castings or electronics",
        hi="बेयरिंग, कास्टिंग या इलेक्ट्रॉनिक्स",
        ta="பேரிங், வார்ப்புகள் அல்லது எலக்ட்ரானிக்ஸ்",
    ),
    "94": Text(en="wood, fabric or fittings", hi="लकड़ी, कपड़ा या फिटिंग", ta="மரம், துணி அல்லது ஃபிட்டிங்ஸ்"),
}
_FOOD_IMPORTS = Text(en="sugar, oil or spices", hi="चीनी, तेल या मसाले", ta="சர்க்கரை, எண்ணெய் அல்லது மசாலா")
_ANY_IMPORTS = Text(en="steel, plastic or fabric", hi="पुर्ज़े या कच्चा माल", ta="பாகங்கள் அல்லது மூலப்பொருட்கள்")

_STEP_NAMES = {
    "SPINNING": Text(en="spinning", hi="कताई", ta="நூல் நூற்பது"),
    "KNITTING_OR_CROCHETING": Text(en="knitting", hi="निटिंग", ta="பின்னல்"),
    "WEAVING": Text(en="weaving", hi="बुनाई", ta="நெசவு"),
    "EXTRUSION": Text(en="making the fibre", hi="रेशा बनाना", ta="இழை தயாரிப்பது"),
    "MECHANICAL_OPERATION": Text(
        en="only carding, cutting or combing", hi="केवल धुनाई, कटाई या कंघी", ta="சிக்கெடுப்பது, வெட்டுவது மட்டும்"
    ),
    "WADDING_FORMATION": Text(en="making the wadding", hi="वैडिंग बनाना", ta="வாடிங் தயாரிப்பது"),
    "EMBROIDERY": Text(en="embroidery", hi="कढ़ाई", ta="எம்பிராய்டரி"),
    "COATING": Text(en="coating", hi="कोटिंग", ta="கோட்டிங்"),
    "TUFTING": Text(en="tufting", hi="टफ्टिंग", ta="டஃப்டிங்"),
    "KNOTTING": Text(en="knotting", hi="गाँठ लगाना", ta="முடிச்சு போடுவது"),
    "NONWOVEN_FORMATION": Text(en="making the nonwoven", hi="नॉन-वोवन बनाना", ta="நான்-வோவன் தயாரிப்பது"),
    "DYEING": Text(en="dyeing", hi="रंगाई", ta="சாயமிடுவது"),
    "YARN_DYEING": Text(en="dyeing the yarn", hi="धागे की रंगाई", ta="நூலுக்குச் சாயமிடுவது"),
    "MAKING_UP": Text(en="cutting and sewing", hi="कटाई और सिलाई", ta="வெட்டித் தைப்பது"),
}
_FABRIC_STEP = {
    "60": "KNITTING_OR_CROCHETING",
    "61": "KNITTING_OR_CROCHETING",
    "5701": "KNOTTING",
    "5703": "TUFTING",
    "5602": "NONWOVEN_FORMATION",
    "5601": "WADDING_FORMATION",
    "5810": "EMBROIDERY",
}
_YARNS = ["5004-5006", "5106-5110", "5204-5207", "5306-5308", "5401-5406", "5508-5511", "5604-5607", "5609"]
_FIBRES = ["5501-5507"]


def product_words(case: Case) -> Text:
    """The name of the product for the start of a question."""
    if case.product_name.en:
        return case.product_name
    return Text(
        en=case.product or "Your product", hi=case.product or "आपका उत्पाद", ta=case.product or "உங்கள் பொருள்"
    )


def _usual_imports(case: Case) -> Text:
    usual = _FOOD_IMPORTS if case.hs_code[:2] in FOOD_CHAPTERS else _ANY_IMPORTS
    return _USUAL_IMPORTS.get(case.hs_code[:2], usual)


def _ask(point: Point, text: Text, choices: list[Choice], why: Text = _WHY_ORIGIN) -> NextQuestion:
    return NextQuestion(
        id=point,
        text=text,
        why=why,
        choices=[*choices[:3], Choice(label=UNSURE, facts=CaseFacts(unsure=[point]))],
    )


def _joined(steps: Sequence[str]) -> Text:
    """ "Knitting, cutting and sewing". The last name can contain an "and" already."""
    names = [_STEP_NAMES[step] for step in steps]

    def sentence(words: list[str], glue: str) -> str:
        has_and = glue in words[-1]
        text = ", ".join(words) if has_and or len(words) == 1 else f"{', '.join(words[:-1])}{glue}{words[-1]}"
        return text[0].upper() + text[1:]

    return Text(
        en=sentence([name.en for name in names], " and "),
        hi=sentence([name.hi for name in names], " और "),
        ta=", ".join(name.ta for name in names),
    )


def _step_sets(code: str) -> list[list[str]]:
    fabric = _FABRIC_STEP.get(code[:2]) or _FABRIC_STEP.get(code[:4]) or "WEAVING"
    if matches_any(code, _YARNS):
        return [["SPINNING"], ["YARN_DYEING"]]
    if matches_any(code, _FIBRES):
        return [["EXTRUSION"], ["MECHANICAL_OPERATION"]]
    if code[:2] == "59":
        return [["WEAVING", "COATING"], ["COATING"]]
    if code[:2] in {"61", "62", "63"}:
        return [[fabric, "MAKING_UP"], ["MAKING_UP"], ["SPINNING", fabric, "MAKING_UP"]]
    if fabric in {"NONWOVEN_FORMATION", "WADDING_FORMATION"}:
        return [[fabric], ["DYEING"]]
    return [["SPINNING", fabric], [fabric], [fabric, "DYEING"]]


def _ask_exact_step(name: Text, steps: list[str]) -> NextQuestion:
    """Some rules need one certain step: steel has to be melted and cast here, natural gums have to be refined here."""
    if steps == ["MELT_AND_POUR"]:
        text = Text(
            en="{product}: do you melt and cast the steel in India?",
            hi="{product}: क्या आप स्टील को भारत में पिघलाकर ढालते हैं?",
            ta="{product}: ஸ்டீலை இந்தியாவில் உருக்கி வார்க்கிறீர்களா?",
        )
    else:
        text = Text(
            en="{product}: do you refine, press or heat it in India?",
            hi="{product}: क्या आप इसे भारत में रिफ़ाइन, प्रेस या गरम करते हैं?",
            ta="{product}: இதை இந்தியாவில் சுத்திகரிக்கிறீர்களா, பிழிகிறீர்களா அல்லது சூடாக்குகிறீர்களா?",
        )
    yes = Text(en="Yes", hi="हाँ", ta="ஆம்")
    no = Text(en="No, we do other work", hi="नहीं, हम दूसरा काम करते हैं", ta="இல்லை, வேறு வேலை செய்கிறோம்")
    return _ask(
        "steps",
        text.fill(product=name),
        [
            Choice(label=yes, facts=CaseFacts(operations=steps)),
            Choice(label=no, facts=CaseFacts(operations=["OTHER_SUBSTANTIAL"])),
        ],
    )


def ask_steps(case: Case) -> NextQuestion:
    name = product_words(case)
    if is_textile(case.hs_code):
        choices = []
        for steps in _step_sets(case.hs_code):
            label = _joined(steps)
            if steps == ["MAKING_UP"]:
                label = Text(en="Only cutting and sewing", hi="केवल कटाई और सिलाई", ta="வெட்டித் தைப்பது மட்டும்")
            elif len(steps) == 3 and steps[0] == "SPINNING":
                label = Text(
                    en="Everything from the yarn on",
                    hi="धागा बनाने से लेकर सब कुछ",
                    ta="நூல் தயாரிப்பதிலிருந்து எல்லாமே",
                )
            choices.append(Choice(label=label, facts=CaseFacts(operations=steps)))
        text = Text(
            en="{product}: which steps do you do in India?",
            hi="{product}: आप भारत में कौन से काम करते हैं?",
            ta="{product}: இந்தியாவில் எந்த வேலைகளைச் செய்கிறீர்கள்?",
        )
        return _ask("steps", text.fill(product=name), choices)
    if needs_exact_steps(case.hs_code):
        return _ask_exact_step(name, exact_steps(case.hs_code))
    text = Text(
        en="{product}: do you make them in India?",
        hi="{product}: क्या आप इन्हें भारत में बनाते हैं?",
        ta="{product}: இவற்றை இந்தியாவில் தயாரிக்கிறீர்களா?",
    )
    make = Text(en="Yes, we make them here", hi="हाँ, हम यहीं बनाते हैं", ta="ஆம், இங்கேயே தயாரிக்கிறோம்")
    pack = Text(
        en="We only pack, sort or label",
        hi="हम केवल पैक, छँटाई या लेबल करते हैं",
        ta="பேக்கிங், தரம் பிரித்தல் அல்லது லேபிள் மட்டும்",
    )
    return _ask(
        "steps",
        text.fill(product=name),
        [
            Choice(label=make, facts=CaseFacts(operations=["OTHER_SUBSTANTIAL"])),
            Choice(label=pack, facts=CaseFacts(operations=["PACKING"])),
        ],
    )


def ask_imports(case: Case, *, steps_are_open: bool) -> NextQuestion:
    examples = _usual_imports(case)
    text = Text(
        en="{product}: do you use imported parts or materials, for example {examples}?",
        hi="{product}: क्या आप विदेशी पुर्ज़े या सामग्री लगाते हैं, जैसे {examples}?",
        ta="{product}: இறக்குமதி செய்த பாகங்கள் அல்லது மூலப்பொருட்களைப் பயன்படுத்துகிறீர்களா? உதாரணம்: {examples}",
    )
    no = Choice(
        label=Text(en="No, everything is Indian", hi="नहीं, सब कुछ भारतीय है", ta="இல்லை, எல்லாமே இந்தியப் பொருட்கள்"),
        facts=CaseFacts(all_indian=True),
    )
    if not steps_are_open or needs_exact_steps(case.hs_code):
        yes = Text(en="Yes, some are imported", hi="हाँ, कुछ विदेशी हैं", ta="ஆம், சில இறக்குமதி")
        choices = [no, Choice(label=yes, facts=CaseFacts(all_indian=False))]
    else:  # one tap can answer two questions
        make = Text(
            en="Yes, and we make the product here",
            hi="हाँ, और उत्पाद हम यहीं बनाते हैं",
            ta="ஆம், ஆனால் பொருளை இங்கேயே தயாரிக்கிறோம்",
        )
        pack = Text(
            en="We only pack or label imported goods",
            hi="हम विदेशी माल को केवल पैक या लेबल करते हैं",
            ta="இறக்குமதிப் பொருளை பேக் அல்லது லேபிள் மட்டும் செய்கிறோம்",
        )
        choices = [
            no,
            Choice(label=make, facts=CaseFacts(all_indian=False, operations=["OTHER_SUBSTANTIAL"])),
            Choice(label=pack, facts=CaseFacts(all_indian=False, operations=["PACKING"])),
        ]
    return _ask("imports", text.fill(product=product_words(case), examples=examples), choices)


def ask_materials(case: Case) -> NextQuestion:
    text = Text(
        en="{product}: which parts or materials do you import? A few words are enough, for example {examples}.",
        hi="{product}: आप कौन से पुर्ज़े या सामग्री विदेश से लेते हैं? कुछ शब्द काफ़ी हैं, जैसे {examples}।",
        ta="{product}: எந்தப் பாகங்களை அல்லது மூலப்பொருட்களை இறக்குமதி செய்கிறீர்கள்? சில சொற்கள் போதும். உதாரணம்: {examples}",
    )
    examples = _usual_imports(case)
    return _ask("materials", text.fill(product=product_words(case), examples=examples), [])


def ask_grown(case: Case) -> NextQuestion:
    is_sea = case.hs_code[:2] == "03" or case.hs_code[:4] in {"1603", "1604", "1605"}
    text = (
        Text(
            en="{product}: farmed or caught in India?",
            hi="{product}: क्या ये भारत में पाले या पकड़े गए हैं?",
            ta="{product}: இந்தியாவில் வளர்க்கப்பட்டதா அல்லது பிடிக்கப்பட்டதா?",
        )
        if is_sea
        else Text(
            en="{product}: grown in India?",
            hi="{product}: क्या यह भारत में उगाया गया है?",
            ta="{product}: இந்தியாவில் விளைந்ததா?",
        )
    )
    yes = Text(en="Yes, in India", hi="हाँ, भारत में", ta="ஆம், இந்தியாவில்")
    no = Text(en="No, it is imported", hi="नहीं, विदेश से आता है", ta="இல்லை, இறக்குமதி செய்கிறோம்")
    return _ask(
        "grown",
        text.fill(product=product_words(case)),
        [
            Choice(label=yes, facts=CaseFacts(wholly_obtained=True)),
            Choice(label=no, facts=CaseFacts(wholly_obtained=False, all_indian=False)),
        ],
    )


_MATERIAL_NAMES = {
    "fibre": Text(en="fibre", hi="रेशा", ta="இழை"),
    "yarn": Text(en="yarn", hi="धागा", ta="நூல்"),
    "fabric": Text(en="fabric", hi="कपड़ा", ta="துணி"),
}


def ask_material_origin(case: Case) -> NextQuestion:
    unknown = next((m for m in case.materials if m.origin == "unknown" and m.name != UNNAMED_MATERIAL), None)
    name = unknown.name if unknown else start_material(case)[0]
    text = Text(
        en="Where do you get your {material} from?",
        hi="{material}: यह कहाँ से आता है?",
        ta="{material}: இது எங்கிருந்து வருகிறது?",
    )

    def choice(label: Text, origin: str) -> Choice:
        material = Material.model_validate({"name": name, "origin": origin})
        abroad = {"all_indian": False} if origin != "india" else {}
        return Choice(label=label, facts=CaseFacts.model_validate({"materials": [material], **abroad}))

    return _ask(
        "material_origin",
        text.fill(material=_MATERIAL_NAMES.get(name, Text(en=name))),
        [
            choice(Text(en="From India", hi="भारत से", ta="இந்தியாவிலிருந்து"), "india"),
            choice(
                Text(
                    en="From China or another country",
                    hi="चीन या किसी और देश से",
                    ta="சீனா அல்லது வேறு நாட்டிலிருந்து",
                ),
                "other",
            ),
            choice(Text(en="From the EU", hi="EU से", ta="EU-விலிருந்து"), "eu"),
        ],
    )


def ask_material_code(case: Case, material: Material, candidates: Sequence[ProductHit]) -> NextQuestion:
    """The closest products, and the one answer that matters most: a part that is already the product itself."""
    text = Text(
        en="“{material}”: which of these is it?",
        hi="“{material}”: इनमें से यह कौन सा है?",
        ta="“{material}”: இவற்றில் எது?",
    )
    choices = [
        Choice(
            label=Text(en=hit.product.name[:80], hi=hit.product.name_hi[:80]),
            facts=CaseFacts(materials=[material.model_copy(update={"hs_code": hit.product.hs6})]),
        )
        for hit in candidates[:2]
    ]
    unfinished = Text(
        en="An unfinished product of the same kind as mine",
        hi="मेरे जैसा ही उत्पाद, बस अधूरा",
        ta="என் பொருளைப் போன்றதே, ஆனால் முழுமையடையாதது",
    )
    same = material.model_copy(update={"hs_code": case.hs_code[:6]})
    choices.append(Choice(label=unfinished, facts=CaseFacts(materials=[same])))
    return _ask("material_code", text.fill(material=material.name), choices)


def ask_share(case: Case, limits: Sequence[float]) -> NextQuestion:
    """The answers are the limits of the rule. "More" becomes 100, the only value that is surely not too low."""
    text = Text(
        en="{product}: how much of your factory price is the cost of foreign materials?",
        hi="{product}: आपकी फ़ैक्टरी कीमत में विदेशी सामग्री का खर्च कितना है?",
        ta="{product}: உங்கள் தொழிற்சாலை விலையில் வெளிநாட்டு மூலப்பொருட்களின் செலவு எவ்வளவு?",
    )
    at_most = Text(en="At most {limit} %", hi="ज़्यादा से ज़्यादा {limit} %", ta="அதிகபட்சம் {limit} %")
    between = Text(en="{low} to {limit} %", hi="{low} से {limit} %", ta="{low} முதல் {limit} % வரை")
    more = Text(en="More than {limit} %", hi="{limit} % से ज़्यादा", ta="{limit} %-க்கு மேல்")
    choices = [
        Choice(label=at_most.fill(limit=f"{limits[0]:g}"), facts=CaseFacts(foreign_share_pct=limits[0]))
    ]
    choices += [
        Choice(
            label=between.fill(low=f"{low:g}", limit=f"{limit:g}"), facts=CaseFacts(foreign_share_pct=limit)
        )
        for low, limit in pairwise(limits)
    ]
    choices.append(Choice(label=more.fill(limit=f"{limits[-1]:g}"), facts=CaseFacts(foreign_share_pct=100)))
    return _ask("share", text.fill(product=product_words(case)), choices)


#: The descriptions of Annex 3-B in simple words, by the start of the official text.
_CONDITIONS = {
    "Embroidered": Text(en="With embroidery", hi="कढ़ाई वाला", ta="எம்பிராய்டரி உள்ளது"),
    "Others: -- Embroidered": Text(en="With embroidery", hi="कढ़ाई वाला", ta="எம்பிராய்டரி உள்ளது"),
    "Women's, or girls' garments, embroidered": Text(
        en="For women or girls, with embroidery",
        hi="महिलाओं या लड़कियों के लिए, कढ़ाई वाला",
        ta="பெண்கள் ஆடை, எம்பிராய்டரி உள்ளது",
    ),
    "Obtained by sewing": Text(
        en="Sewn from cut pieces", hi="कटे हुए टुकड़ों से सिला हुआ", ta="வெட்டிய துண்டுகளால் தைத்தது"
    ),
    "Knitted or crocheted obtained": Text(
        en="Knitted and sewn from pieces", hi="निटेड, टुकड़ों से सिला हुआ", ta="பின்னல் துணித் துண்டுகளால் தைத்தது"
    ),
    "Of felt, of nonwovens": Text(en="Felt or nonwoven", hi="फ़ेल्ट या नॉन-वोवन", ta="ஃபெல்ட் அல்லது நான்-வோவன்"),
    "Of nonwovens": Text(en="Nonwoven", hi="नॉन-वोवन", ta="நான்-வோவன்"),
    "Tube or pipe fittings of stainless": Text(
        en="Stainless steel fittings", hi="स्टेनलेस स्टील की फिटिंग", ta="ஸ்டெயின்லெஸ் ஸ்டீல் ஃபிட்டிங்ஸ்"
    ),
    "Dore": Text(
        en="Dore (raw bars from the mine)", hi="डोरे (खान की कच्ची छड़ें)", ta="டோரே (சுரங்கத்தின் கச்சா கட்டிகள்)"
    ),
    "Others": Text(en="None of these", hi="इनमें से कोई नहीं", ta="இவற்றில் எதுவும் இல்லை"),
}


def _condition(official: str) -> Text:
    match = next((text for start, text in _CONDITIONS.items() if official == start), None)
    match = match or next((text for start, text in _CONDITIONS.items() if official.startswith(start)), None)
    return match or Text(en=official if len(official) <= 120 else f"{official[:117]}...")


def ask_rule(case: Case, rule_ids: Sequence[str]) -> NextQuestion:
    text = Text(
        en="{product}: which description fits?",
        hi="{product}: कौन सा विवरण सही है?",
        ta="{product}: எந்த விவரம் பொருந்தும்?",
    )
    choices = [
        Choice(label=_condition(rule["condition"]), facts=CaseFacts(rule_id=rule["id"]))
        for rule in rules_for(case.hs_code)
        if rule["id"] in rule_ids
    ]
    return _ask("rule", text.fill(product=product_words(case)), choices)


def ask_exact_code() -> NextQuestion:
    """Some product groups have several duties, and only the full code tells which one counts."""
    text = Text(
        en="What is the 8-digit code of your product? It is on your shipping bill.",
        hi="आपके उत्पाद का 8 अंकों का कोड क्या है? यह आपके शिपिंग बिल पर होता है।",
        ta="உங்கள் பொருளின் 8 இலக்கக் குறியீடு என்ன? அது உங்கள் ஷிப்பிங் பில்லில் இருக்கும்.",
    )
    why = Text(
        en="This group has several duties.",
        hi="इस समूह में कई अलग शुल्क हैं।",
        ta="இந்தப் பிரிவில் பல வரி விகிதங்கள் உள்ளன.",
    )
    unsure = Choice(label=UNSURE, facts=CaseFacts(unsure=["hs_code"]))
    return NextQuestion(id="hs_code", text=text, why=why, choices=[unsure])


def ask_weight(case: Case) -> NextQuestion:
    """Only for products without a usual price per kilogram, because otherwise the weight can be estimated."""
    text = Text(
        en="{product}: how many kilograms does the shipment weigh?",
        hi="{product}: शिपमेंट का वज़न कितने किलो है?",
        ta="{product}: சரக்கின் எடை எத்தனை கிலோ?",
    )
    why = Text(
        en="Some EU duties are charged by weight.",
        hi="EU के कुछ शुल्क वज़न पर लगते हैं।",
        ta="சில EU வரிகள் எடையைப் பொறுத்தவை.",
    )
    return NextQuestion(id="net_weight_kg", text=text.fill(product=product_words(case)), why=why)
