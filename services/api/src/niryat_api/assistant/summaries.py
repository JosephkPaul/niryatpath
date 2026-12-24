"""The result of a tool in one or two sentences, and the line about it in the list of work steps.

The sentences are what a reader gets without a language model, and what the model starts from. All numbers come from the
data of the tool.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from niryat_api.assistant.schemas import ToolResult
from niryat_api.assistant.understanding.places import country_name
from niryat_api.database.models import TariffLine
from niryat_api.domain import landed_cost, markets, tariffs
from niryat_api.language import Text

_MONTHS_HI = "जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर".split()
_MONTHS_TA = "ஜனவரி பிப்ரவரி மார்ச் ஏப்ரல் மே ஜூன் ஜூலை ஆகஸ்ட் செப்டம்பர் அக்டோபர் நவம்பர் டிசம்பர்".split()


# --- values -------------------------------------------------------------------------------------------------------------


def euro(amount: float) -> str:
    return f"EUR {amount:,.0f}" if amount >= 100 or amount == int(amount) else f"EUR {amount:,.2f}"


def pretty_code(code: str) -> str:
    """6109 10 00, the way tariffs print it."""
    return " ".join(part for part in (code[:4], code[4:6], code[6:8], code[8:]) if part)


def _large(amount: float) -> str:
    if amount >= 1e9:
        return f"EUR {amount / 1e9:.1f} billion"
    if amount >= 1e6:
        return f"EUR {amount / 1e6:.1f} million"
    return euro(round(amount, -3) if amount >= 1e4 else amount)


def _large_in_crore(amount: float, crore: str, lakh: str) -> str:
    """Crore (10 million) and lakh (100 thousand) are the units that Indian readers use."""
    if amount >= 1e7:
        crores = amount / 1e7
        return f"EUR {crores:,.0f} {crore}" if crores >= 100 else f"EUR {crores:.1f} {crore}"
    return f"EUR {amount / 1e5:.1f} {lakh}" if amount >= 1e5 else _large(amount)


def large_amount(amount: float) -> Text:
    return Text(
        en=_large(amount),
        hi=_large_in_crore(amount, "करोड़", "लाख"),
        ta=_large_in_crore(amount, "கோடி", "லட்சம்"),
    )


def month(day: date) -> Text:
    return Text(
        en=f"{day:%B %Y}",
        hi=f"{_MONTHS_HI[day.month - 1]} {day.year}",
        ta=f"{_MONTHS_TA[day.month - 1]} {day.year}",
    )


def _duty(text: str) -> str:
    return "0 %" if text == "Free" else text


# --- sentences ----------------------------------------------------------------------------------------------------------


def group_summary(lines: Sequence[TariffLine], name: Text, start: date) -> Text:
    """For a product group whose lines have different duties."""
    spread = tariffs.summarise(lines)
    if spread.treatment == "excluded":
        text = Text(
            en="{name}: left out of the agreement, so today's EU duty stays.",
            hi="{name}: यह समझौते से बाहर है, इसलिए EU का आज का शुल्क बना रहेगा।",
            ta="{name}: இது ஒப்பந்தத்தில் சேராது. அதனால் இன்றைய EU வரி அப்படியே இருக்கும்.",
        )
    elif spread.treatment == "duty_free":
        text = Text(
            en="{name}: free of EU duty from the first day of the agreement, which is expected to start in {month}.",
            hi="{name}: समझौते के पहले दिन से EU में कोई शुल्क नहीं। शुरुआत {month} में अपेक्षित है।",
            ta="{name}: ஒப்பந்தத்தின் முதல் நாளிலிருந்தே EU வரி இல்லை. எதிர்பார்க்கும் தொடக்கம்: {month}.",
        )
    else:
        text = Text(
            en="{name}: the duty depends on the exact 8-digit code. {free} of {lines} lines become duty-free on the first"
            " day of the agreement, which is expected to start in {month}.",
            hi="{name}: शुल्क 8 अंकों के कोड पर निर्भर है। {lines} में से {free} लाइनें समझौते के पहले दिन से शुल्क-मुक्त होंगी।"
            " शुरुआत {month} में अपेक्षित है।",
            ta="{name}: வரி உங்கள் 8 இலக்கக் குறியீட்டைப் பொறுத்தது. {lines} குறியீடுகளில் {free} குறியீடுகளுக்கு ஒப்பந்தத்தின் முதல்"
            " நாளிலிருந்தே வரி இல்லை. எதிர்பார்க்கும் தொடக்கம்: {month}.",
        )
    return text.fill(name=name, free=str(spread.free_on_day_one), lines=str(spread.lines), month=month(start))


def duty_summary(report: tariffs.SavingsResponse, name: Text) -> Text:
    later = next((y.year for y in report.years if y.saving > 0), 0)
    if report.today_eur == 0:
        text = Text(
            en="{name}: already free of EU duty today, so the agreement does not change the duty.",
            hi="{name}: आज भी EU में कोई शुल्क नहीं है, इसलिए समझौते से शुल्क में बदलाव नहीं होगा।",
            ta="{name}: இன்றே EU வரி இல்லை. அதனால் ஒப்பந்தத்தால் வரியில் மாற்றம் இல்லை.",
        )
    elif report.total_saving_eur == 0:
        text = Text(
            en="{name}: the agreement does not lower the EU duty.",
            hi="{name}: समझौते से EU शुल्क कम नहीं होगा।",
            ta="{name}: ஒப்பந்தத்தால் EU வரி குறையாது.",
        )
    elif report.first_year_saving_eur == 0:
        text = Text(
            en="{name}: the duty falls below today's level from year {later} of the agreement.",
            hi="{name}: समझौते के वर्ष {later} से शुल्क आज के स्तर से कम होगा।",
            ta="{name}: ஒப்பந்தத்தின் {later}-ஆம் ஆண்டிலிருந்து வரி இன்றைய அளவை விடக் குறையும்.",
        )
    else:
        text = Text(
            en="{name}: your buyer would save {saving} of duty on a shipment of {value} in the first year of the agreement,"
            " which is expected to start in {month}.",
            hi="{name}: समझौते के पहले वर्ष में {value} के माल पर आपके खरीदार का {saving} शुल्क बचेगा।"
            " शुरुआत {month} में अपेक्षित है।",
            ta="{name}: ஒப்பந்தத்தின் முதல் ஆண்டில் {value} மதிப்புள்ள சரக்குக்கு உங்கள் வாங்குபவருக்கு {saving} வரி மிச்சமாகும்."
            " எதிர்பார்க்கும் தொடக்கம்: {month}.",
        )
    return text.fill(
        name=name,
        later=str(later),
        saving=euro(report.first_year_saving_eur),
        value=euro(report.value_eur),
        month=month(report.entry_into_force),
    )


def requirements_summary(titles: Sequence[str]) -> Text:
    if not titles:
        return Text(
            en="We know of no special EU rules for this product besides customs.",
            hi="कस्टम के अलावा इस उत्पाद के लिए EU का कोई खास नियम हमारी सूची में नहीं है।",
            ta="சுங்கத்தைத் தவிர, இந்தப் பொருளுக்குத் தனி EU விதிகள் எங்கள் பட்டியலில் இல்லை.",
        )
    return Text(
        en="We list {count} EU rules for this product. Start with: {first}.",
        hi="हमारी सूची में इस उत्पाद के लिए EU के {count} नियम हैं। पहले यह देखें: {first}।",
        ta="இந்தப் பொருளுக்கு {count} EU விதிகள் எங்கள் பட்டியலில் உள்ளன. முதலில் பாருங்கள்: {first}.",
    ).fill(count=str(len(titles)), first=titles[0])


def has_rival(info: markets.OpportunityInfo) -> bool:
    """Below this share the reader would see 0.0 %."""
    return bool(info.top_rival) and (info.rival_share or 0) >= 0.0005


def market_summary(info: markets.OpportunityInfo) -> Text:
    """Our statistics have India and five other countries. So nobody may be called the biggest seller of all."""
    text = Text(
        en="The EU buys {total} of this a year from outside the EU, and {share} of it comes from India.",
        hi="EU हर साल बाहर से {total} का यह माल खरीदता है। भारत का हिस्सा {share} है।",
        ta="EU ஆண்டுதோறும் வெளியிலிருந்து {total} மதிப்புக்கு இதை வாங்குகிறது. இந்தியாவின் பங்கு {share}.",
    ).fill(total=large_amount(info.eu_import_eur), share=f"{info.india_share:.1%}")
    if not info.top_rival or not has_rival(info):
        return text
    rival = Text(
        en="{text} Of the five countries we compare with India, {rival} sells most: {share}.",
        hi="{text} जिन पाँच देशों से हम भारत की तुलना करते हैं, उनमें सबसे ज़्यादा {rival} बेचता है: {share}।",
        ta="{text} இந்தியாவுடன் நாங்கள் ஒப்பிடும் ஐந்து நாடுகளில் அதிகம் விற்பது {rival}: {share}.",
    )
    return rival.fill(text=text, rival=country_name(info.top_rival), share=f"{info.rival_share:.1%}")


def opportunities_summary(items: Sequence[markets.OpportunityInfo]) -> Text:
    names = Text(
        en="; ".join(item.name for item in items[:3]),
        hi="; ".join(item.name_hi or item.name for item in items[:3]),
    )
    return Text(
        en="These products are at the top of our ranking: {names}. It looks at the duty cut, the EU market and what India"
        " sells there today.",
        hi="हमारी सूची में सबसे ऊपर: {names}। इसमें शुल्क की कमी, EU का बाज़ार और वहाँ भारत की आज की बिक्री देखी जाती है।",
        ta="எங்கள் தரவரிசையில் முதலில் உள்ளவை: {names}. வரிக் குறைப்பு, EU சந்தை, அங்கே இந்தியாவின் இன்றைய விற்பனை ஆகியவற்றை"
        " இது பார்க்கிறது.",
    ).fill(names=names)


_COST_PARTS = {
    "freight_eur": Text(en="freight", hi="भाड़ा", ta="சரக்குக் கட்டணம்"),
    "insurance_eur": Text(en="insurance", hi="बीमा", ta="காப்பீடு"),
    "handling_eur": Text(en="port costs", hi="पोर्ट का खर्च", ta="துறைமுகச் செலவு"),
}


def not_included(shipment: landed_cost.LandedCostRequest) -> Text:
    """The costs that nobody told us. VAT is never part of the sum, because it is paid on its own."""
    parts = [name for field, name in _COST_PARTS.items() if not getattr(shipment, field)]
    english = [part.en for part in parts]
    return Text(
        en=" and ".join(filter(None, [", ".join(english), "import VAT"])),
        hi=", ".join([*(part.hi for part in parts), "आयात VAT"]),
        ta=", ".join([*(part.ta for part in parts), "இறக்குமதி VAT"]),
    )


def cost_summary(result: landed_cost.LandedCostResponse, shipment: landed_cost.LandedCostRequest) -> Text:
    if result.buyer_saves <= 0:
        text = Text(
            en="For your buyer in {country}, goods and duty cost {today}, and the agreement does not change that."
            " Not included: {missing}.",
            hi="खरीदार, {country}: माल और शुल्क मिलाकर {today}। समझौते से यह नहीं बदलेगा। इसमें शामिल नहीं: {missing}।",
            ta="வாங்குபவர், {country}: சரக்கும் வரியும் சேர்த்து {today}. ஒப்பந்தத்தால் இது மாறாது. இதில் சேராதவை: {missing}.",
        )
    else:
        text = Text(
            en="For your buyer in {country}, goods and duty cost {today} today and {later} under the agreement, {saved} less."
            " Not included: {missing}.",
            hi="खरीदार, {country}: माल और शुल्क मिलाकर आज {today}, समझौते के तहत {later}, यानी {saved} कम।"
            " इसमें शामिल नहीं: {missing}।",
            ta="வாங்குபவர், {country}: சரக்கும் வரியும் சேர்த்து இன்று {today}, ஒப்பந்தத்தின் கீழ் {later}. {saved} குறைவு."
            " இதில் சேராதவை: {missing}.",
        )
    return text.fill(
        missing=not_included(shipment),
        country=country_name(result.country.code),
        today=euro(result.today.landed_cost),
        later=euro(result.under_agreement.landed_cost),
        saved=euro(result.buyer_saves),
    )


# --- lines about the work -----------------------------------------------------------------------------------------------


def _duty_line(result: ToolResult) -> Text:
    if "years" not in result.data:
        return Text(
            en="EU duty: depends on your 8-digit code",
            hi="EU शुल्क: आपके 8 अंकों के कोड पर निर्भर",
            ta="EU வரி: உங்கள் 8 இலக்கக் குறியீட்டைப் பொறுத்தது",
        )
    report = tariffs.SavingsResponse.model_validate(result.data)
    today = _duty(report.gsp_duty_text if report.today_basis == "GSP" else report.normal_duty_text)
    first = _duty(report.years[0].duty_text)
    free_from = next((y.year for y in report.years if y.duty_text == "Free"), None)
    if report.today_eur == 0:
        text = Text(en="EU duty: none, already today", hi="EU शुल्क: आज भी शून्य", ta="EU வரி: இன்றே இல்லை")
    elif report.total_saving_eur == 0:
        text = Text(
            en="EU duty: {today} today, no change",
            hi="EU शुल्क: आज {today}, कोई बदलाव नहीं",
            ta="EU வரி: இன்று {today}, மாற்றம் இல்லை",
        )
    elif free_from == 1:
        text = Text(
            en="EU duty: {today} today, 0 % from the first day",
            hi="EU शुल्क: आज {today}, समझौते के पहले दिन से 0 %",
            ta="EU வரி: இன்று {today}, ஒப்பந்தத்தின் முதல் நாளிலிருந்து 0 %",
        )
    elif free_from:
        text = Text(
            en="EU duty: {today} today, 0 % from year {year}",
            hi="EU शुल्क: आज {today}, समझौते के वर्ष {year} से 0 %",
            ta="EU வரி: இன்று {today}, ஒப்பந்தத்தின் {year}-ஆம் ஆண்டிலிருந்து 0 %",
        )
    else:
        text = Text(
            en="EU duty: {today} today, {first} in year 1",
            hi="EU शुल्क: आज {today}, समझौते के वर्ष 1 में {first}",
            ta="EU வரி: இன்று {today}, ஒப்பந்தத்தின் 1-ஆம் ஆண்டில் {first}",
        )
    return text.fill(today=today, first=first, year=str(free_from))


_ORIGIN_LINES = {
    "QUALIFIES": Text(
        en="Origin: it counts as Indian", hi="मूल: भारतीय माना जाएगा", ta="தோற்றம்: இந்தியப் பொருளாகக் கருதப்படும்"
    ),
    "NEEDS_REVIEW": Text(en="Origin: still open", hi="मूल: और जाँच ज़रूरी है", ta="தோற்றம்: மேலும் சோதனை தேவை"),
    "DOES_NOT_QUALIFY": Text(
        en="Origin: it does not count as Indian yet", hi="मूल: अभी योग्य नहीं है", ta="தோற்றம்: இப்போது தகுதி இல்லை"
    ),
}


def step_line(result: ToolResult) -> Text:
    """A few words that already contain the result, for example "EU duty: 9.6 % today, 0 % from the first day"."""
    match result.tool:
        case "duty_savings":
            return _duty_line(result)
        case "check_origin":
            return _ORIGIN_LINES[result.data["verdict"]]
        case "eu_requirements":
            count = str(len(result.data["requirements"]))
            return Text(
                en="EU rules: {count} for this product", hi="EU के नियम: {count}", ta="EU விதிகள்: {count}"
            ).fill(count=count)
        case "market_position":
            info = markets.OpportunityInfo.model_validate(result.data)
            return Text(
                en="EU market: {total} a year",
                hi="EU का बाज़ार: हर साल {total}",
                ta="EU சந்தை: ஆண்டுக்கு {total}",
            ).fill(total=large_amount(info.eu_import_eur))
        case "landed_cost":
            if result.data["buyer_saves"] <= 0:
                return Text(
                    en="Total cost: the agreement does not change it",
                    hi="कुल लागत: समझौते से कोई बदलाव नहीं",
                    ta="மொத்தச் செலவு: ஒப்பந்தத்தால் மாற்றம் இல்லை",
                )
            saved = euro(result.data["buyer_saves"])
            return Text(
                en="Total cost: {saved} less for the buyer",
                hi="कुल लागत: खरीदार के लिए {saved} कम",
                ta="மொத்தச் செலவு: வாங்குபவருக்கு {saved} குறைவு",
            ).fill(saved=saved)
        case "best_opportunities":
            return Text(
                en="Compared all products by their chances in the EU",
                hi="EU में अवसर के हिसाब से सभी उत्पादों की तुलना की",
                ta="EU வாய்ப்புகளின்படி எல்லாப் பொருட்களையும் ஒப்பிட்டேன்",
            )
        case _:
            return Text(en=result.title, hi=result.title_hi, ta=result.title_ta)
