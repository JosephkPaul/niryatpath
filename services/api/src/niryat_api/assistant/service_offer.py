"""What the agreement offers somebody who sells a service. The notes ``data/knowledge/25`` to ``27`` explain it.

The conditions for staff come from Appendix 8-A-2 of the agreement, "Computer and related services (CPC 84)". Other
services have other lists, so for them this only says what holds for every service.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from niryat_api.assistant.case import ServiceKind
from niryat_api.assistant.schemas import Fact, ToolResult
from niryat_api.assistant.summaries import month
from niryat_api.assistant.understanding.places import country_name
from niryat_api.language import Text

#: Countries that may first test if their own market needs IT staff from India.
_MAY_TEST = frozenset({"AT", "CY", "CZ", "LT", "RO", "SK"})
_NO_LIMIT = "The list names no extra limit"

_SUMMARY: dict[Literal["it", "other"], Text] = {
    "it": Text(
        en="Yes, the agreement also covers IT services. A service has no customs duty, so you need no HS code and no origin"
        " check. Once the agreement applies, no EU country may ask you to open an office there before you serve its clients from"
        " India, and your staff can work at a client's site for up to 12 months under conditions.",
        hi="हाँ, समझौता IT सेवाओं पर भी लागू है। सेवा पर सीमा शुल्क नहीं लगता, इसलिए HS कोड और मूल की जाँच की ज़रूरत नहीं है।"
        " समझौता लागू होने के बाद कोई EU देश यह शर्त नहीं रख सकता कि भारत से सेवा देने से पहले आप वहाँ दफ़्तर खोलें। शर्तों के साथ"
        " आपके कर्मचारी ग्राहक के यहाँ 12 महीने तक काम कर सकेंगे।",
        ta="ஆம், ஒப்பந்தம் IT சேவைகளுக்கும் பொருந்தும். சேவைக்குச் சுங்க வரி இல்லை. அதனால் HS குறியீடும் தோற்றச் சோதனையும்"
        " தேவையில்லை. ஒப்பந்தம் தொடங்கிய பிறகு, இந்தியாவிலிருந்து சேவை செய்யும் முன் அங்கே அலுவலகம் திறக்க வேண்டும் என்று எந்த EU"
        " நாடும் கேட்க முடியாது. நிபந்தனைகளுடன் உங்கள் ஊழியர்கள் வாடிக்கையாளர் இடத்தில் 12 மாதங்கள் வரை வேலை செய்யலாம்.",
    ),
    "other": Text(
        en="Yes, the agreement also covers most services. A service has no customs duty, so you need no HS code and no origin"
        " check. What the EU promises depends on the kind of service and the country. My notes have the exact conditions only"
        " for IT services, so check the EU's lists for yours before you rely on them.",
        hi="हाँ, समझौता ज़्यादातर सेवाओं पर भी लागू है। सेवा पर सीमा शुल्क नहीं लगता, इसलिए HS कोड और मूल की जाँच की ज़रूरत नहीं"
        " है। EU क्या वादा करता है, यह सेवा और देश पर निर्भर है। मेरे नोट्स में पूरी शर्तें केवल IT सेवाओं की हैं, इसलिए अपनी सेवा के"
        " लिए EU की सूचियाँ देखें।",
        ta="ஆம், ஒப்பந்தம் பெரும்பாலான சேவைகளுக்கும் பொருந்தும். சேவைக்குச் சுங்க வரி இல்லை. அதனால் HS குறியீடும் தோற்றச்"
        " சோதனையும் தேவையில்லை. EU என்ன உறுதி அளிக்கிறது என்பது சேவையையும் நாட்டையும் பொறுத்தது. என் குறிப்புகளில் IT"
        " சேவைகளுக்கு மட்டுமே முழு நிபந்தனைகள் உள்ளன. உங்கள் சேவைக்கு EU-வின் பட்டியல்களைப் பாருங்கள்.",
    ),
}
#: The notes that prove the sentences above.
_NOTES = {
    "it": ["services#1", "services#3", "staff-in-the-eu#1"],
    "other": ["services#1", "services#2", "staff-in-the-eu#6"],
}


def _limit_for_staff(country: str) -> str:
    if country in _MAY_TEST:
        return "The country may first test if its own market needs the service"
    if country == "DK":
        return "For more than three months, the country may first test if its own market needs the service"
    if country == "FI":
        return "The person must show special knowledge of the service"
    return _NO_LIMIT


def _facts(kind: Literal["it", "other"], country: str) -> list[Fact]:
    if kind == "other":
        return [
            Fact(label="Where to look", value="EU lists in Annexes 8-A, 8-E and 8-F of the agreement"),
            Fact(
                label="Not covered",
                value="Film and television, most air transport, river transport, government purchases (Article 8.1)",
            ),
        ]
    facts = [
        Fact(
            label="Work from India",
            value="No office in the EU needed. The EU's lists name no limit for computer services (Article 8.4)",
        ),
        Fact(
            label="Staff at the client",
            value="Up to 12 months. One year with your firm, three years of experience and a degree (Appendix 8-A-2)",
        ),
    ]
    if country:
        limit = _limit_for_staff(country)
        facts.append(Fact(label=f"IT staff in {country_name(country).en}", value=f"{limit} (Appendix 8-A-2)"))
    return facts


def service_offer(kind: ServiceKind, country: str, start: date, *, is_in_force: bool = False) -> ToolResult:
    known: Literal["it", "other"] = kind or "other"
    summary, since = _SUMMARY[known], month(start).en
    english = summary.en
    if known == "it" and country and (limit := _limit_for_staff(country)) != _NO_LIMIT:
        english += f" For IT staff in {country_name(country).en}: {limit[0].lower()}{limit[1:]}."
    facts = [
        *_facts(known, country),
        Fact(
            label="Still needed",
            value="Visa and work permit, EU data protection, VAT rules of the client's country",
        ),
        Fact(label="Start", value=since if is_in_force else f"Not in force yet, expected {since}"),
    ]
    return ToolResult(
        tool="service_offer",
        title="IT services under the agreement" if known == "it" else "Services under the agreement",
        summary=english,
        summary_hi=summary.hi,
        summary_ta=summary.ta,
        facts=facts,
        data={"kind": known, "based_on": _NOTES[known]},
    )
