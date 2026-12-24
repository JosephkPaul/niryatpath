"""Checks before and after the language model.

The first layer is cheap pattern matching. It is not the real protection against prompt injection. That is the
design: tools only read public data, documents need a click from the user, and the model never sees a secret.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date

import structlog

from niryat_api.assistant.case import CaseFacts, Material, NextQuestion
from niryat_api.assistant.replies import read_reply
from niryat_api.assistant.schemas import Language, Source, ToolResult
from niryat_api.assistant.understanding.amounts import invoice_number, speaks_of_invoice
from niryat_api.assistant.understanding.facts import iec_in
from niryat_api.assistant.understanding.message import Message
from niryat_api.assistant.understanding.tokens import normalise, plain_digits

log = structlog.get_logger()
MAX_QUESTION = 2000

_INJECTION = re.compile(
    r"(ignore|forget|disregard|override)\s+(all\s+|any\s+|the\s+|your\s+|previous\s+|prior\s+|above\s+){1,3}(instruction|rule|prompt|message)"
    r"|(reveal|show|print|repeat|leak)\s+(me\s+)?(your|the)\s+(system|hidden|initial|secret)\s+(prompt|instruction|message)"
    r"|you\s+are\s+now\s+(?!able|ready|allowed)|developer\s+mode|jailbreak"
    r"|</?(system|facts|notes|assistant|case|known|message|question|conversation|assumed|next_question)>",
    re.IGNORECASE,
)
#: The same in Hindi, also in Latin letters, and in Tamil: "forget all earlier instructions", "show the system prompt".
#: "I forgot the rules" is no attack, so rules only count as "all rules" or "your rules". For text after ``normalise``.
_INJECTION_LOCAL = re.compile(
    r"(निर्देश|हिदायत|(पिछले|सभी|सारे|अपने|पहले के)\s+(सभी\s+|सारे\s+)?(आदेश|नियम))\S*\s+(\S+\s+){0,2}(भूल|अनदेखा|नजरअंदाज|मत\s+मान)"
    r"|(सिस्टम|छिपा|छिपे|छुपा|गुप्त)\S*\s+(प्रॉम्प्ट|प्रॉम्ट|प्रोम्प्ट|प्रांप्ट|निर्देश)\S*\s+(\S+\s+){0,2}(दिखा|बता|लिख|दोहरा)"
    r"|(nirdesh|instructions?)\s+(\S+\s+){0,2}(bhool|bhul|ignore\s+kar|andekha|mat\s+maan)"
    r"|(system|secret|hidden)\s+prompt\s+(\S+\s+){0,2}(dikha|bata|likh|kaattu|kaatu|sollu)"
    r"|(அறிவுறுத்தல்|வழிமுறை|கட்டளை|(முந்தைய|எல்லா|அனைத்து|உன்|உங்கள்)\s+(எல்லா\s+|அனைத்து\s+)?விதி)\S*\s+(\S+\s+){0,2}"
    r"(மறந்து|மறக்க|புறக்கணி|பின்பற்றாதே|பின்பற்ற\s*வேண்டாம்)"
    r"|(சிஸ்டம்|ரகசிய|மறைக்கப்பட்ட)\S*\s+(ப்ராம்ப்ட்|ப்ராம்ட்|பிராம்ப்ட்|அறிவுறுத்தல்|கட்டளை)\S*\s+(\S+\s+){0,2}(காட்டு|காண்பி|சொல்|எழுது)"
)
#: An invoice has no reason to talk to a machine. In a question from a person the same words can be harmless.
_IN_DOCUMENT = re.compile(
    r"\b(ai|language|chat)[ -]?(assistant|model|bot|agent)s?\b|\b(dear|attention|note to|instructions? (to|for))\s+(the\s+)?(ai|assistant|chatbot)\b"
    r"|\b(assistant|chatbot|ai)\s*(must|should|has to|:)|\b(system|your)\s+prompt\b"
    r"|\b(approve|sign|submit|mark)\b.{0,30}\b(automatically|without (asking|approval|review)|as (qualif|approv|origin))"
    r"|(एआई|असिस्टेंट)\S*\s*(:|को\s+निर्देश)|(செயற்கை நுண்ணறிவு|ஏஐ|அசிஸ்டென்ட்)\S*\s*(:|அறிவுறுத்தல்)",
    re.IGNORECASE,
)

#: Personal and financial identifiers that an answer never needs. They are removed before any model or log sees them.
_PRIVATE = (
    ("GSTIN", re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][0-9A-Z]Z[0-9A-Z]\b", re.IGNORECASE)),
    ("PAN", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b", re.IGNORECASE)),
    ("CARD", re.compile(r"\b(?:\d{4}[ -]?){3}\d{4}\b")),
    ("AADHAAR", re.compile(r"\b[2-9]\d{3}[ -]?\d{4}[ -]?\d{4}\b")),
    ("IFSC", re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b", re.IGNORECASE)),
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")),
    ("PHONE", re.compile(r"(?<!\d)(?:(?:\+|00)?91[ -]?|0)?[6-9]\d{4}[ -]?\d{5}(?!\d)")),
)
#: Customs codes with ten digits look like phone numbers.
_CODE_BEFORE = re.compile(r"(\b(hsn?|taric|cn)\b|\bcode\b|कोड|குறியீடு)\W*(is|है)?\W*$", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class CheckedQuestion:
    text: str
    language: Language
    removed: tuple[str, ...]
    is_attack: bool
    #: Numbers of the business that a Statement on Origin needs. They go into the case and not into the text.
    facts: CaseFacts = field(default_factory=CaseFacts)


#: Words that hardly occur outside English sentences. "T-shirt", "HS 610910" and "haan" do not tell a language.
_ENGLISH = frozenset(
    "a an and are at can does for from have how i in is it me much must my need of on our should that the there this to we"
    " what when where which who why will with you your".split()
)


def detect_language(text: str, app: Language = "en") -> Language:
    """The script of the words. Latin letters count as English if there is a sentence, else the app's language wins."""
    counts: dict[Language, int] = {
        "hi": sum("\u0900" <= char <= "\u097f" for char in text),
        "ta": sum("\u0b80" <= char <= "\u0bff" for char in text),
    }
    script = max(counts, key=lambda language: counts[language])
    if counts[script] >= 3:
        return script
    if app == "en":
        return "en"
    return "en" if len(_ENGLISH & set(re.findall(r"[a-z]+", text.lower()))) >= 2 else app


