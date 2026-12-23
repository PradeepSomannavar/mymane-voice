"""PostgreSQL-backed InventoryRepository and internal-citation knowledge lookup for M2."""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from apps.agent.inventory import LeadRecord, PropertyListing
from packages.database.models import AgentConfig, KnowledgeDocument, Property, PropertyLead
from packages.database.normalize import PropertyKind, TransactionKind, normalize_locality


@dataclass(frozen=True)
class RuntimeAgentConfig:
    version: int
    greeting: str
    fallback_language: str
    office_volume: float
    voice_model: str
    voice_speaker: str
    voice_pace: float
    kannada_style: str
    personality: str
    rules: str


@dataclass(frozen=True)
class KnowledgeCitation:
    document_id: str
    title: str
    category: str
    content: str
    citation_id: str


def _to_listing(row: Property) -> PropertyListing:
    return PropertyListing(
        reference=row.reference,
        transaction=cast(TransactionKind, row.transaction),
        property_type=cast(PropertyKind, row.property_type),
        locality=row.locality,
        price_inr=row.price_inr,
        active=row.status == "active",
        updated_on=row.updated_at.date().isoformat(),
        bedrooms=row.bedrooms,
        area_sqft=row.area_sqft,
        dimensions=row.dimensions,
        parking=row.parking,
        lift=row.lift,
        deposit_inr=row.deposit_inr,
    )


class PostgresInventory:
    """Implements InventoryRepository against dedicated PostgreSQL, excluding withdrawn rows."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def search_rentals(
        self, locality: str, bedrooms: int, max_monthly_inr: int
    ) -> list[PropertyListing]:
        loc = normalize_locality(locality)
        with self._session_factory() as db:
            rows = db.scalars(
                select(Property).where(
                    Property.status == "active",
                    Property.transaction == "rent",
                    Property.locality_normalized == loc,
                    Property.bedrooms == bedrooms,
                    Property.price_inr <= max_monthly_inr,
                )
            ).all()
            return [_to_listing(row) for row in rows]

    def search_sales(
        self,
        locality: str,
        property_type: PropertyKind | None,
        max_inr: int,
        bedrooms: int | None = None,
    ) -> list[PropertyListing]:
        loc = normalize_locality(locality)
        with self._session_factory() as db:
            stmt = select(Property).where(
                Property.status == "active",
                Property.transaction == "buy",
                Property.locality_normalized == loc,
                Property.price_inr <= max_inr,
            )
            if property_type is not None:
                stmt = stmt.where(Property.property_type == property_type)
            if bedrooms is not None and bedrooms > 0:
                stmt = stmt.where(Property.bedrooms == bedrooms)
            return [_to_listing(row) for row in db.scalars(stmt).all()]

    def search_leases(
        self,
        locality: str,
        property_type: PropertyKind | None,
        max_monthly_inr: int,
    ) -> list[PropertyListing]:
        loc = normalize_locality(locality)
        with self._session_factory() as db:
            stmt = select(Property).where(
                Property.status == "active",
                Property.transaction == "lease",
                Property.locality_normalized == loc,
                Property.price_inr <= max_monthly_inr,
            )
            if property_type is not None:
                stmt = stmt.where(Property.property_type == property_type)
            return [_to_listing(row) for row in db.scalars(stmt).all()]

    def search_knowledge(self, query: str) -> list[KnowledgeCitation]:
        """Return matching active policies/FAQs with internal citation IDs."""
        terms = [t for t in query.casefold().split() if t]
        if not terms:
            return []
        with self._session_factory() as db:
            docs = db.scalars(
                select(KnowledgeDocument).where(KnowledgeDocument.active.is_(True))
            ).all()
            return [
                KnowledgeCitation(
                    document_id=doc.id,
                    title=doc.title,
                    category=doc.category,
                    content=doc.content,
                    citation_id=f"knowledge:{doc.id}:{doc.title}",
                )
                for doc in docs
                if any(
                    term in doc.title.casefold() or term in doc.content.casefold() for term in terms
                )
            ]

    def load_active_config(self) -> RuntimeAgentConfig | None:
        """Load the latest active AI configuration revision from PostgreSQL, if any."""
        with self._session_factory() as db:
            row = db.scalar(
                select(AgentConfig)
                .where(AgentConfig.active.is_(True))
                .order_by(AgentConfig.version.desc())
            )
            if row is None:
                return None
            return RuntimeAgentConfig(
                version=row.version,
                greeting=row.greeting,
                fallback_language=row.fallback_language,
                office_volume=row.office_volume,
                voice_model=row.voice_model,
                voice_speaker=row.voice_speaker,
                voice_pace=row.voice_pace,
                kannada_style=row.kannada_style,
                personality=row.personality,
                rules=row.rules,
            )

    def save_lead(self, lead: LeadRecord, *, source_room: str = "") -> str:
        """Persist a captured buyer/seller/lessor lead into PostgreSQL."""
        with self._session_factory() as db:
            row = PropertyLead(
                intent=lead.intent,
                property_type=lead.property_type,
                locality=lead.locality,
                amount_inr=lead.amount_inr,
                raw_expression=lead.raw_expression,
                bedrooms=lead.bedrooms,
                source_room=source_room,
                status="new",
            )
            db.add(row)
            db.commit()
            return row.id
