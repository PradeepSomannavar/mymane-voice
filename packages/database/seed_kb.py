"""Idempotent seed for MyMane's verified public business profile in knowledge_documents.

Only confirmed facts from MyMane's knowledge base are seeded here; TBD legal/SOP topics
(such as B-khata to A-khata steps) are intentionally omitted so Dhvani routes them to staff.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from packages.database.models import KnowledgeDocument

DEFAULT_KNOWLEDGE_DOCS: tuple[dict[str, str], ...] = (
    {
        "title": "Office Hours and Contact",
        "category": "faq",
        "content": (
            "MyMane (Zameendeko Tech Ventures) operates Monday to Friday 9 am to 6 pm, "
            "Saturday 9 am to 2 pm, and is closed on Sunday. Website: mymane.in. "
            "Instagram: mymane.in_belagavi. Registered office is in Bailhongal, Belagavi district; "
            "the Belagavi team currently operates remotely while setting up an office."
        ),
    },
    {
        "title": "Cities and Areas Served",
        "category": "faq",
        "content": (
            "MyMane serves Belagavi and Hubballi (expanded to Hubballi in May 2026). "
            "Belagavi areas with active listings include Anjaneya Nagar, Bhagyanagar, "
            "Chidambar Nagar, Chougalewadi, Ganeshpur, Hanuman Nagar, Joshi Mal, Kakati Road, "
            "Khade Bazar, Lingaraj College Road, Majagaon, Navage, Ramteerth Nagar, "
            "Sadashiv Nagar, Shastri Nagar, Tilakwadi, Yellur / Yermal, and near Gogte Institute (GIT)."
        ),
    },
    {
        "title": "Services and Property Types",
        "category": "brochure",
        "content": (
            "MyMane handles independent houses, flats and apartments, villas, residential plots, "
            "shops, office space, commercial plots and buildings, and PG (paying guest) rooms. "
            "Services cover property search, negotiation, documentation support, and home loans "
            "from search through key handover."
        ),
    },
    {
        "title": "Fees and Brokerage Policy",
        "category": "policy",
        "content": (
            "Do not quote brokerage, commission, or listing fees on the call. "
            "Inform the caller that a MyMane team member will share exact fee details directly."
        ),
    },
)


def seed_default_knowledge(session_factory: sessionmaker[Session]) -> int:
    """Insert missing default MyMane knowledge documents. Returns count newly inserted."""
    inserted = 0
    with session_factory() as db:
        for item in DEFAULT_KNOWLEDGE_DOCS:
            exists = db.scalar(
                select(KnowledgeDocument).where(KnowledgeDocument.title == item["title"])
            )
            if exists is None:
                db.add(
                    KnowledgeDocument(
                        title=item["title"],
                        category=item["category"],
                        content=item["content"],
                        active=True,
                    )
                )
                inserted += 1
        db.commit()
    return inserted
