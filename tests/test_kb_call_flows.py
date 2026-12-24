"""Tests for MyMane Knowledge Base 3-flow call design, PG/Hubballi normalization, and 3-min pacing."""

from __future__ import annotations

import asyncio
from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from apps.agent.behavior import pacing_cue
from apps.agent.pg_inventory import PostgresInventory
from apps.agent.trial import TrialActions
from packages.database.models import Base, PropertyLead, StaffTask
from packages.database.normalize import normalize_locality, normalize_property_type
from packages.database.seed_kb import DEFAULT_KNOWLEDGE_DOCS, seed_default_knowledge


def _setup_db(tmp_path: Path):
    db_file = tmp_path / "kb_flows.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def test_belagavi_hubballi_and_pg_normalization():
    assert normalize_locality("Hubli") == "hubballi"
    assert normalize_locality("ಹುಬ್ಬಳ್ಳಿ") == "hubballi"
    assert normalize_locality("Ramteerth Nagar") == "ramteerth nagar"
    assert normalize_locality("Near Gogte Institute") == "git"
    # Any spoken Belagavi/Hubballi locality outside the alias table is preserved verbatim.
    assert normalize_locality("Khasbag") == "khasbag"
    assert normalize_property_type("PG") == "pg"
    assert normalize_property_type("paying guest") == "pg"
    assert normalize_property_type("ಪೀಜಿ") == "pg"


def test_under_3_minute_pacing_guardrail():
    assert pacing_cue(0.0) == ""
    assert pacing_cue(95.0) == ""
    soft = pacing_cue(130.0)
    assert "over 2 minutes" in soft
    assert "closing" in soft.lower()
    hard = pacing_cue(165.0)
    assert "3-minute" in hard
    assert "Do not ask new questions" in hard


def test_flow1_qualify_seeker_and_flow3_info_callback_persist_cleanly(tmp_path: Path):
    session_factory = _setup_db(tmp_path)
    repo = PostgresInventory(session_factory)
    room = "kb-flow-room-01"

    actions = TrialActions(
        repository=repo,
        lead_sink=lambda lead: repo.save_lead(lead, source_room=room),
        knowledge_lookup=repo.search_knowledge,
        task_sink=lambda kind, summary="": repo.save_staff_task(
            kind, source_room=room, summary=summary
        ),
    )

    # Flow 1: Seeker looking for a 30x40 plot in Hubballi with timeline and WhatsApp opt-in.
    res1 = asyncio.run(
        actions.qualify_seeker(
            intent="buy",
            property_type="plot",
            locality="Hubballi",
            budget_inr=2_500_000,
            raw_budget="25 lakh",
            size_text="30x40",
            timeline="within 3 months",
            whatsapp_opt_in=True,
            caller_name="Kiran",
        )
    )
    assert "Qualification saved" in res1

    # Flow 3: Unanswered legal/khata SOP logs callback with caller's exact question.
    res3 = asyncio.run(
        actions.info_callback(
            topic="B khata to A khata",
            caller_question="How do I convert my B khata site to A khata in Belagavi?",
            caller_name="Kiran",
        )
    )
    assert "Callback logged" in res3

    with session_factory() as db:
        lead = db.scalar(select(PropertyLead).where(PropertyLead.source_room == room))
        assert lead is not None
        assert lead.intent == "buy"
        assert lead.property_type == "plot"
        assert lead.locality == "Hubballi"
        assert lead.amount_inr == 2_500_000
        assert "size:30x40" in lead.raw_expression
        assert "timeline:within 3 months" in lead.raw_expression
        assert "whatsapp:yes" in lead.raw_expression
        assert "caller:Kiran" in lead.raw_expression

        task = db.scalar(select(StaffTask).where(StaffTask.source_room == room))
        assert task is not None
        assert task.kind == "callback"
        assert "B khata" in task.summary
        assert "convert my B khata site" in task.summary


def test_seed_default_knowledge_is_idempotent_and_searchable(tmp_path: Path):
    session_factory = _setup_db(tmp_path)
    first = seed_default_knowledge(session_factory)
    second = seed_default_knowledge(session_factory)
    assert first == len(DEFAULT_KNOWLEDGE_DOCS)
    assert second == 0

    repo = PostgresInventory(session_factory)
    hours = repo.search_knowledge("hours")
    assert any("9 am to 6 pm" in doc.content for doc in hours)
    fees = repo.search_knowledge("brokerage")
    assert any("Do not quote brokerage" in doc.content for doc in fees)
    # Unconfirmed TBD topic (B khata conversion) is NOT fabricated in the KB.
    khata = repo.search_knowledge("khata")
    assert khata == []