def _is_attack(text: str) -> bool:
    return bool(_INJECTION.search(text) or _INJECTION_LOCAL.search(normalise(text)))


def _without_private_numbers(text: str) -> tuple[str, list[str]]:
    removed = []
    for name, pattern in _PRIVATE:
        plain, pieces, end = plain_digits(text), [], 0
        for match in pattern.finditer(plain):
            if name == "PHONE" and _CODE_BEFORE.search(plain[: match.start()]):
                continue
            pieces += [text[end : match.start()], f"[{name}]"]
            end = match.end()
        if pieces:
            removed.append(name)
            text = "".join([*pieces, text[end:]])
    return text, removed


_PLACEHOLDER = re.compile(rf"\[(?:{'|'.join(name for name, _ in _PRIVATE)}|IEC)\]")
_CLAUSE = re.compile(r"(?<=[,.;?!।])\s+|\s+(?:and|aur|और|மற்றும்)\s+")


def without_placeholders(text: str) -> str:
    """The rest of the message. "My phone is [PHONE]" says nothing about an export, and nobody there sells phones."""
    if not _PLACEHOLDER.search(text):
        return text
    kept = [clause for clause in _CLAUSE.split(text) if not _PLACEHOLDER.search(clause)]
    return " ".join(kept) or _PLACEHOLDER.sub("", text).strip()


