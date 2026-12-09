"""Two documents for one transaction at the same moment.

Each writer reads the transaction, applies its document and saves. Without a
revision check the second save overwrites the first and the stored state
loses a document the history still records. Stores must refuse the stale
save, and the ledger must re-apply it to the new state.
"""

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from acn_standard import (
    InMemoryTransactionStore,
    StaleTransaction,
    TransactionError,
    TransactionLedger,
    apply_envelope,
    conformance_directory,
    validate_envelope,
)
from acn_standard.node.store import open_stores

CORPUS = conformance_directory()


def fixture(name, **document):
    value = json.loads((CORPUS / "valid" / f"{name}.json").read_text())
    value["document"].update(document)
    return value


ORDERED = [
    fixture(name)
    for name in (
        "request-for-quote",
        "quotation",
        "quotation-acceptance",
        "approval-evidence",
        "purchase-order",
        "order-acknowledgement",
    )
]
# Legal in either order: the supplier reports progress, the buyer disputes the order.
PROGRESS = fixture("fulfillment-status", status="processing")
DISPUTE = fixture(
    "dispute-opened", againstMessageId="msg_order00001", category="quality"
)
DISPUTE["inReplyTo"] = "msg_order00001"


def stores():
    yield "memory", InMemoryTransactionStore()
    directory = tempfile.TemporaryDirectory()
    yield "sqlite", open_stores(str(Path(directory.name) / "t.db"))[1]
    directory.cleanup()


class ConcurrentCommitTests(unittest.TestCase):
    def ordered_ledger(self, store):
        ledger = TransactionLedger(store)
        for envelope in ORDERED:
            ledger.submit(envelope)
        return ledger

    def test_the_engine_counts_revisions(self):
        transaction = None
        for count, envelope in enumerate(ORDERED, start=1):
            transaction = apply_envelope(transaction, validate_envelope(envelope))
            self.assertEqual(transaction.revision, count)

    def test_a_stale_save_is_refused(self):
        for name, store in stores():
            with self.subTest(store=name):
                ledger = self.ordered_ledger(store)
                first = ledger.prepare(PROGRESS)
                second = ledger.prepare(DISPUTE)  # read the same state
                ledger.commit(first)
                with self.assertRaises(StaleTransaction):
                    ledger.commit(second)
                # Nothing of the refused save was kept.
                self.assertIsNone(
                    store.idempotency_hash(DISPUTE["sender"], DISPUTE["idempotencyKey"])
                )

    def test_submit_reapplies_to_the_new_state_and_keeps_both(self):
        for name, store in stores():
            with self.subTest(store=name):
                ledger = self.ordered_ledger(store)
                racing = ledger.prepare(DISPUTE)
                ledger.submit(PROGRESS)  # the other writer wins
                with self.assertRaises(StaleTransaction):
                    ledger.commit(racing)
                result = ledger.submit(DISPUTE)
                self.assertFalse(result.duplicate)
                stored = store.get("txn_purchase0001")
                self.assertEqual(stored.status, "fulfilling")
                self.assertEqual(stored.fulfillment_status, "processing")
                self.assertEqual(stored.dispute_status, "open")
                self.assertEqual(stored.revision, len(ORDERED) + 2)

    def test_a_document_no_longer_legal_is_refused_on_retry(self):
        for name, store in stores():
            with self.subTest(store=name):
                ledger = self.ordered_ledger(store)
                cancel = fixture("order-cancellation-request")
                racing = ledger.prepare(cancel)
                ledger.submit(fixture("fulfillment-status", status="shipped"))
                with self.assertRaises(StaleTransaction):
                    ledger.commit(racing)
                with self.assertRaises(TransactionError):
                    ledger.submit(
                        cancel
                    )  # an order that has shipped cannot be cancelled
                self.assertEqual(store.get("txn_purchase0001").status, "fulfilling")

    def test_a_save_for_a_transaction_that_was_never_read_is_refused(self):
        store = InMemoryTransactionStore()
        ledger = self.ordered_ledger(store)
        prepared = ledger.prepare(PROGRESS)
        prepared.transaction = deepcopy(prepared.transaction)
        prepared.transaction.revision += 5
        with self.assertRaises(StaleTransaction):
            ledger.commit(prepared)


if __name__ == "__main__":
    unittest.main()
