"""The languages of the app, and sentences that exist in each of them."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

Language = Literal["en", "hi", "ta"]
LANGUAGES: tuple[Language, ...] = ("en", "hi", "ta")


class Text(BaseModel):
    """The same sentence in every language of the app. A missing translation falls back to English."""

    en: str
    hi: str = ""
    ta: str = ""

    def to(self, language: Language) -> str:
        chosen: str = getattr(self, language)
        return chosen or self.en

    def fill(self, **values: str | Text) -> Text:
        """Replaces {names} in every language. A value can be a ``Text`` itself, for example a product name."""

        def filled(language: Language) -> str:
            words = {key: v.to(language) if isinstance(v, Text) else v for key, v in values.items()}
            return self.to(language).format(**words)

        return Text(en=filled("en"), hi=filled("hi"), ta=filled("ta"))
