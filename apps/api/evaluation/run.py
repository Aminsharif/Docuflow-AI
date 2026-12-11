"""Versioned extraction evaluation harness.

The mock provider is a deterministic fixture replay used to verify the harness in
CI. It is not a model accuracy claim. Live mode requires explicit OpenAI
configuration and writes provider/model metadata into every result.
"""

import argparse
import asyncio
import copy
import json
import math
import statistics
import time
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Protocol, cast

from app.core.config import Settings
from app.extraction.errors import ProviderError
from app.extraction.openai_providers import OpenAIInvoiceExtractionProvider
from app.extraction.schemas import ExtractionMetadataV1, InvoiceExtractionV1

HARNESS_VERSION = "1.0"
DEFAULT_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "1.0" / "cases.json"
DEFAULT_RESULTS = Path(__file__).resolve().parent / "results"
SCALAR_FIELDS = (
    "document_type",
    "vendor.name",
    "vendor.address",
    "vendor.tax_id",
    "invoice_number",
    "invoice_date",
    "due_date",
    "purchase_order_number",
    "currency",
    "subtotal",
    "discount_total",
    "tax_total",
    "total",
    "payment_terms",
)
LINE_ITEM_FIELDS = (
    "description",
    "quantity",
    "unit_price",
    "tax_rate",
    "line_total",
)
COST_NOTE = (
    "Estimated from character counts at user-supplied token prices; "
    "not a provider invoice or measured token count."
)


class EvaluationProvider(Protocol):
    mode: str
    provider_name: str
    model_name: str

    async def extract(self, text: str, *, page_count: int) -> InvoiceExtractionV1: ...


class FixtureReplayProvider:
    """Deterministic replay with a few intentional mismatches to exercise metrics."""

    mode = "mock"
    provider_name = "fixture-replay"
    model_name = "synthetic-ground-truth"

    def __init__(self, cases: list[dict[str, Any]]) -> None:
        self._by_text = {str(case["document_text"]): case for case in cases}

    async def extract(self, text: str, *, page_count: int) -> InvoiceExtractionV1:
        case = self._by_text.get(text)
        if case is None:
            raise ProviderError(
                "fixture_not_found",
                "No fixture matches the supplied document text.",
            )
        case_number = int(str(case["id"]).split("-")[-1])
        payload = copy.deepcopy(case["ground_truth"])
        if case_number % 17 == 0 and payload.get("invoice_number") is not None:
            payload["invoice_number"] = None
        if case_number % 19 == 0 and payload.get("line_items"):
            payload["line_items"][0]["description"] = "MOCK mismatch"
        if case_number % 23 == 0 and payload.get("total") is not None:
            payload["total"] = format(Decimal(str(payload["total"])) + Decimal("1.00"), "f")
        return InvoiceExtractionV1.model_validate(
            {
                **payload,
                "extraction_metadata": ExtractionMetadataV1(
                    provider=self.provider_name,
                    model=self.model_name,
                    schema_version="1.0",
                    processed_at=datetime.now(UTC),
                    page_count=page_count,
                ),
            }
        )


class LiveOpenAIProvider:
    mode = "live"
    provider_name = "openai"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._provider = OpenAIInvoiceExtractionProvider(settings)
        self.model_name = settings.openai_model or "unknown"

    async def extract(self, text: str, *, page_count: int) -> InvoiceExtractionV1:
        return await self._provider.extract(text, page_count=page_count)


def load_fixtures(path: Path = DEFAULT_FIXTURES) -> dict[str, Any]:
    return cast(
        dict[str, Any],
        json.loads(path.read_text(encoding="utf-8")),
    )


def normalize(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value.normalize()
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, str):
        stripped = " ".join(value.split())
        try:
            return Decimal(stripped).normalize()
        except (InvalidOperation, ValueError):
            return stripped.casefold()
    return value


def _field(payload: dict[str, Any], path: str) -> Any:
    if path == "vendor.name":
        return (payload.get("vendor") or {}).get("name")
    if path == "vendor.address":
        return (payload.get("vendor") or {}).get("address")
    if path == "vendor.tax_id":
        return (payload.get("vendor") or {}).get("tax_id")
    return payload.get(path)


def _item_field(item: dict[str, Any], field: str) -> Any:
    return item.get(field)


