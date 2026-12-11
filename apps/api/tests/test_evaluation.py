"""Extraction evaluation harness tests."""

import json
from pathlib import Path

from app.extraction.schemas import InvoicePayloadV1
from evaluation.generate_fixtures import build_case
from evaluation.run import (
    FixtureReplayProvider,
    estimate_cost,
    load_fixtures,
    run_evaluation,
    write_result,
)


def test_fixture_set_is_versioned_large_and_schema_valid() -> None:
    payload = load_fixtures()
    cases = payload["cases"]

    assert payload["fixture_version"] == "1.0"
    assert len(cases) >= 50
    assert len({case["id"] for case in cases}) == len(cases)
    assert all(case["source"] == "synthetic" for case in cases)
    assert all("no real customer data" in case["document_text"] for case in cases)
    for case in cases:
        InvoicePayloadV1.model_validate(case["ground_truth"])


def test_fixture_generation_is_deterministic() -> None:
    assert build_case(0) == build_case(0)
    assert build_case(41) == build_case(41)


async def test_mock_evaluation_reports_deterministic_metrics() -> None:
    payload = load_fixtures()
    cases = payload["cases"]
    provider = FixtureReplayProvider(cases)

    result = await run_evaluation(
        provider,
        cases,
        fixture_version=payload["fixture_version"],
        input_usd_per_1k=0.001,
        output_usd_per_1k=0.002,
    )

    metrics = result["metrics"]
    assert result["mode"] == "mock"
    assert result["provider"] == "fixture-replay"
    assert result["fixture_version"] == "1.0"
    assert result["case_count"] == 60
    assert metrics["schema_valid_rate"] == 1.0
    assert metrics["field_accuracy"] == 0.994
    assert metrics["line_item_field_accuracy"] == 0.996
    assert metrics["line_item_exact_rate"] == 0.95
    assert metrics["estimated_cost_usd"] is not None
    assert "not a provider invoice" in metrics["cost_note"]
    assert len(result["cases"]) == 60
    assert result["fields"]["total"]["total"] == 60


def test_cost_estimate_requires_explicit_prices() -> None:
    assert estimate_cost(4000, 1000, input_usd_per_1k=None, output_usd_per_1k=None) is None
    assert estimate_cost(4000, 1000, input_usd_per_1k=0.001, output_usd_per_1k=0.002) == 0.0015


def test_result_can_be_written_and_read(tmp_path: Path) -> None:
    payload = load_fixtures()
    result = {
        "harness_version": "1.0",
        "fixture_version": payload["fixture_version"],
        "mode": "mock",
        "case_count": len(payload["cases"]),
    }
    output = tmp_path / "result.json"
    write_result(result, output)

    assert json.loads(output.read_text(encoding="utf-8")) == result
