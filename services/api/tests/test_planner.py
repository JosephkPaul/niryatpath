"""What the app understands without a language model, and how it checks what a model says it understood."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any, cast

import pytest
from langchain_core.language_models import BaseChatModel
from niryat_api.assistant.case import Case, CaseFacts, Topic
from niryat_api.assistant.planner import ModelPlanner, RulePlanner
from niryat_api.assistant.schemas import Plan, Reading, ReadMaterial
from niryat_api.assistant.understanding.facts import Reader
from niryat_api.evaluation.understanding import load_sentences

TODAY = date(2026, 12, 22)
NOTHING = Case()
SHIRTS = Case(product="cotton t-shirt", hs_code="610910")
BAGS = Case(product="leather bags", hs_code="420221", all_indian=False)


def _understood(facts: CaseFacts) -> dict[str, Any]:
    """The facts in a short form: materials as "yarn < CN"."""
    found = facts.model_dump(mode="json", exclude_defaults=True, exclude={"materials"})
    if facts.materials:
        found["materials"] = [f"{m.name} < {m.country or m.origin}" for m in facts.materials]
    return found


# fmt: off
ENGLISH: list[tuple[Case, str, dict[str, Any]]] = [
    (NOTHING, "cotton t-shirts to Hamburg, 50000 euro", {"product": "cotton t-shirts", "destination": "DE", "value_eur": 50000.0}),
    (NOTHING, "I make cotton t-shirts with yarn from China and ship them to Rotterdam",
     {"product": "cotton t-shirts", "destination": "NL", "materials": ["yarn < CN"], "all_indian": False, "operations": ["OTHER_SUBSTANTIAL"]}),
    (NOTHING, "leather bags with zips and buttons from China",
     {"product": "leather bags", "materials": ["zip < CN", "button < CN"], "all_indian": False}),
    (NOTHING, "gold jewellery made in Jaipur, gold from Dubai",
     {"product": "gold jewellery", "materials": ["gold < AE"], "all_indian": False, "operations": ["OTHER_SUBSTANTIAL"], "place": "Jaipur"}),
    (NOTHING, "I export basmati rice, 20 tonnes, to Italy", {"product": "basmati rice", "destination": "IT", "net_weight_kg": 20000.0}),
    (NOTHING, "I grow turmeric myself, my buyer is from Germany", {"product": "turmeric", "destination": "DE", "wholly_obtained": True}),
    (NOTHING, "What certificates do I need for tea?", {"product": "tea"}),
    (NOTHING, "Is there duty on haldi?", {"product": "haldi"}),
    (NOTHING, "When does the agreement start?", {}),
    (NOTHING, "steel bottles, 2.5 lakh rupees, 4 tonnes to Spain", {"product": "steel bottles", "value_eur": 2530.0, "destination": "ES", "net_weight_kg": 4000.0}),
    (SHIRTS, "we knit and stitch in Tiruppur", {"operations": ["KNITTING_OR_CROCHETING", "MAKING_UP"], "place": "Tiruppur"}),
    (SHIRTS, "we only sew, the fabric is from Bangladesh", {"operations": ["MAKING_UP"], "materials": ["fabric < BD"], "all_indian": False}),
    (SHIRTS, "we don't knit, we buy fabric from Surat and only stitch", {"operations": ["MAKING_UP"], "materials": ["fabric < india"]}),
    (SHIRTS, "Can I use Chinese fabric for my shirts?", {"product": "shirts", "materials": ["fabric < CN"], "all_indian": False}),
    (SHIRTS, "everything is Indian", {"all_indian": True}),
    (SHIRTS, "all materials are from India, nothing imported", {"all_indian": True}),
    (SHIRTS, "our company is Lotus Knits Pvt Ltd", {"business_name": "Lotus Knits Pvt Ltd"}),
    (NOTHING, "our company is Lotus Knits Pvt Ltd", {"business_name": "Lotus Knits Pvt Ltd"}),
    (NOTHING, "we knit and stitch in Tiruppur", {"operations": ["KNITTING_OR_CROCHETING", "MAKING_UP"], "place": "Tiruppur"}),
    (NOTHING, "raw cashew nuts from Ghana, we roast them",
     {"product": "cashew nuts", "materials": ["cashew nuts < GH"], "all_indian": False}),
    (NOTHING, "we make car parts in Pune", {"product": "car parts", "operations": ["OTHER_SUBSTANTIAL"], "place": "Pune"}),
    (SHIRTS, "no import duty please", {}),
    (SHIRTS, "which label does it need?", {}),
    (SHIRTS, "what about leather bags?", {"product": "leather bags"}),
    (BAGS, "zips and buttons", {"materials": ["zip < other", "button < other"], "all_indian": False}),
    (BAGS, "buckles from china", {"materials": ["buckle < CN"], "all_indian": False}),
    (BAGS, "30 percent", {"foreign_share_pct": 30.0}),
]
HINDI: list[tuple[Case, str, dict[str, Any]]] = [
    (NOTHING, "मैं सूती टी-शर्ट बनाता हूँ, जर्मनी भेजना है, पचास हज़ार यूरो",
     {"product": "cotton t-shirt", "destination": "DE", "value_eur": 50000.0, "operations": ["OTHER_SUBSTANTIAL"]}),
    (NOTHING, "कॉटन टी शर्ट हैम्बर्ग", {"product": "cotton t-shirt", "destination": "DE"}),
    (NOTHING, "हल्दी खुद उगाते हैं", {"product": "turmeric", "wholly_obtained": True}),
    (NOTHING, "चमड़े के बैग, ज़िप चीन से", {"product": "leather bag", "materials": ["zip < CN"], "all_indian": False}),
    (NOTHING, "दो टन हल्दी नीदरलैंड", {"product": "turmeric", "destination": "NL", "net_weight_kg": 2000.0}),
    (NOTHING, "बासमती चावल इटली भेजना है", {"product": "basmati rice", "destination": "IT"}),
    (NOTHING, "समझौता कब से लागू है?", {}),
    (SHIRTS, "बुनाई और सिलाई हम खुद करते हैं", {"operations": ["KNITTING_OR_CROCHETING", "MAKING_UP"]}),
    (SHIRTS, "धागा चीन से आता है", {"materials": ["yarn < CN"], "all_indian": False}),
    (SHIRTS, "चीनी धागा इस्तेमाल करते हैं", {"materials": ["yarn < CN"], "all_indian": False}),
    (SHIRTS, "सब कुछ भारत का है", {"all_indian": True}),
    (SHIRTS, "हम कुछ भी विदेश से नहीं मंगाते", {"all_indian": True}),
    (SHIRTS, "केवल सिलाई करते हैं, कपड़ा बांग्लादेश का है", {"operations": ["MAKING_UP"], "materials": ["fabric < BD"], "all_indian": False}),
    (BAGS, "ज़िप और बटन", {"materials": ["zip < other", "button < other"], "all_indian": False}),
    (NOTHING, "mera leather bag ka business hai, Italy ko bhejna hai", {"product": "leather bag", "destination": "IT"}),
    (SHIRTS, "hum sirf silai karte hain, kapda china se aata hai", {"operations": ["MAKING_UP"], "materials": ["fabric < CN"], "all_indian": False}),
    (SHIRTS, "sab kuch indian hai", {"all_indian": True}),
    (NOTHING, "चीनी धागा इस्तेमाल करते हैं", {"materials": ["yarn < CN"], "all_indian": False}),
    (SHIRTS, "हम धागा भी खुद बनाते हैं, बुनाई भी और सिलाई भी",
     {"operations": ["SPINNING", "KNITTING_OR_CROCHETING", "MAKING_UP"]}),
    (NOTHING, "haldi Germany bhejna hai, 500 kilo", {"product": "haldi", "destination": "DE", "net_weight_kg": 500.0}),
    (NOTHING, "मुझे स्टील की बोतल फ्रांस भेजनी है", {"product": "steel bottle", "destination": "FR"}),
    (NOTHING, "kaju Vietnam se mangate hain, yahan pack karke Germany bhejte hain",
     {"product": "kaju", "destination": "DE", "materials": ["kaju < VN"], "all_indian": False, "operations": ["PACKING"]}),
    (NOTHING, "लकड़ी का फर्नीचर बनाते हैं, डेनमार्क से पूछताछ आई है", {"product": "furniture", "destination": "DK", "operations": ["OTHER_SUBSTANTIAL"]}),
    (NOTHING, "झींगा, दस टन, स्पेन", {"product": "shrimp", "destination": "ES", "net_weight_kg": 10000.0}),
]
TAMIL: list[tuple[Case, str, dict[str, Any]]] = [
    (NOTHING, "இரண்டாயிரம் கிலோ மஞ்சள் நெதர்லாந்துக்கு", {"product": "turmeric", "destination": "NL", "net_weight_kg": 2000.0}),
    (NOTHING, "காட்டன் டி ஷர்ட் ஜெர்மனிக்கு ஐம்பதாயிரம் யூரோ", {"product": "cotton t-shirt", "destination": "DE", "value_eur": 50000.0}),
    (NOTHING, "தோல் பைகள் இத்தாலிக்கு", {"product": "leather bag", "destination": "IT"}),
    (NOTHING, "பாஸ்மதி அரிசிக்கு வரி எவ்வளவு", {"product": "basmati rice"}),
    (NOTHING, "இறாலை நாங்களே வளர்க்கிறோம்", {"product": "shrimp prawn", "wholly_obtained": True}),
    (NOTHING, "ஒப்பந்தம் எப்போது தொடங்கும்?", {}),
    (NOTHING, "தேயிலை பிரான்சுக்கு, ஐந்து டன்", {"product": "tea", "destination": "FR", "net_weight_kg": 5000.0}),
    (NOTHING, "மஞ்சள் நாங்களே பயிரிடுகிறோம்", {"product": "turmeric", "wholly_obtained": True}),
    (NOTHING, "ஸ்டீல் பாட்டில் ஸ்பெயினுக்கு அனுப்ப வேண்டும்", {"product": "steel bottle", "destination": "ES"}),
    (SHIRTS, "நூல் சீனாவிலிருந்து வாங்குகிறோம்", {"materials": ["yarn < CN"], "all_indian": False}),
    (SHIRTS, "நெசவு செய்து தைக்கிறோம்", {"operations": ["KNITTING_OR_CROCHETING", "MAKING_UP"]}),
    (SHIRTS, "எல்லாமே இந்தியாவில் வாங்கியது", {"all_indian": True}),
    (SHIRTS, "நாங்கள் வெளிநாட்டிலிருந்து எதுவும் வாங்குவதில்லை", {"all_indian": True}),
    (SHIRTS, "துணி வாங்கி தைக்கிறோம்", {"operations": ["MAKING_UP"], "materials": ["fabric < unknown"]}),
    (SHIRTS, "துணி பங்களாதேஷிலிருந்து வருகிறது", {"materials": ["fabric < BD"], "all_indian": False}),
    (SHIRTS, "நாங்கள் தைப்பது மட்டும்", {"operations": ["MAKING_UP"]}),
    (BAGS, "ஜிப் மட்டும் சைனாவிலிருந்து வருகிறது", {"materials": ["zip < CN"], "all_indian": False}),
    (BAGS, "ஜிப்பும் பட்டனும்", {"materials": ["zip < other", "button < other"], "all_indian": False}),
    (BAGS, "ஜிப்பும் பக்கிளும் சைனாலருந்து வருது", {"materials": ["zip < CN", "buckle < CN"], "all_indian": False}),
    (SHIRTS, "துணி வெளியில வாங்கி தைக்கிறோம், துணி சைனா", {"materials": ["fabric < CN"], "all_indian": False, "operations": ["MAKING_UP"]}),
    (SHIRTS, "எல்லா பொருளும் இந்தியாவுல தான் வாங்குறோம்", {"all_indian": True}),
    (BAGS, "முப்பது சதவீதம்", {"foreign_share_pct": 30.0}),
    (NOTHING, "தோல் பைகள், ஜிப் சீனாவிலிருந்து", {"product": "leather bag", "materials": ["zip < CN"], "all_indian": False}),
]
# fmt: on


@pytest.mark.parametrize(
    ("case", "words", "expected"),
    [*ENGLISH, *HINDI, *TAMIL],
    ids=lambda value: value if isinstance(value, str) else "",
)
def test_a_few_words_are_enough(case: Case, words: str, expected: dict[str, Any]) -> None:
    assert _understood(Reader(words, case, TODAY).facts()) == expected


def test_the_table_covers_all_three_languages() -> None:
    assert len(ENGLISH) >= 20
    assert len(HINDI) >= 20
    assert len(TAMIL) >= 20


@pytest.mark.parametrize(
    ("case", "words", "topic"),
    [
        (NOTHING, "T-shirts", "overview"),
        (NOTHING, "How much duty is there on tea?", "duty"),
        (NOTHING, "What does my buyer pay in total for 5 tonnes of tea?", "cost"),
        (NOTHING, "which certificates for tea?", "requirements"),
        (NOTHING, "when does the agreement start?", "general"),
        (SHIRTS, "we knit and stitch", "origin"),
        (SHIRTS, "make an export plan", "plan"),
        (SHIRTS, "prepare the statement on origin", "statement"),
        (NOTHING, "हल्दी पर शुल्क कितना है", "duty"),
        (SHIRTS, "क्या यह योग्य है?", "origin"),
        (SHIRTS, "मूल घोषणा बनाइए", "statement"),
        (NOTHING, "தேயிலைக்கு வரி எவ்வளவு?", "duty"),
        (SHIRTS, "இது தகுதி பெறுமா?", "origin"),
        (SHIRTS, "தோற்ற அறிவிப்பு தயார் செய்யுங்கள்", "statement"),
    ],
)
async def test_what_the_user_wants(case: Case, words: str, topic: Topic) -> None:
    assert (await RulePlanner().plan(words, [], case)).topics == [topic]


# --- the model and its referee ------------------------------------------------------------------------------------------


def _reading(**said: Any) -> Reading:
    empty: dict[str, Any] = {
        "product": "",
        "topics": ["general"],
        "buyer_country": "",
        "amount": 0,
        "currency": "",
        "weight_kg": 0,
        "materials": [],
        "all_indian": False,
        "searches": [],
        "off_topic": False,
    }
    return Reading.model_validate(empty | said)


async def _plan_with_model(words: str, reading: Reading, case: Case = NOTHING) -> Plan:
    class Model:
        def with_structured_output(self, *_: Any, **__: Any) -> Model:
            return self

        async def ainvoke(self, _: Any) -> Reading:
            return reading

    planner = ModelPlanner(cast(BaseChatModel, Model()), RulePlanner())
    return await planner.plan(words, [], case)


async def _with_model(words: str, reading: Reading, case: Case = NOTHING) -> CaseFacts:
    return (await _plan_with_model(words, reading, case)).facts


async def test_a_word_from_the_product_list_does_not_make_a_question_about_trade() -> None:
    unrelated = await _plan_with_model("who won the cricket match?", _reading(off_topic=True))
    assert unrelated.off_topic
    assert unrelated.topics == ["general"]
    assert unrelated.facts == CaseFacts()


async def test_the_model_cannot_call_a_message_with_trade_facts_unrelated() -> None:
    trade = await _plan_with_model("cricket bats to Hamburg, 5000 euro", _reading(off_topic=True))
    assert not trade.off_topic
    assert trade.facts.destination == "DE"


async def test_the_model_names_products_that_no_list_knows() -> None:
    facts = await _with_model("we do bidri work for Hamburg", _reading(product="bidriware metal handicrafts"))
    assert facts.product == "bidriware metal handicrafts"
    assert facts.destination == "DE"


async def test_numbers_of_the_model_need_support_in_the_message() -> None:
    invented = _reading(product="turmeric", amount=99999, currency="EUR", weight_kg=750)
    facts = await _with_model("haldi for my buyer in Berlin", invented)
    assert facts.value_eur is None
    assert facts.net_weight_kg is None


async def test_a_weight_is_not_taken_for_money() -> None:
    reading = _reading(product="shrimp", amount=10, currency="EUR", weight_kg=10000)
    facts = await _with_model("இறால் பத்து டன் ஸ்பெயினுக்கு", reading)
    assert (facts.value_eur, facts.net_weight_kg) == (None, 10_000)


async def test_the_same_material_in_two_languages_counts_once() -> None:
    reading = _reading(product="tablets", materials=[ReadMaterial(name="API", country="CN")])
    facts = await _with_model("paracetamol tablets, the active ingredient comes from China", reading)
    assert [m.name for m in facts.materials] == ["active ingredient"]


async def test_a_country_of_the_model_needs_support_too() -> None:
    reading = _reading(product="leather bags", materials=[ReadMaterial(name="mirror work", country="CN")])
    facts = await _with_model("leather bags with mirror work", reading)
    assert [(m.name, m.origin) for m in facts.materials] == [("mirror work", "unknown")]


async def test_the_model_cannot_declare_everything_indian() -> None:
    facts = await _with_model("does my shirt qualify?", _reading(product="shirt", all_indian=True), SHIRTS)
    assert facts.all_indian is None


def test_the_measured_sentences_can_be_read() -> None:
    sentences = load_sentences(Path(__file__).parents[3] / "evals" / "understanding.yaml")
    assert len(sentences) >= 24
    for sentence in sentences:
        assert set(sentence.facts) <= set(CaseFacts.model_fields)