def compare_case(
    expected: dict[str, Any],
    actual: dict[str, Any],
) -> tuple[int, int, int, int, bool]:
    scalar_correct = 0
    for path in SCALAR_FIELDS:
        if normalize(_field(expected, path)) == normalize(_field(actual, path)):
            scalar_correct += 1

    expected_items = expected.get("line_items") or []
    actual_items = actual.get("line_items") or []
    positions = max(len(expected_items), len(actual_items))
    item_fields_correct = 0
    item_fields_total = positions * len(LINE_ITEM_FIELDS)
    exact = len(expected_items) == len(actual_items)
    for index in range(positions):
        expected_item = expected_items[index] if index < len(expected_items) else {}
        actual_item = actual_items[index] if index < len(actual_items) else {}
        item_matches = True
        for field in LINE_ITEM_FIELDS:
            if normalize(_item_field(expected_item, field)) == normalize(
                _item_field(actual_item, field)
            ):
                item_fields_correct += 1
            else:
                item_matches = False
        exact = exact and item_matches

    return (
        scalar_correct,
        len(SCALAR_FIELDS),
        item_fields_correct,
        item_fields_total,
        exact,
    )


def estimate_cost(
    input_chars: int,
    output_chars: int,
    *,
    input_usd_per_1k: float | None,
    output_usd_per_1k: float | None,
) -> float | None:
    if input_usd_per_1k is None and output_usd_per_1k is None:
        return None
    input_tokens = math.ceil(input_chars / 4)
    output_tokens = math.ceil(output_chars / 4)
    cost = (input_tokens / 1000) * (input_usd_per_1k or 0.0)
    cost += (output_tokens / 1000) * (output_usd_per_1k or 0.0)
    return round(cost, 6)


def _percentile(values: list[float], percentile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, math.ceil(percentile * len(ordered)) - 1))
    return ordered[index]


async def run_evaluation(
    provider: EvaluationProvider,
    cases: list[dict[str, Any]],
    *,
    fixture_version: str | None = None,
    input_usd_per_1k: float | None = None,
    output_usd_per_1k: float | None = None,
) -> dict[str, Any]:
    case_results: list[dict[str, Any]] = []
    scalar_correct = 0
    scalar_total = 0
    item_correct = 0
    item_total = 0
    exact_items = 0
    schema_valid = 0
    latencies: list[float] = []
    input_chars = 0
    output_chars = 0
    field_stats = {path: {"correct": 0, "total": 0} for path in SCALAR_FIELDS}

    for case in cases:
        text = str(case["document_text"])
        started = time.perf_counter()
        extraction: InvoiceExtractionV1 | None = None
        error_code: str | None = None
        try:
            extraction = await provider.extract(text, page_count=1)
        except ProviderError as exc:
            error_code = exc.code
        except Exception as exc:  # pragma: no cover - defensive live-provider path
            error_code = type(exc).__name__
        latency_ms = (time.perf_counter() - started) * 1000
        latencies.append(latency_ms)
        input_chars += len(text)

        if extraction is None:
            expected_items = case["ground_truth"].get("line_items") or []
            case_item_total = len(expected_items) * len(LINE_ITEM_FIELDS)
            scalar_total += len(SCALAR_FIELDS)
            item_total += case_item_total
            for path in SCALAR_FIELDS:
                field_stats[path]["total"] += 1
            case_results.append(
                {
                    "id": case["id"],
                    "schema_valid": False,
                    "error_code": error_code,
                    "latency_ms": round(latency_ms, 3),
                    "field_correct": 0,
                    "field_total": len(SCALAR_FIELDS),
                    "line_item_field_correct": 0,
                    "line_item_field_total": case_item_total,
                    "line_item_exact": False,
                }
            )
            continue

        schema_valid += 1
        actual = extraction.model_dump(mode="json")
        output_chars += len(json.dumps(actual, separators=(",", ":")))
        correct, total, line_correct, line_total, exact = compare_case(
            case["ground_truth"],
            actual,
        )
        scalar_correct += correct
        scalar_total += total
        item_correct += line_correct
        item_total += line_total
        exact_items += int(exact)
        for path in SCALAR_FIELDS:
            field_stats[path]["total"] += 1
            if normalize(_field(case["ground_truth"], path)) == normalize(_field(actual, path)):
                field_stats[path]["correct"] += 1
        case_results.append(
            {
                "id": case["id"],
                "schema_valid": True,
                "error_code": None,
                "latency_ms": round(latency_ms, 3),
                "field_correct": correct,
                "field_total": total,
                "line_item_field_correct": line_correct,
                "line_item_field_total": line_total,
                "line_item_exact": exact,
            }
        )

    case_count = len(cases)
    field_accuracy = scalar_correct / scalar_total if scalar_total else 0.0
    line_item_accuracy = item_correct / item_total if item_total else 0.0
    result = {
        "harness_version": HARNESS_VERSION,
        "fixture_version": fixture_version,
        "mode": provider.mode,
        "provider": provider.provider_name,
        "model": provider.model_name,
        "generated_at": datetime.now(UTC).isoformat(),
        "case_count": case_count,
        "metrics": {
            "schema_valid_rate": round(schema_valid / case_count, 4) if case_count else 0.0,
            "field_accuracy": round(field_accuracy, 4),
            "line_item_field_accuracy": round(line_item_accuracy, 4),
            "line_item_exact_rate": (round(exact_items / case_count, 4) if case_count else 0.0),
            "mean_latency_ms": (round(statistics.mean(latencies), 3) if latencies else 0.0),
            "p95_latency_ms": round(_percentile(latencies, 0.95), 3),
            "estimated_cost_usd": estimate_cost(
                input_chars,
                output_chars,
                input_usd_per_1k=input_usd_per_1k,
                output_usd_per_1k=output_usd_per_1k,
            ),
            "cost_note": (
                COST_NOTE
                if input_usd_per_1k is not None or output_usd_per_1k is not None
                else "Not estimated: no token prices supplied."
            ),
        },
        "fields": {
            path: {
                "correct": stats["correct"],
                "total": stats["total"],
                "accuracy": (
                    round(stats["correct"] / stats["total"], 4) if stats["total"] else 0.0
                ),
            }
            for path, stats in field_stats.items()
        },
        "cases": case_results,
        "limitations": [
            "Mock results verify harness mechanics only and are not model accuracy claims.",
            "Field accuracy treats missing/extra line items as mismatches.",
            "Cost is estimated from characters and supplied prices, not measured tokens.",
            "Live mode requires explicit provider credentials and may incur cost.",
        ],
    }
    return result