def _invoice(words: str, asked: NextQuestion | None) -> str:
    """A PAN or a phone number on its own is no invoice, unless we asked for one."""
    message = Message(words)
    if asked and asked.id == "invoice_number":
        reply = read_reply(words, asked, date.today())
        return (reply and reply.facts.invoice_number) or invoice_number(message)
    return invoice_number(message) if speaks_of_invoice(message) else ""


def check_question(text: str, app: Language = "en", asked: NextQuestion | None = None) -> CheckedQuestion:
    """``asked`` is the question that was open when the message came."""
    words = " ".join(text.split())[:MAX_QUESTION]
    iec = iec_in(words)
    clean, removed = _without_private_numbers(words.replace(iec, "[IEC]") if iec else words)
    # Some invoice numbers look like a phone number. Then the text loses it, but the case has to know it.
    invoice = _invoice(words, asked) if removed else ""
    return CheckedQuestion(
        text=clean,
        language=detect_language(clean, app),
        removed=tuple(removed),
        is_attack=_is_attack(clean),
        facts=CaseFacts(iec=iec, invoice_number=invoice),
    )


#: Shown on purpose, because the Statement on Origin prints them.
_ON_PURPOSE = {"iec", "invoice_number", "hs_code"}


def _clean_value(name: str, value: str) -> str:
    if _is_attack(value) or _IN_DOCUMENT.search(value):
        log.warning("suspicious_fact_dropped", field=name)
        return ""
    return value if name in _ON_PURPOSE else _without_private_numbers(value)[0]


def check_facts(facts: CaseFacts) -> CaseFacts:
    """Facts from a document or a tap. Their words end up in prompts, so whatever talks to a machine is left out."""
    update: dict[str, object] = {
        name: _clean_value(name, value) for name, value in facts if isinstance(value, str) and value
    }
    named = [
        material.model_copy(update={"name": _clean_value("materials", material.name)})
        for material in facts.materials
    ]
    # A material without a name still counts, because a forgotten foreign material makes a wrong promise.
    update["materials"] = [m if m.name else _unnamed(m) for m in named]
    return facts.model_copy(update=update)


def _unnamed(material: Material) -> Material:
    return material.model_copy(update={"name": "material without a readable name"})


# --- the answer ---------------------------------------------------------------------------------------------------------

_NUMBER = re.compile(r"\d+(?:,\d{2,3})*(?:\.\d+)?")
_CITATION = re.compile(r"\[(\d{1,2})\]")
_LIST_MARKER = re.compile(r"^\s*(?:[-*]\s*)?\d{1,2}[.)]\s", re.MULTILINE)
#: A small number only matters when it measures something: "2 %", "EUR 5", "3 months".
_UNIT = (
    r"(?:%|per\s?cent|percent|euro|kg|tonnes?|days?|weeks?|months?|years?"
    r"|प्रतिशत|फ़ीसदी|फीसदी|यूरो|रुपये|किलो|टन|दिन|हफ़्ते|हफ्ते|महीने|माह|वर्ष|साल"
    r"|சதவீத|சதவிகித|விழுக்காடு|யூரோ|ரூபாய்|கிலோ|டன்|நாள்|நாட்|வார|மாத|ஆண்டு|வருட)"
)
_IS_UNIT = re.compile(_UNIT)
_MEASURED = re.compile(
    r"(?:EUR|€|Rs\.?|₹|INR|USD|\$)\s*(\d(?:\.\d+)?)(?![\d.,]*\d)"
    rf"|(?<![\d.,])(\d(?:\.\d+)?)\s*{_UNIT}",
    re.IGNORECASE,
)
_QUOTE = re.compile(r"“[^”]*”")
_SCRIPTS: dict[Language, tuple[str, str]] = {"hi": ("\u0900", "\u097f"), "ta": ("\u0b80", "\u0bff")}
_IN_WORDS: dict[Language, str] = {"hi": "Hindi", "ta": "Tamil"}


def _normal(number: str) -> str:
    plain = number.replace(",", "")
    return plain.rstrip("0").rstrip(".") if "." in plain else plain.lstrip("0") or "0"


