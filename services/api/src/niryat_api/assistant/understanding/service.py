"""Finds out if somebody sells a service. There is no duty and no origin rule for a service, so it is no product."""

from __future__ import annotations

import re

from niryat_api.assistant.case import ServiceKind
from niryat_api.assistant.understanding.lexicon import Lexicon
from niryat_api.assistant.understanding.message import Message

#: These words name a service wherever they stand.
_CLEAR: Lexicon[ServiceKind] = Lexicon(
    {
        "it": "it service, it company, it firm, it business, it consulting, it consultancy, it consultant, it solution,"
        " it outsourcing, it professional, it engineer, it freelancer, ites, saas, computer service,"
        " software service, software development, software developer, software engineer, software company, software firm,"
        " software export, software exporter, software business, software programming, software house, software solution, software testing, software project,"
        " custom software, web development, web developer, web design, web designer, website development, website design,"
        " app development, app developer, mobile app, cloud service, data processing, data entry, data analytics,"
        " cyber security service, आईटी सेवा, आईटी सेवाएं, सॉफ्टवेयर सेवा, सॉफ्टवेयर डेवलपमेंट, மென்பொருள் சேவை, ஐடி சேவை",
        "other": "call centre, call center, bpo, kpo, outsourcing, back office, accounting service, bookkeeping, tax advice,"
        " legal service, law firm, consulting service, consulting firm, consulting company, consultancy, management consulting,"
        " engineering service, architecture service, architecture firm, design service, graphic design, graphic designer,"
        " interior design, interior designer, digital marketing, marketing agency, advertising agency, translation service,"
        " content writing, transcription, video editing, animation studio, online class, online course, online tuition,"
        " online teaching, online coaching, yoga class, music class, dance class, language class, travel agency, tour operator, staffing, recruitment agency, financial service,"
        " logistics service, repair service, medical tourism, telemedicine, professional service, business service",
    }
)
#: Professions. They only count if the user speaks of their own work, not in "Shall I ask a consultant?".
_PROFESSIONS: Lexicon[ServiceKind] = Lexicon(
    {
        "it": "programmer, coder",
        "other": "consultant, freelancer, architect, engineer, accountant, lawyer, translator, designer, nurse, doctor, teacher,"
        " tutor, trainer, photographer",
    }
)
_IS_ONE = re.compile(r"\b(i am|we are|i work as|we work as|my name is|i'm)\b")
#: "IT" in capital letters is no "it", unless somebody writes everything in capital letters.
_IT = re.compile(r"\bIT\b (?=[A-Za-z])")
_SOFTWARE = re.compile(
    r"\b(sell|selling|export|exporting|make|making|build|building|develop|developing|create|creating|design|designing|write)\b"
    r" (\w+ ){0,2}(software|apps?|websites?)\b|^(\w+ )?(software|apps?|websites?)( \w+)?$"
)
_SERVICE = re.compile(
    r"\b(sell|selling|offer|offering|provide|providing|export|exporting|deliver|delivering)\b[^.?!]{0,40}\bservices?\b"
    r"|\b(my|our) (\w+ )?services?\b|^services?$"
)


def service_in(message: Message, *, sells_goods: bool = False) -> ServiceKind:
    """The kind of service that the user sells, or nothing. Engineers who sell pumps sell goods."""
    text, original = message.text, message.original
    if _SOFTWARE.search(text.strip()) or (_IT.search(original) and not original.isupper()):
        return "it"
    found = [*_CLEAR.find(message.tokens)]
    if _IS_ONE.search(text) and not sells_goods:
        found += _PROFESSIONS.find(message.tokens)
    kinds = {match.entry for match in found if match.first not in message.denied}
    if (
        not kinds
        and _SERVICE.search(text.strip())
        and (message.is_about_the_speaker or not message.is_question)
    ):
        kinds = {"other"}
    return "it" if "it" in kinds else "other" if kinds else ""
