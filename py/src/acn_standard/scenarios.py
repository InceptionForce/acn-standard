"""Sequence conformance: multi-message scenarios with expected outcomes.

The single-document corpus (`conformance/valid`, `conformance/invalid`) shows
whether one envelope is well formed. It cannot show that a counteroffer sent
out of turn is refused, because that counteroffer is a perfectly valid
document — it is only illegal *after* another counteroffer. Scenarios are
that missing half: ordered envelopes for one transaction, each with the
outcome a conforming implementation must produce.

A scenario file looks like:

    {
      "id": "invoice-before-delivery",
      "title": "...",
      "specReference": "procurement-lifecycle.md#invoice-and-payment-intent-boundary",
      "steps": [
        {"envelope": {...}, "expect": {"outcome": "accepted",
                                       "state": {"status": "rfq_open"}}},
        {"envelope": {...}, "expect": {"outcome": "rejected"}}
      ]
    }

`outcome` is `accepted`, `duplicate` (an identical retry: acknowledged, not
re-applied) or `rejected`. `state` lists fields of `transaction_state()` that
must hold afterwards. A rejected step must leave the state exactly as it was;
the runner checks that without being told. Every envelope in a scenario is
individually valid — a rejection is always about order, never about shape.

Implementations in other languages read the same JSON files and need none of
this module; it is the reference runner, and the test that the files are
right.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Any, Callable, Iterable

from .ledger import InMemoryTransactionStore, TransactionLedger
from .lifecycle import TransactionError, transaction_state
from .validation import ContractError

OUTCOMES = ("accepted", "duplicate", "rejected")


@dataclass(slots=True)
class ScenarioResult:
    id: str
    passed: bool
    failures: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "passed": self.passed, "failures": self.failures}


def scenario_directory():
    """Where the bundled sequence scenarios live."""
    from importlib.resources import files

    return files(__package__) / "conformance" / "sequences"


def load_scenarios(directory=None) -> list[dict[str, Any]]:
    root = directory if directory is not None else scenario_directory()
    return [
        json.loads(path.read_text(encoding="utf-8"))
        for path in sorted(Path(str(root)).glob("*.json"))
    ]


def run_scenario(
    scenario: dict[str, Any],
    ledger_factory: Callable[[], TransactionLedger] | None = None,
) -> ScenarioResult:
    ledger = (
        ledger_factory()
        if ledger_factory
        else TransactionLedger(InMemoryTransactionStore())
    )
    result = ScenarioResult(id=scenario.get("id", "<unnamed>"), passed=True)

    def fail(index: int, message: str) -> None:
        result.passed = False
        result.failures.append(f"step {index + 1}: {message}")

    for index, step in enumerate(scenario.get("steps", [])):
        envelope, expect = step["envelope"], step["expect"]
        outcome = expect["outcome"]
        if outcome not in OUTCOMES:
            fail(index, f"unknown expected outcome {outcome!r}")
            continue
        before = _state(ledger, envelope["transactionId"])
        try:
            submission = ledger.submit(envelope)
            actual = "duplicate" if submission.duplicate else "accepted"
            detail = None
        except ContractError as exc:
            fail(index, f"envelope is not well formed: {exc}")
            continue
        except TransactionError as exc:
            actual, detail = "rejected", str(exc)
        after = _state(ledger, envelope["transactionId"])
        if actual != outcome:
            fail(
                index,
                f"expected {outcome}, got {actual}"
                + (f" ({detail})" if detail else ""),
            )
        if actual == "rejected" and before != after:
            fail(index, "a rejected document changed transaction state")
        for key, expected in (expect.get("state") or {}).items():
            got = (after or {}).get(key)
            if got != expected:
                fail(index, f"expected {key}={expected!r}, got {got!r}")
    return result


def run_scenarios(
    scenarios: Iterable[dict[str, Any]] | None = None,
    ledger_factory: Callable[[], TransactionLedger] | None = None,
) -> list[ScenarioResult]:
    return [
        run_scenario(scenario, ledger_factory)
        for scenario in (load_scenarios() if scenarios is None else scenarios)
    ]


def _state(ledger: TransactionLedger, transaction_id: str) -> dict[str, Any] | None:
    transaction = ledger.store.get(transaction_id)
    return transaction_state(transaction) if transaction else None
