"""acn_standard.actions, checked against the sequence scenarios.

Before every accepted step, the document actually sent must be one of the
actions its sender was offered, replying to the predicted message, with every
prefilled field equal to what the scenario sent. That ties the advisory
module to the engine: a rule changed in one and not the other fails here.
"""

from decimal import Decimal, InvalidOperation
import unittest

from acn_standard import (
    apply_envelope,
    load_scenarios,
    next_actions,
    validate_envelope,
    waiting_for,
)

BUYER = "agent:company-a:procurement"
SUPPLIER = "agent:company-b:sales"


def _same(expected, actual):
    try:
        return Decimal(str(expected)) == Decimal(str(actual))
    except (InvalidOperation, ValueError):
        return expected == actual


def _scenario(name):
    return next(s for s in load_scenarios() if s["id"] == name)


def _run(name, until=None):
    transaction = None
    for step in _scenario(name)["steps"][:until]:
        if step["expect"]["outcome"] == "accepted":
            transaction = apply_envelope(
                transaction, validate_envelope(step["envelope"])
            )
    return transaction


class NextActionsMatchTheScenarios(unittest.TestCase):
    def test_every_accepted_step_was_offered(self):
        valid = [s for s in load_scenarios() if s["id"].startswith("valid-")]
        self.assertTrue(valid)
        for scenario in valid:
            with self.subTest(scenario=scenario["id"]):
                self._replay(scenario)

    def _replay(self, scenario):
        transactions, seen = {}, set()
        for index, step in enumerate(scenario["steps"], start=1):
            raw = step["envelope"]
            if step["expect"]["outcome"] != "accepted" or raw["messageId"] in seen:
                continue
            envelope = validate_envelope(raw)
            current = transactions.get(envelope.transaction_id)
            if envelope.document_type != "request_for_quote":
                self._check_offered(index, current, envelope)
            transactions[envelope.transaction_id] = apply_envelope(current, envelope)
            seen.add(raw["messageId"])

    def _check_offered(self, index, transaction, envelope):
        offered = next_actions(transaction, envelope.sender, now=envelope.created_at)
        matches = [a for a in offered if a.document_type == envelope.document_type]
        self.assertTrue(
            matches,
            f"step {index}: {envelope.document_type} not offered, "
            f"got {[a.document_type for a in offered]}",
        )
        # A dispute may challenge any earlier message; the rest have one answer.
        if envelope.document_type == "dispute_opened":
            return
        action = next(
            (a for a in matches if a.in_reply_to == envelope.in_reply_to), None
        )
        self.assertIsNotNone(action, f"step {index}: inReplyTo not predicted")
        self.assertEqual(action.recipient, envelope.recipient)
        for key, value in action.prefill.items():
            self.assertTrue(
                _same(value, envelope.document[key]), f"step {index}: {key}"
            )
        if action.lines:
            for line in envelope.document.get("lines", []):
                self.assertIn(line["rfqLineId"], action.lines, f"step {index}")


class Turns(unittest.TestCase):
    def test_turns_outsiders_and_waiting(self):
        rfq_only = _run("valid-01-order-to-settlement", 1)
        self.assertEqual(
            [a.document_type for a in next_actions(rfq_only, SUPPLIER)], ["quotation"]
        )
        self.assertEqual(
            [a.document_type for a in next_actions(rfq_only, BUYER)],
            ["transaction_cancellation"],
        )
        self.assertEqual(waiting_for(rfq_only, BUYER), ["quotation"])
        self.assertEqual(next_actions(rfq_only, "agent:someone-else:x"), [])

    def test_expired_quotation_cannot_be_accepted(self):
        quoted = _run("valid-01-order-to-settlement", 2)
        valid_until = quoted.active_quotation_valid_until
        late = valid_until.replace(year=valid_until.year + 1)
        types = [a.document_type for a in next_actions(quoted, BUYER, now=late)]
        self.assertNotIn("quotation_acceptance", types)
        self.assertIn("quotation_counteroffer", types)

    def test_settled_transaction_offers_only_a_dispute(self):
        done = _run("valid-01-order-to-settlement")
        self.assertEqual(done.status, "settled")
        self.assertEqual(
            [a.document_type for a in next_actions(done, BUYER)], ["dispute_opened"]
        )
        self.assertEqual(waiting_for(done, BUYER), [])

    def test_to_dict_is_json_ready(self):
        quoted = _run("valid-01-order-to-settlement", 2)
        now = quoted.active_quotation_valid_until  # the fixture's quote is from 2026-08
        action = next_actions(quoted, BUYER, now=now)[0].to_dict()
        self.assertEqual(action["documentType"], "quotation_acceptance")
        self.assertEqual(action["prefill"], {"quotationMessageId": action["inReplyTo"]})


if __name__ == "__main__":
    unittest.main()
