"""The transaction engine and the sequence scenarios that define it.

The single-document corpus says whether an envelope is well formed. These
tests cover the other half of conformance: whether a well-formed envelope is
legal at its point in a transaction, and whether retries are idempotent.
"""

from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import unittest

from acn_standard import (
    CommerceTransaction,
    InMemoryTransactionStore,
    STATUSES,
    TransactionError,
    TransactionLedger,
    apply_envelope,
    conformance_directory,
    load_scenarios,
    run_scenario,
    schema_directory,
    validate_envelope,
)
from acn_standard.lifecycle import HANDLERS

ROOT = Path(__file__).resolve().parents[1]
CORPUS = conformance_directory()
SCENARIOS = load_scenarios()

BUILDER_PATH = ROOT / "tools/build_sequences.py"
_spec = importlib.util.spec_from_file_location("acn_build_sequences", BUILDER_PATH)
BUILDER = importlib.util.module_from_spec(_spec)
assert _spec and _spec.loader
_spec.loader.exec_module(BUILDER)


def fixture(name):
    return json.loads((CORPUS / "valid" / f"{name}.json").read_text())


class ScenarioTests(unittest.TestCase):
    def test_the_scenarios_ship_with_the_package(self):
        self.assertGreaterEqual(len(SCENARIOS), 30, "the scenario set looks truncated")

    def test_every_scenario_passes_on_the_reference_engine(self):
        for scenario in SCENARIOS:
            with self.subTest(scenario=scenario["id"]):
                result = run_scenario(scenario)
                self.assertTrue(result.passed, result.failures)

    def test_the_scenario_files_match_their_generator(self):
        # A hand edit to a generated file would otherwise survive until the
        # next regeneration silently discarded it.
        self.assertEqual(BUILDER.main(["--check"]), 0)

    def test_every_envelope_in_a_scenario_is_individually_valid(self):
        # A rejection in a scenario must be about order, never about shape.
        for scenario in SCENARIOS:
            for index, step in enumerate(scenario["steps"]):
                with self.subTest(scenario=scenario["id"], step=index + 1):
                    validate_envelope(step["envelope"])

    def test_every_lifecycle_document_type_is_exercised(self):
        used = {
            step["envelope"]["documentType"]
            for scenario in SCENARIOS
            for step in scenario["steps"]
        }
        self.assertEqual((set(HANDLERS) | {"request_for_quote"}) - used, set())

    def test_the_runner_reports_a_wrong_expectation(self):
        # Guards against a runner that passes everything.
        scenario = deepcopy(
            next(
                s for s in SCENARIOS if s["id"] == "invalid-14-invoice-before-delivery"
            )
        )
        scenario["steps"][-1]["expect"] = {"outcome": "accepted"}
        result = run_scenario(scenario)
        self.assertFalse(result.passed)
        self.assertIn("expected accepted, got rejected", result.failures[0])

    def test_the_runner_reports_a_wrong_state(self):
        scenario = deepcopy(SCENARIOS[0])
        scenario["steps"][0]["expect"]["state"] = {"status": "quoted"}
        result = run_scenario(scenario)
        self.assertFalse(result.passed)
        self.assertIn("expected status='quoted'", result.failures[0])


class EngineTests(unittest.TestCase):
    def test_every_handled_document_type_has_a_schema(self):
        schemas = {
            path.name.removesuffix(".schema.json").replace("-", "_")
            for path in Path(str(schema_directory())).rglob("*.schema.json")
        }
        self.assertLessEqual(set(HANDLERS) | {"request_for_quote"}, schemas)

    def test_status_is_always_a_declared_status(self):
        for scenario in SCENARIOS:
            ledger = TransactionLedger(InMemoryTransactionStore())
            for step in scenario["steps"]:
                try:
                    ledger.submit(step["envelope"])
                except TransactionError:
                    pass
                transaction = ledger.store.get(step["envelope"]["transactionId"])
                if transaction:
                    self.assertIn(transaction.status, STATUSES)

    def _negotiate(self, transaction_class, rounds):
        rfq = validate_envelope(fixture("request-for-quote"))
        transaction = transaction_class.from_rfq(rfq)
        quote = fixture("quotation")
        apply_envelope(transaction, validate_envelope(quote))
        previous = quote["messageId"]
        for number in range(1, rounds + 1):
            counter = fixture("quotation-counteroffer")
            counter["messageId"] = f"msg_counter{number:03d}"
            counter["idempotencyKey"] = f"counter-{number}"
            counter["inReplyTo"] = previous
            counter["document"]["quotationMessageId"] = previous
            apply_envelope(transaction, validate_envelope(counter))
            revised = fixture("revised-quotation")
            revised["messageId"] = f"msg_revised{number:03d}"
            revised["idempotencyKey"] = f"revised-{number}"
            revised["inReplyTo"] = counter["messageId"]
            apply_envelope(transaction, validate_envelope(revised))
            previous = revised["messageId"]
        counter = fixture("quotation-counteroffer")
        counter["messageId"] = "msg_counterlast"
        counter["inReplyTo"] = previous
        counter["document"]["quotationMessageId"] = previous
        return transaction, validate_envelope(counter)

    def test_negotiation_is_bounded_by_default(self):
        transaction, one_too_many = self._negotiate(CommerceTransaction, 20)
        with self.assertRaisesRegex(TransactionError, "exceeds 20 counteroffers"):
            apply_envelope(transaction, one_too_many)

    def test_an_implementation_can_publish_a_different_bound(self):
        class Strict(CommerceTransaction):
            __slots__ = ()
            MAX_COUNTEROFFERS = 2

        transaction, one_too_many = self._negotiate(Strict, 2)
        with self.assertRaisesRegex(TransactionError, "exceeds 2 counteroffers"):
            apply_envelope(transaction, one_too_many)

    def test_an_rfq_cannot_reopen_an_existing_transaction(self):
        rfq = validate_envelope(fixture("request-for-quote"))
        transaction = apply_envelope(None, rfq)
        with self.assertRaisesRegex(TransactionError, "already exists"):
            apply_envelope(transaction, rfq)


class LedgerTests(unittest.TestCase):
    def test_a_retry_is_acknowledged_without_being_reapplied(self):
        store = InMemoryTransactionStore()
        ledger = TransactionLedger(store)
        first = ledger.submit(fixture("request-for-quote"))
        second = ledger.submit(fixture("request-for-quote"))
        self.assertFalse(first.duplicate)
        self.assertTrue(second.duplicate)
        self.assertEqual(len(store.events), 1)

    def test_governance_runs_before_the_engine_and_is_recorded(self):
        class Recorder:
            def __init__(self):
                self.seen = []

            def check(self, envelope):
                self.seen.append(envelope.document_type)
                return {"decision": "allowed"}

        governance = Recorder()
        store = InMemoryTransactionStore()
        TransactionLedger(store, governance).submit(fixture("request-for-quote"))
        self.assertEqual(governance.seen, ["request_for_quote"])
        self.assertEqual(store.events[0]["governanceDecision"], "allowed")

    def test_a_governance_refusal_commits_nothing(self):
        class Refuse:
            def check(self, envelope):
                raise PermissionError("partners are not connected")

        store = InMemoryTransactionStore()
        with self.assertRaises(PermissionError):
            TransactionLedger(store, Refuse()).submit(fixture("request-for-quote"))
        self.assertEqual(store.events, [])


if __name__ == "__main__":
    unittest.main()
