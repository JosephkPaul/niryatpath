"""The Statement on Origin inside the conversation.

It is a legal declaration. So it needs a passed origin check, the user sees the complete draft, and nothing is saved
before they say yes.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from typing import Any

from langgraph.runtime import Runtime
from langgraph.types import interrupt
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from niryat_api.assistant.case import Case, CaseFacts, NextQuestion, merge
from niryat_api.assistant.interview import (
    ask_product,
    ask_statement_details,
    examine_origin,
    production,
)
from niryat_api.assistant.replies import DETAILS
from niryat_api.assistant.schemas import ToolResult
from niryat_api.assistant.state import (
    Context,
    State,
    answer,
    asked_in,
    case_of,
    plain,
    question_of,
    say,
    step,
)
from niryat_api.assistant.summaries import step_line
from niryat_api.assistant.wording import NEEDS_AN_ANSWER, PARTS, UNAVAILABLE, failed_parts
from niryat_api.database.models import Business, Product
from niryat_api.domain import statements
from niryat_api.errors import AppError
from niryat_api.language import Text

_TEXT: dict[str, Text] = {
    "sign_in": Text(
        en="Please open the app first. A Statement on Origin belongs to your business.",
        hi="कृपया पहले ऐप खोलें। मूल घोषणा आपके व्यवसाय से जुड़ी है।",
        ta="முதலில் ஆப்பைத் திறங்கள். தோற்ற அறிவிப்பு உங்கள் நிறுவனத்துக்கு உரியது.",
    ),
    "check_first": Text(
        en="The statement is a legal declaration. So I first check that your product counts as Indian.",
        hi="मूल घोषणा एक कानूनी दस्तावेज़ है। इसलिए पहले मैं जाँचता हूँ कि आपका उत्पाद भारतीय माना जाता है या नहीं।",
        ta="தோற்ற அறிவிப்பு ஒரு சட்டபூர்வ ஆவணம். அதனால் உங்கள் பொருள் இந்தியப் பொருளாகக் கருதப்படுமா என்று முதலில் சோதிக்கிறேன்.",
    ),
    "not_possible": Text(
        en="I cannot prepare the statement yet. It is a legal declaration, and your product has not passed the origin check."
        " The card shows what is missing.",
        hi="मैं मूल घोषणा अभी तैयार नहीं कर सकता। यह एक कानूनी दस्तावेज़ है और आपके उत्पाद ने मूल की जाँच अभी पास नहीं की है। क्या कमी है, यह"
        " कार्ड में लिखा है।",
        ta="தோற்ற அறிவிப்பை இப்போது தயாரிக்க முடியாது. இது ஒரு சட்டபூர்வ ஆவணம், உங்கள் பொருள் தோற்றச் சோதனையில் இன்னும் தகுதி பெறவில்லை."
        " என்ன குறை என்பது கார்டில் உள்ளது.",
    ),
    "details": Text(
        en="Your product passed the origin check, so I can prepare the statement. One detail is still missing.",
        hi="आपके उत्पाद ने मूल की जाँच पास कर ली है, इसलिए मैं मूल घोषणा तैयार कर सकता हूँ। बस एक जानकारी चाहिए।",
        ta="உங்கள் பொருள் தோற்றச் சோதனையில் தகுதி பெற்றது. அதனால் அறிவிப்பைத் தயாரிக்கலாம். இன்னும் ஒரு விவரம் தேவை.",
    ),
    "next_detail": Text(
        en="Thank you. For the statement I need one more detail.",
        hi="धन्यवाद। मूल घोषणा के लिए एक और जानकारी चाहिए।",
        ta="நன்றி. அறிவிப்புக்கு இன்னும் ஒரு விவரம் தேவை.",
    ),
    "approval": Text(
        en="The draft is ready. Please check every line. I only save it if you say yes.",
        hi="ड्राफ़्ट तैयार है। कृपया हर पंक्ति जाँचें। आपके हाँ कहने पर ही मैं इसे सहेजूँगा।",
        ta="வரைவு தயார். ஒவ்வொரு வரியையும் சரிபாருங்கள். நீங்கள் சம்மதித்தால் மட்டுமே சேமிப்பேன்.",
    ),
    "saved": Text(
        en="I saved Statement on Origin {number}. You can open and print it under “Documents”.",
        hi="मूल घोषणा {number} सहेज दी गई है। आप इसे “दस्तावेज़” में खोलकर प्रिंट कर सकते हैं।",
        ta="தோற்ற அறிவிப்பு {number} சேமிக்கப்பட்டது. அதை “ஆவணங்கள்” பகுதியில் திறந்து அச்சிடலாம்.",
    ),
    "saved_as_guest": Text(
        en="I saved Statement on Origin {number}. Create a free account, so that you can still open it later.",
        hi="मूल घोषणा {number} सहेज दी गई है। मुफ़्त खाता बनाएँ, ताकि आप इसे बाद में भी खोल सकें।",
        ta="தோற்ற அறிவிப்பு {number} சேமிக்கப்பட்டது. இலவசக் கணக்கை உருவாக்குங்கள், அப்போது பிறகும் அதைத் திறக்கலாம்.",
    ),
    "cancelled": Text(
        en="I did not save the statement. Tell me what to change, and I prepare it again.",
        hi="मैंने मूल घोषणा नहीं सहेजी। क्या बदलना है बताइए, मैं इसे फिर से तैयार कर दूँगा।",
        ta="அறிவிப்பைச் சேமிக்கவில்லை. எதை மாற்ற வேண்டும் என்று சொல்லுங்கள், மீண்டும் தயாரிக்கிறேன்.",
    ),
}
APPROVAL = _TEXT["approval"]
_PASSED = Text(
    en="Origin check passed: {name}", hi="मूल की जाँच पास: {name}", ta="தோற்றச் சோதனையில் தகுதி: {name}"
)
_SAVED = Text(en="Saved: {number}", hi="सहेजा: {number}", ta="சேமிக்கப்பட்டது: {number}")
_DRAFTED = Text(
    en="Prepared the draft of your statement", hi="मूल घोषणा का ड्राफ़्ट बनाया", ta="அறிவிப்பின் வரைவைத் தயாரித்தேன்"
)
#: What the origin check looks at. None of it may be a guess of ours when the user signs a declaration.
_PRODUCTION = ("materials", "all_indian", "foreign_share_pct", "operations", "wholly_obtained")


@dataclass(frozen=True, slots=True)
class _Checked:
    """A case that may get a statement, or the reason why not."""

    case: Case
    product: Product | None = None
    result: ToolResult | None = None
    question: NextQuestion | None = None

    @property
    def has_passed(self) -> bool:
        return self.product is not None or self.case.verdict == "QUALIFIES"


async def _saved_product(
    session: AsyncSession, business: Business | None, case: Case, offered: NextQuestion | None
) -> Product | None:
    """The newest product of the user that passed the check: the one of this conversation, or any if none was named.

    ``offered`` lists the products that fit the user's words. If one of them is saved, nobody has to choose.
    """
    codes = [choice.facts.hs_code for choice in offered.choices] if offered else []
    if case.hs_code:
        codes = [case.hs_code[:6]]
    if business is None or (case.product and not codes):
        return None
    query = select(Product).where(Product.business_id == business.id, Product.last_verdict == "QUALIFIES")
    if codes:
        query = query.where(or_(*(Product.code.startswith(code) for code in codes)))
    found: Product | None = await session.scalar(query.order_by(Product.updated_at.desc()).limit(1))
    return found


def _from_product(case: Case, product: Product) -> Case:
    if case.hs_code:
        return case
    found = CaseFacts(product=product.name, hs_code=product.code[:8])
    return merge(case, found, "found").model_copy(update={"product_name": Text(en=product.name)})


def _with_profile(case: Case, business: Business | None) -> Case:
    """What the user said in the conversation wins, because it is about this one document."""
    if business is None:
        return case
    profile = {"business_name": business.name, "business_address": business.address, "iec": business.iec}
    missing = {name: value for name, value in profile.items() if value and not getattr(case, name)}
    return merge(case, CaseFacts.model_validate(missing), "found")


async def _check(
    context: Context, case: Case, product: Product | None, offered: NextQuestion | None
) -> _Checked:
    if not case.hs_code and product is None:
        return _Checked(case, question=offered or ask_product())
    is_given = not any(case.known_from.get(name) == "assumed" for name in _PRODUCTION)
    if case.verdict == "QUALIFIES" and is_given:
        return _Checked(case)
    has_new_facts = any(name in case.known_from for name in _PRODUCTION)
    if product is not None and not has_new_facts:
        return _Checked(_from_product(case, product), product)
    finding = await examine_origin(context.services, context.toolbox, case)
    return _Checked(finding.case or case, result=finding.result, question=finding.question)


def _exporter(case: Case, business: Business | None) -> Business:
    """The business as this document names it. It is not part of the session, so nothing is saved with it."""
    return Business(
        id=business.id if business else uuid.uuid4(),
        name=case.business_name,
        iec=case.iec,
        address=case.business_address,
    )


def _request(case: Case, product: Product | None) -> statements.StatementRequest:
    criterion = product.last_criterion if product else case.criterion
    return statements.StatementRequest(
        product_description=product.name if product else case.product_name.en or case.product,
        hs_code=case.hs_code[:6],
        criterion="WO" if criterion == "WO" else "PSR",
        invoice_number=case.invoice_number,
        invoice_date=case.invoice_date or date.today(),
        importer_name=case.importer_name,
        importer_address=case.importer_address,
        # Article 3.2(3): materials of the EU count as Indian. The buyer's customs office has to know that.
        uses_eu_materials=product is None and any(m.origin == "eu" for m in case.materials),
        place=case.place,
        statement_date=date.today(),
        product_id=product.id if product else None,
    )


async def _own_business(session: AsyncSession, user_id: uuid.UUID, case: Case) -> Business:
    """The profile of the user, completed with what the conversation added. A guest gets one now."""
    business: Business | None = await session.scalar(select(Business).where(Business.owner_id == user_id))
    if business is None:
        business = Business(owner_id=user_id, name=case.business_name, iec="", address="")
        session.add(business)
    business.iec = business.iec or case.iec
    business.address = business.address or case.business_address
    await session.flush()
    return business


async def _own_product(session: AsyncSession, business: Business, case: Case) -> Product:
    """Keeps the facts behind the declaration, because customs may ask for them years later."""
    checked = production(case)
    assert checked is not None  # noqa: S101 - the case has a code
    materials = [material.model_dump(mode="json") for material in checked.materials]
    query = select(Product).where(
        Product.business_id == business.id,
        Product.code == case.hs_code[:8],
        Product.last_verdict == "QUALIFIES",
    )
    for known in await session.scalars(query):
        if known.materials == materials and known.operations == checked.operations:
            return known  # an earlier statement was about the same recipe
    product = Product(
        business_id=business.id,
        name=case.product_name.en or case.product,
        code=case.hs_code[:8],
        destination=case.destination or "DE",
        last_verdict="QUALIFIES",
        last_criterion=case.criterion or "PSR",
        **checked.model_dump(
            include={"ex_works_price", "fob_price", "net_weight_kg", "rule_id", "operations"}
        ),
        materials=materials,
    )
    session.add(product)
    await session.flush()
    return product


async def _save(
    context: Context, case: Case, request: statements.StatementRequest
) -> statements.StatementInfo:
    async with context.services.database.session() as session:
        business = await _own_business(session, uuid.UUID(context.user_id), case)
        if request.product_id is None:
            product = await _own_product(session, business, case)
            request = request.model_copy(update={"product_id": product.id})
        start = context.services.settings.entry_into_force
        return await statements.save_statement(session, business, request, start, _exporter(case, business))


async def statement(state: State, runtime: Runtime[Context]) -> dict[str, Any]:
    """Checks origin, asks for one missing detail at a time, drafts, and then stops until the user decides."""
    context, case = runtime.context, case_of(state)
    language, offered = state["language"], question_of(state)

    def reply(key: str, outcome: str = "clarify", **extra: Any) -> dict[str, Any]:
        return answer(_TEXT[key].to(language), outcome, state, **extra)

    if not context.user_id:
        return reply("sign_in")
    step("statement", PARTS["statement"], "active")
    async with context.services.database.session() as session:
        business = await session.scalar(
            select(Business).where(Business.owner_id == uuid.UUID(context.user_id))
        )
        product = await _saved_product(session, business, case, offered)
    try:
        checked = await _check(context, case, product, offered)
    except AppError:
        line = step("statement", UNAVAILABLE.fill(part=PARTS["origin"]), "failed")
        return {**answer(failed_parts(["origin"]).to(language), "fallback", state), "steps": [line]}

    case, results = checked.case, [checked.result] if checked.result else []
    for result in results:
        say("result", **result.model_dump(mode="json"))
    known: dict[str, Any] = {"case": case.model_dump(mode="json"), "results": plain(results)}
    if checked.question:
        line = step("statement", NEEDS_AN_ANSWER)
        return {**known, "steps": [line], **reply("check_first", question=checked.question)}
    if not checked.has_passed:
        line = step("statement", step_line(results[0]))
        return {**known, "steps": [line], **reply("not_possible", results=results)}

    case = _with_profile(case, business)
    known["case"] = case.model_dump(mode="json")
    if question := ask_statement_details(case):
        asked = asked_in(state)
        key = "next_detail" if asked and asked.id in DETAILS else "details"
        line = step(
            "statement", _PASSED.fill(name=case.product_name if case.product_name.en else case.product)
        )
        return {**known, "steps": [line], **reply(key, results=results, question=question)}

    request = _request(case, checked.product)
    async with context.services.database.session() as session:
        content = await statements.draft_content(
            session, _exporter(case, business), request, context.services.settings.entry_into_force
        )
    line = step("statement", _DRAFTED)
    say("case", case=known["case"])
    # The first run ends here. After the decision LangGraph runs this node again from its start, up to this line.
    decision = interrupt(
        {
            "kind": "statement",
            "content": content.model_dump(mode="json"),
            "case": known["case"],
            "steps": [line],
        }
    )
    if not decision.get("approved"):
        return {**known, "steps": [line], **reply("cancelled", "answered")}
    saved = await _save(context, case, request)
    line = step("statement", _SAVED.fill(number=saved.content.number))
    key = "saved_as_guest" if context.is_guest else "saved"
    text = _TEXT[key].fill(number=saved.content.number).to(language)
    # The next statement is about another invoice.
    known["case"] = case.model_copy(update={"invoice_number": "", "invoice_date": None}).model_dump(
        mode="json"
    )
    return {**known, "steps": [line], **answer(text, "answered", state, statement_id=str(saved.id))}
