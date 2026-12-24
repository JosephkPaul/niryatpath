"""Materials and production steps in three languages, mapped to English names and to the codes of the rules engine."""

from __future__ import annotations

import json
from functools import cache

from tradecore.reference import data_dir

from niryat_api.assistant.understanding.lexicon import Lexicon

#: English name of a material and the words for it. A name can get modifiers in front: "cotton" + "yarn".
MATERIALS: Lexicon[str] = Lexicon(
    {
        "yarn": "yarn, dhaga, dhaaga, soot, धागा, सूत, यार्न, நூல், யார்ன்",
        "fabric": "fabric, cloth, kapda, kapra, कपड़ा, फैब्रिक, फेब्रिक, துணி, ஃபேப்ரிக், பேப்ரிக்",
        "sewing thread": "thread, sewing thread, थ्रेड, த்ரெட், தையல் நூல்",
        "fibre": "fibre, fiber, फाइबर, रेशा, ஃபைபர், பைபர்",
        "raw cotton": "raw cotton, cotton bales, कपास, kapas, பஞ்சு",
        "zip": "zip, zipper, zip fastener, चेन, ज़िप, ज़िपर, ஜிப், ஜிப்பர்",
        "button": "button, बटन, பட்டன், பொத்தான்",
        "lining": "lining, अस्तर, लाइनिंग, லைனிங், உள்துணி",
        "lace": "lace, लेस, லேஸ்",
        "buckle": "buckle, बकल, பக்கிள்",
        "metal fittings": "fittings, metal fittings, hardware, फिटिंग, फिटिंग्स, ஃபிட்டிங்ஸ், பிட்டிங்ஸ்",
        "leather": "leather, hide, hides, चमड़ा, लेदर, chamda, தோல், லெதர்",
        "shoe soles": "sole, soles, सोल, சோல்",
        "gold": "gold, sona, सोना, गोल्ड, தங்கம், கோல்ட்",
        "silver": "silver, chandi, चाँदी, சில்வர், வெள்ளி",
        "diamonds": "diamond, हीरा, डायमंड, வைரம், டைமண்ட்",
        "gemstones": "gemstone, stones, रत्न, ரத்தினம்",
        "steel sheet": "steel, steel sheet, steel coil, stainless steel, इस्पात, स्टील, ஸ்டீல், எஃகு, இரும்பு",
        "aluminium": "aluminium, aluminum, एल्युमिनियम, அலுமினியம்",
        "copper": "copper, ताँबा, कॉपर, செம்பு, காப்பர்",
        "brass": "brass, पीतल, பித்தளை",
        "plastic granules": "granules, plastic granules, plastic, resin, प्लास्टिक, दाना, பிளாஸ்டிக்",
        "rubber": "rubber, रबर, ரப்பர்",
        "dyes": "dye, dyes, डाई, டை, சாயம்",
        "chemicals": "chemical, केमिकल, रसायन, கெமிக்கல், ரசாயனம், வேதிப்பொருள்",
        "active ingredient": "api, apis, active ingredient, bulk drug, एपीआई, ஏபிஐ",
        "clay": "clay, kaolin, मिट्टी, களிமண்",
        "glaze": "glaze, frit, ग्लेज़, கிளேஸ்",
        "bearings": "bearing, ball bearing, बेयरिंग, பேரிங், பியரிங்",
        "motor": "motor, मोटर, மோட்டார்",
        "electronic parts": "electronics, electronic components, chips, pcb, इलेक्ट्रॉनिक्स, எலக்ட்ரானிக்ஸ்",
        "parts": "part, component, spare, spares, पार्ट, पार्ट्स, पुर्ज़ा, पुर्ज़े, பார்ட்ஸ், பாகம், உதிரிபாகம்",
        "wood": "wood, timber, लकड़ी, மரம்",
        "paper": "paper, कागज़, பேப்பர், காகிதம்",
        "sugar": "sugar, சர்க்கரை",
        "palm oil": "palm oil, पाम ऑयल, பாமாயில்",
        "imported materials": "material, materials, raw material, raw materials, input, inputs, ingredient, कच्चा माल, सामग्री, मटेरियल,"
        " saman, maal, மூலப்பொருள், மூலப்பொருட்கள், மெட்டீரியல்",
    },
    never=("வெளி", "सूती"),  # outside is not silver, and "of cotton" is not yarn
)

