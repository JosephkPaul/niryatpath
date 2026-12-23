"""Everything a request may need, created once per process."""

from __future__ import annotations

from dataclasses import dataclass, field

from niryat_api.database.migrate import upgrade
from niryat_api.database.reference import load_reference
from niryat_api.database.session import Database
from niryat_api.domain.rules_engine import RulesEngine
from niryat_api.limits import TokenBucket, guest_bucket
from niryat_api.search.build import build_search
from niryat_api.search.embedding import create_embedder
from niryat_api.search.knowledge import KnowledgeSearch
from niryat_api.search.products import ProductSearch
from niryat_api.settings import Settings


@dataclass
class Services:
    settings: Settings
    database: Database
    engine: RulesEngine
    products: ProductSearch
    knowledge: KnowledgeSearch
    sign_in_limit: TokenBucket = field(default_factory=lambda: TokenBucket(per_minute=6, burst=8))
    guest_limit: TokenBucket = field(init=False)

    def __post_init__(self) -> None:
        self.guest_limit = guest_bucket(self.settings.guest_question_limit)

    @classmethod
    async def start(cls, settings: Settings) -> Services:
        database = Database(settings)
        if settings.migrate_on_start:
            await upgrade(database)
            async with database.session() as session:
                await load_reference(session)
        products, knowledge = await build_search(settings, database, create_embedder(settings))
        return cls(settings, database, RulesEngine(settings), products, knowledge)

    async def close(self) -> None:
        await self.engine.close()
        await self.database.close()
