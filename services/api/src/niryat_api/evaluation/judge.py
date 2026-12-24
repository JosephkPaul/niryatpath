"""A language model reads each answer and says what is not supported.

Patterns find a missing number, but not a wrong sentence such as "you already save this today". A judge finds those.
It costs money and is never perfect, so it is optional, and people should read a sample of its verdicts.
"""

from __future__ import annotations

from typing import Literal, cast

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from niryat_api.assistant.schemas import Answer

Grade = Literal[1, 2, 3, 4, 5]

JUDGE = """\
You check the work of an assistant for Indian exporters. You get a question, the evidence and the answer.
Judge only with the evidence, not with your own knowledge.

- A claim is unsupported if the evidence does not say it or says something else. Pay attention to time: a duty rate that
  starts with the agreement does not apply today.
- General advice such as "ask a customs broker" needs no evidence.
- Be strict with facts and generous with style.
"""


class Verdict(BaseModel):
    unsupported_claims: list[str] = Field(description="Every claim without support, as a short quote")
    answers_the_question: Grade = Field(
        description="1 = misses the question, 5 = answers it directly and fully"
    )
    easy_to_understand: Grade = Field(description="1 = confusing, 5 = clear for a busy business owner")

    @property
    def is_faithful(self) -> bool:
        return not self.unsupported_claims


async def judge(model: BaseChatModel, question: str, answer: Answer) -> Verdict | None:
    evidence = [result.as_text() for result in answer.results]
    evidence += [f"[{source.number}] {source.heading}\n{source.text}" for source in answer.sources]
    text = "<evidence>\n{}\n</evidence>\n<question>\n{}\n</question>\n<answer>\n{}\n</answer>".format(
        "\n\n".join(evidence), question, answer.text
    )
    strict = model.with_structured_output(Verdict, method="json_schema")
    return cast(Verdict | None, await strict.ainvoke([SystemMessage(JUDGE), HumanMessage(text)]))