MODIFIERS: Lexicon[str] = Lexicon(
    {
        "cotton": "cotton, सूती, कॉटन, காட்டன், பருத்தி",
        "polyester": "polyester, पॉलिएस्टर, பாலியஸ்டர்",
        "viscose": "viscose, rayon, विस्कोस, விஸ்கோஸ்",
        "nylon": "nylon, नायलॉन, நைலான்",
        "silk": "silk, रेशम, रेशमी, सिल्क, பட்டு, சில்க்",
        "wool": "wool, woollen, woolen, ऊन, ऊनी, கம்பளி",
        "linen": "linen, लिनन, லினன்",
        "knitted": "knitted, knit, निटेड, பின்னிய",
        "woven": "woven",
        "metal": "metal, धातु, மெட்டல்",
        "brake": "brake, ब्रेक, பிரேக்",
        "engine": "engine, इंजन, என்ஜின்",
    }
)

#: What "बुनाई" and "நெசவு" mean depends on the product: T-shirts are knitted, shirts and sheets are woven.
MAKES_THE_FABRIC = "MAKES_THE_FABRIC"

STEPS: Lexicon[str] = Lexicon(
    {
        "KNITTING_OR_CROCHETING": "knit, knits, knitting, crochet, crocheting, निटिंग, nitting, பின்னல், பின்னு*, நிட்டிங், நிட்",
        "WEAVING": "weave, weaves, weaving, वीविंग, வீவிங்",
        MAKES_THE_FABRIC: "बुनाई, बुनते, बुनती, बुनता, बुनना, bunai, bunte, நெசவு, நெய்*",
        "MAKING_UP": "sew, sewing, stitch, stitches, stitching, tailoring, garmenting, cmt, सिलाई, सिलते, सिलती, सिलता, स्टिचिंग,"
        " silai, silte, silti, silta, தையல், தைக்க*, தைத்து, தைப்ப*, ஸ்டிச்சிங், ஸ்டிட்சிங்",
        "SPINNING": "spin, spinning, कताई, कातते, स्पिनिंग, நூற்பு, நூற்ப*, நூற்கி*, ஸ்பின்னிங்",
        "YARN_DYEING": "yarn dyeing",
        "DYEING": "dyeing, रंगाई, डाइंग, rangai, சாயமிடு*, சாயம் போடு*, டையிங்",
        "PRINTING": "printing, छपाई, प्रिंटिंग, chhapai, அச்சிடு*, பிரிண்டிங்",
        "EMBROIDERY": "embroider, embroidering, embroidery, कढ़ाई, एम्ब्रॉयडरी, kadhai, எம்பிராய்டரி",
        "COATING": "coating, कोटिंग, கோட்டிங்",
        "LAMINATING": "laminating, lamination, लैमिनेशन, லேமினேஷன்",
        "KNOTTING": "knotting",
        "TUFTING": "tufting, टफ्टिंग",
        "CHEMICAL_REACTION": "synthesis, synthesise, synthesize, chemical reaction",
        "MELT_AND_POUR": "melt, melting, पिघलाते",
        "PEELING_DEVEINING": "deveining, peel and devein",
        "RICE_MILLING": "milling, rice milling, मिलिंग, மில்லிங்",
        "PACKING": "pack, packing, repacking, पैक, पैकिंग, பேக்கிங், பொதி*",
        "SORTING": "sort, sorting, grading, छँटाई, ग्रेडिंग, தரம் பிரி*",
        "LABELLING": "labelling, labeling, लेबलिंग",
        "OTHER_SUBSTANTIAL": "forge, forging, casting, machining, moulding, molding, welding, pressing, stamping, tanning, firing, glazing,"
        " formulation, tableting, cutting and polishing, handcraft, manufacture, manufacturing, produce, producing, make, makes, making,"
        " बनाते, बनाता, बनाती, बनाना, निर्माण, निर्माता, फोर्जिंग, कास्टिंग, वेल्डिंग, banate, banata, banati, தயாரி*, உற்பத்தி, வார்ப்பு,"
        " வெல்டிங், மேனுஃபேக்சரிங்",
    }
)


@cache
def _operation_labels() -> dict[str, str]:
    rows = json.loads((data_dir() / "reference" / "operations.json").read_text(encoding="utf-8"))
    return {row["code"]: row["label"] for row in rows}


def operation_label(code: str) -> str:
    """The English name of a production step."""
    return _operation_labels().get(code, code)
