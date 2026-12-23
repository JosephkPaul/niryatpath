"""What a message asks for."""

from __future__ import annotations

import re

from niryat_api.assistant.case import CaseFacts, Topic
from niryat_api.assistant.understanding.lexicon import Lexicon
from niryat_api.assistant.understanding.message import Message
from niryat_api.assistant.understanding.places import EU_CODES

_TOPICS: Lexicon[Topic] = Lexicon(
    {
        "duty": "duty, duties, tariff, rate, save, saving, savings, cheaper, gsp, mfn, zero, customs, free, how much, tax, शुल्क, टैरिफ,"
        " ड्यूटी, बचत, टैक्स, வரி, தீர்வை, சேமிப்பு, மிச்சம், டியூட்டி, duty kitni, kitna tax",
        "origin": "origin, originate, qualify, qualifies, qualifie, eligible, component, input, imported, chinese, china, vietnam, bangladesh,"
        " foreign, bom, raw material, मूल, योग्य, தோற்றம், தகுதி",
        "requirements": "certificate, certification, ce, reach, label, labelling, packaging, compliance, comply, standard, test, testing,"
        " safety, eudr, cbam, carbon, deforestation, azo, pesticide, residue, hygiene, requirement, regulation, law, geolocation, passport,"
        " marking, eu rules, प्रमाणपत्र, सर्टिफिकेट, लेबल, जाँच, पैकेजिंग, कार्बन, शर्तें, சான்றிதழ், சர்டிபிகேட், லேபிள், சோதனை, கார்பன்,"
        " பேக்கேஜிங், விதிமுறை",
        "market": "market, demand, competitor, rival, opportunity, growth, competition, popular, best, which product, what product, what can i export, what should i export, what can i sell, what"
        " should i sell, बाज़ार, मार्केट, मांग, प्रतिस्पर्धी,"
        " சந்தை, மார்க்கெட், போட்டி, போட்டியாளர், தேவை அதிகம்",
        "cost": "landed cost, landed, total cost, in total, final price, कुल लागत, कुल खर्च, kul lagat, மொத்த செலவு, மொத்தச் செலவு,"
        " மொத்தம் எவ்வளவு",
        "plan": "export plan, make a plan, step by step plan, निर्यात योजना, एक्सपोर्ट प्लान, export yojana, ஏற்றுமதி திட்டம்",
    }
)
_TRADE: Lexicon[bool] = Lexicon(
    {
        True: "export, exporter, exporting, import, importer, importing, buyer, client, customer, customs, ship, shipping, shipment,"
        " freight, container, courier, invoice, payment, paid, trade, agreement, deal, fta, eu, europe, european, sell, selling,"
        " market, sample, bank, credit, insurance, broker, gst, dgft, iec, registration, निर्यात, आयात, ग्राहक, खरीदार, भुगतान, ஏற்றுமதி,"
        " இறக்குமதி, வாடிக்கையாளர், வாங்குபவர், பணம்"
    }
)
_STATEMENT = re.compile(
    r"\b(draft|prepare|create|make|write|generate|issue|fill)\b.{0,40}\b(statement|declaration)\b"
    r"|\b(statement|declaration)\b.{0,20}\b(bana|banao|banado|banaiye|chahiye|taiyar)\w*"
    r"|(स्टेटमेंट|घोषणा|डिक्लेरेशन).{0,20}(बना|तैयार|चाहिए)"
    r"|(அறிவிப்பு|ஸ்டேட்மெண்ட்|ஸ்டேட்மென்ட்|டிக்ளரேஷன்).{0,30}(தயார்|உருவாக்|எழுத|செய்|வேண்டும்|கொடு)"
)
_IMPORT = re.compile(r"\b(want|like|plan|planning|how (do|can|to|should)|can|may)\b.{0,16}\b(import|buy)\b")
_PRODUCTION = {"materials", "all_indian", "foreign_share_pct", "operations", "wholly_obtained"}
_FOR_A_DOCUMENT = {"invoice_number", "invoice_date", "place", "business_name", "importer_name"}


def speaks_of_trade(message: Message) -> bool:
    """Small models call questions such as "How do I get paid safely?" off topic."""
    return bool(_TRADE.find(message.tokens))


def wants_to_import(message: Message) -> bool:
    """Goods from the EU to India, the other direction. "I want to import yarn from China" is about an export."""
    named = {place.entry for place in message.countries}
    return bool(named) and named <= EU_CODES and bool(_IMPORT.search(message.text))


def topics_of(message: Message, facts: CaseFacts) -> list[Topic]:
    """The topics that the words name. Facts without a question ask for the whole picture: the topic "overview"."""
    if _STATEMENT.search(message.text):
        return ["statement"]
    if facts.service:
        return ["services"]
    named = dict.fromkeys(found.entry for found in _TOPICS.find(message.tokens))
    given = {name for name, value in facts if value not in (None, "", [])}
    is_statement = not message.is_question
    if given & _PRODUCTION and "origin" not in named:
        named["origin"] = None
    if (
        is_statement
        and set(named) <= {"origin"}
        and given & {"product", "hs_code", "destination", "value_eur"}
    ):
        return ["overview", *named]
    if named:
        return list(named)
    if given and given <= _FOR_A_DOCUMENT and is_statement:
        return ["statement"]  # the answer to "what is the number of your invoice?"
    return ["overview"] if given & {"product", "hs_code"} else ["general"]
