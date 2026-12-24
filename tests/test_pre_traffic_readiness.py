"""CI tests for M2 pre-traffic concurrency, isolation, and cost projection helpers."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from packages.database.models import Base
from scripts.concurrency_benchmark import project_costs_inr, run_db_concurrency_test


def test_db_concurrency_5_and_10_calls_isolated(tmp_path: Path):
    db_file = tmp_path / "pre_traffic.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    res_5 = run_db_concurrency_test(session_factory, 5, prefix="ci")
    res_10 = run_db_concurrency_test(session_factory, 10, prefix="ci")

    assert res_5["concurrency"] == 5
    assert res_5["isolated"] is True
    assert res_10["concurrency"] == 10
    assert res_10["isolated"] is True


def test_cost_projections_structure_and_monotonicity():
    costs = project_costs_inr()
    assert costs["currency"] == "INR"
    assert costs["excludesPstn"] is True
    assert 0 < costs["perCall"]["short_1m"] < costs["perCall"]["typical_3m"]
    assert costs["perCall"]["typical_3m"] < costs["perCall"]["long_5m"]
    assert costs["monthlyTypical3m"]["100_calls"] < costs["monthlyTypical3m"]["1000_calls"]