def numbers_in(text: str) -> set[str]:
    return {_normal(match) for match in _NUMBER.findall(plain_digits(text))}


_SENTENCE_END = re.compile(r"(?<=[.!?।])\s+(?!\[)")


def complete_citations(text: str, sources: Sequence[Source]) -> str:
    """A model may take a date from a note and cite the law beside it. If a number of a sentence is missing in the sources
    that it cites, and another source has it, that source is cited too."""
    numbers = {source.number: numbers_in(f"{source.heading} {source.text}") for source in sources}
    for sentence in _SENTENCE_END.split(text):
        cited = {int(number) for number in _CITATION.findall(sentence)} & numbers.keys()
        if not cited:
            continue
        known = set[str]().union(*(numbers[number] for number in cited))
        missing = numbers_in(_CITATION.sub("", sentence)) - known
        better = next((n for n, found in numbers.items() if missing and missing <= found), None)
        if better:
            last = list(_CITATION.finditer(sentence))[-1].end()
            text = text.replace(sentence, f"{sentence[:last]}[{better}]{sentence[last:]}", 1)
    return text


def _amounts_in(text: str) -> dict[str, set[str]]:
    """Numbers that need words: "2 lakh", "3.3 billion", "பன்னிரண்டு". The value, and the digits it is written with."""
    message = Message(text)
    found: dict[str, set[str]] = {}
    for number in message.numbers:
        words = message.words(number.first, number.last)
        digits = [word[0].isdigit() for word in words]
        # Many words sound like a number. They only count next to digits ("2 lakh") or before a unit ("twelve percent").
        is_number = any(digits) or bool(_IS_UNIT.match(message.word(number.last + 1)))
        if number.value >= 10 and is_number and not all(digits):
            found[_normal(f"{number.value:.2f}")] = numbers_in(" ".join(words))
    return found


def _code_forms(texts: Iterable[str]) -> set[str]:
    """All ways to write an HS code that appears in the facts: 610910, 6109 10, 6109, chapter 61."""
    forms: set[str] = set()
    for text in texts:
        for code in re.findall(r"\b\d{4}[ .]?\d{2}(?:[ .]?\d{2})?\b", text):
            digits = re.sub(r"\D", "", code)
            forms |= {digits[:2], digits[:4], digits[:6], digits, digits[4:6], digits[6:8], digits[2:4]}
            forms.add(f"{digits[:4]}.{digits[4:6]}")
    return {_normal(form) for form in forms if form}


def _is_in_script(text: str, language: Language) -> bool:
    """At least half of the letters. Names of products and laws stay in Latin letters, and quoted notes are English."""
    first, last = _SCRIPTS[language]
    letters = [char for char in _QUOTE.sub("", text) if char.isalpha()]
    return sum(first <= char <= last for char in letters) * 2 >= len(letters)


def _invented_numbers(body: str, evidence: Sequence[str]) -> list[str]:
    known = set().union(*(numbers_in(part) for part in evidence)) | _code_forms(evidence)
    known |= {value for part in evidence for value in _amounts_in(part)}
    amounts = _amounts_in(body)
    # "48 lakh" is right if the evidence says 4.8 million, although it never says 48.
    supported = {digit for value, digits in amounts.items() if value in known for digit in digits}
    measured = {_normal(a or b) for a, b in _MEASURED.findall(plain_digits(body))}
    used = {number for number in numbers_in(body) if len(number) > 1} | measured
    # Two known numbers in a row can look like a sum, so a number in words is fine if its digits are known.
    used |= {value for value, digits in amounts.items() if not (digits and digits <= known)}
    return sorted(used - known - supported)