def write_result(result: dict[str, Any], output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _default_output(mode: str) -> Path:
    stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H-%M-%SZ")
    return DEFAULT_RESULTS / f"{stamp}-{mode}.json"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=("mock", "openai"), default="mock")
    parser.add_argument("--fixtures", type=Path, default=DEFAULT_FIXTURES)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--input-usd-per-1k", type=float)
    parser.add_argument("--output-usd-per-1k", type=float)
    parser.add_argument("--assert-schema-valid-rate", type=float)
    parser.add_argument("--assert-field-accuracy", type=float)
    args = parser.parse_args()

    payload = load_fixtures(args.fixtures)
    cases = payload["cases"]
    if args.limit is not None:
        cases = cases[: args.limit]

    if args.provider == "mock":
        provider: EvaluationProvider = FixtureReplayProvider(cases)
    else:
        settings = Settings()
        if not settings.openai_api_key or not settings.openai_model:
            parser.error("OPENAI_API_KEY and OPENAI_MODEL are required for live mode.")
        provider = LiveOpenAIProvider(settings)

    result = asyncio.run(
        run_evaluation(
            provider,
            cases,
            fixture_version=str(payload.get("fixture_version") or "unknown"),
            input_usd_per_1k=args.input_usd_per_1k,
            output_usd_per_1k=args.output_usd_per_1k,
        )
    )
    output = args.output or _default_output(provider.mode)
    write_result(result, output)

    metrics = result["metrics"]
    print(
        f"mode={result['mode']} cases={result['case_count']} "
        f"schema_valid={metrics['schema_valid_rate']:.4f} "
        f"field_accuracy={metrics['field_accuracy']:.4f} "
        f"line_item_field_accuracy={metrics['line_item_field_accuracy']:.4f} "
        f"line_item_exact={metrics['line_item_exact_rate']:.4f} "
        f"mean_latency_ms={metrics['mean_latency_ms']:.3f} "
        f"estimated_cost_usd={metrics['estimated_cost_usd']}"
    )
    print(f"Wrote {output}")

    failed = False
    if (
        args.assert_schema_valid_rate is not None
        and metrics["schema_valid_rate"] < args.assert_schema_valid_rate
    ):
        print(f"schema_valid_rate {metrics['schema_valid_rate']} < {args.assert_schema_valid_rate}")
        failed = True
    if (
        args.assert_field_accuracy is not None
        and metrics["field_accuracy"] < args.assert_field_accuracy
    ):
        print(f"field_accuracy {metrics['field_accuracy']} < {args.assert_field_accuracy}")
        failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
