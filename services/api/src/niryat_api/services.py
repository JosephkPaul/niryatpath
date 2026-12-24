"""Everything a request may need, created once per process."""

from __future__ import annotations

from dataclasses import dataclass

from niryat_api.database.reference import load_reference
from niryat_api.database.session import Database
from niryat_api.domain.rules_engine import RulesEngine
from niryat_api.limits import Limiter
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
    limiter: Limiter

    @classmethod
    async def start(cls, settings: Settings) -> Services:
        database = Database(settings)
        if settings.migrate_on_start:
            from niryat_api.database.migrate import upgrade  # Alembic takes a while to import

            await upgrade(database)
            async with database.session() as session:
                await load_reference(session)
        products, knowledge = await build_search(settings, database, create_embedder(settings))
        limiter = Limiter(database, settings.signing_key())
        return cls(settings, database, RulesEngine(settings), products, knowledge, limiter)

    async def close(self) -> None:
        await self.engine.close()
        await self.database.close()