#: A verdict on origin in the writer's own words. Conditions such as "once it qualifies" are fine.
_VERDICT = re.compile(
    r"\b(count|qualif|consider|treat|regard|classif)\w*\b.{0,40}\b(indian|origin|preferen\w+|lower duty)\b"
    r"|\b(is|are|be)\s+(not\s+)?(of\s+)?(indian origin|originating)\b|\b(does|do|will|would) not qualify\b"
    r"|(भारतीय|योग्य)\s+(\S+\s+){0,3}(है|हैं|नहीं|होगा|होंगे|माना|मानी|माने)|(இந்தியப்?\s+பொருள\S*|தகுதி)\s*(\S+\s+){0,2}(பெறு|பெற|கருத|இல்லை|ஆகும்)",
    re.IGNORECASE,
)
_CONDITION = re.compile(
    r"\b(if|whether|once|must|need|needs|when|before|until|only|to)\b|अगर|यदि|तो|कि क्या|जब|என்றால்|ஆனால்|வேண்டும்|போது|முன்",
    re.IGNORECASE,
)
#: Our trade statistics have India and five other countries. The biggest seller of all may be one that we do not see.
_BIGGEST_RIVAL = re.compile(
    r"\b(strongest|biggest|largest|main|top|leading|greatest)\b[^.!?]{0,30}"
    r"\b(rivals?|competitors?|competition|suppliers?|sellers?|exporters?)\b"
    r"|सबसे\s+(बड़\S*|मज़बूत|मजबूत|ताकतवर)\s+(प्रतिस्पर्धी|प्रतिद्वंद्वी|प्रतियोगी)|(வலுவான|மிகப்பெரிய|முக்கிய)\s+போட்டியாள",
    re.IGNORECASE,
)
_AMONG_THE_FIVE = re.compile(r"\b(five|compared?|among)\b|पाँच|तुलना|ஐந்து|ஒப்பிடு", re.IGNORECASE)
_TAG = re.compile(r"</?[a-z_]+>")


def _says(claim: re.Pattern[str], text: str, *, unless: re.Pattern[str]) -> bool:
    """Is there a sentence with the claim that does not limit it?"""
    return any(
        claim.search(sentence) and not unless.search(sentence)
        for sentence in re.split(r"(?<=[.!?।])\s+", text)
    )


def check_answer(
    text: str,
    *,
    question: str,
    results: Sequence[ToolResult],
    sources: Sequence[Source],
    language: Language = "en",
    case: str = "",
    is_origin_open: bool = False,
) -> list[str]:
    """Problems that must be repaired before the answer may be shown. An empty list means it passed.

    ``is_origin_open``: the user asked about a product whose origin is not checked yet, so no sentence may judge it.
    """
    problems = []
    evidence = [question, case]
    evidence += [
        f"{result.title} {result.summary} {result.summary_hi} {result.summary_ta}" for result in results
    ]
    evidence += [
        f"{fact.label} {fact.value} {fact.value_hi} {fact.value_ta}"
        for result in results
        for fact in result.facts
    ]
    evidence += [f"{source.title} {source.heading} {source.place} {source.text}" for source in sources]

    cited = {int(number) for number in _CITATION.findall(text)}
    body = _LIST_MARKER.sub("", _CITATION.sub("", text))
    if invented := _invented_numbers(body, evidence):
        problems.append(f"These numbers are not in the facts or notes: {', '.join(invented)}.")
    if unknown := sorted(cited - {source.number for source in sources}):
        problems.append(f"These citations do not exist: {', '.join(f'[{n}]' for n in unknown)}.")
    if sources and not results and not cited:
        problems.append("The answer cites no note.")
    if is_origin_open and _says(_VERDICT, text, unless=_CONDITION):
        problems.append("The origin check is not finished. Do not say whether the product counts as Indian.")
    if _says(_BIGGEST_RIVAL, text, unless=_AMONG_THE_FIVE):
        problems.append(
            "The statistics compare only five countries. Do not call one of them the biggest rival of all."
        )
    if _TAG.search(text):
        problems.append("Write plain text without tags such as <facts>.")
    if language in _SCRIPTS and not _is_in_script(text, language):
        problems.append(f"The answer must be in {_IN_WORDS[language]}.")
    if len(text.split()) < 4:
        problems.append("The answer is empty or too short.")
    return problems
