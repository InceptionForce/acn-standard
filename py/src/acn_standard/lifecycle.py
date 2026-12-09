"""Reference ACN transaction state machine.

`validate_envelope` decides whether one document is well formed. This module
decides whether a well-formed document is legal *at this point* in a
transaction: whether a counteroffer answers the latest quotation, whether an
order can still be cancelled, whether an invoice may be issued yet. Two
independent implementations have to agree on those answers, so the engine
lives in the standard rather than inside any one network operator's service.

    transaction = apply_envelope(None, validate_envelope(rfq))
    apply_envelope(transaction, validate_envelope(quotation))
    transaction.status  # "quoted"

The normative rules are in `specification/procurement-lifecycle.md`; the
sequence scenarios under `conformance/sequences/` are the executable form.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import ClassVar

from .models import CommerceEnvelope

DEFAULT_MAX_COUNTEROFFERS = 20


class TransactionError(ValueError):
    """A valid ACN document is illegal in the current transaction state."""


@dataclass(slots=True)
class CommerceTransaction:
    # The specification lets an implementation choose its own bound on
    # negotiation rounds provided it publishes it during discovery. Override
    # on a subclass to change it; it is a class constant rather than a field
    # so it never ends up persisted with a transaction.
    MAX_COUNTEROFFERS: ClassVar[int] = DEFAULT_MAX_COUNTEROFFERS

    transaction_id: str
    buyer: str
    supplier: str
    currency: str
    rfq_message_id: str
    rfq_lines: dict[str, tuple[Decimal, str]]
    status: str = "rfq_open"
    quotation_message_ids: list[str] = field(default_factory=list)
    counteroffer_message_ids: list[str] = field(default_factory=list)
    active_quotation_message_id: str | None = None
    active_quotation_valid_until: datetime | None = None
    active_quotation_total: Decimal | None = None
    negotiation_round: int = 0
    negotiation_history: list[dict] = field(default_factory=list)
    accepted_quotation_message_id: str | None = None
    acceptance_message_id: str | None = None
    approval_evidence_message_id: str | None = None
    approval_decision: str | None = None
    purchase_order_message_id: str | None = None
    order_number: str | None = None
    order_total: Decimal | None = None
    order_lines: dict[str, tuple[Decimal, str]] = field(default_factory=dict)
    order_acknowledgement_message_id: str | None = None
    transaction_cancellation_message_id: str | None = None
    order_cancellation_request_message_id: str | None = None
    order_cancellation_requester: str | None = None
    order_cancellation_previous_status: str | None = None
    order_cancellation_response_message_id: str | None = None
    cancellation_reason: str | None = None
    fulfillment_message_ids: list[str] = field(default_factory=list)
    fulfillment_status: str | None = None
    shipment_message_ids: list[str] = field(default_factory=list)
    shipment_lines: dict[str, dict[str, tuple[Decimal, str]]] = field(
        default_factory=dict
    )
    goods_receipt_message_ids: list[str] = field(default_factory=list)
    received_shipment_message_ids: list[str] = field(default_factory=list)
    shipped_quantities: dict[str, Decimal] = field(default_factory=dict)
    accepted_quantities: dict[str, Decimal] = field(default_factory=dict)
    rejected_quantities: dict[str, Decimal] = field(default_factory=dict)
    invoice_message_id: str | None = None
    invoice_total: Decimal | None = None
    payment_intent_message_ids: list[str] = field(default_factory=list)
    payment_result_message_ids: list[str] = field(default_factory=list)
    payment_status: str | None = None
    settlement_message_ids: list[str] = field(default_factory=list)
    settlement_status: str | None = None
    dispute_id: str | None = None
    dispute_message_id: str | None = None
    dispute_opener: str | None = None
    dispute_status: str | None = None
    dispute_resolution: str | None = None
    return_authorization_message_id: str | None = None
    return_authorization_id: str | None = None
    authorized_return_lines: dict[str, tuple[Decimal, str]] = field(
        default_factory=dict
    )
    return_receipt_message_id: str | None = None
    returned_lines: dict[str, tuple[Decimal, str]] = field(default_factory=dict)
    credit_note_message_id: str | None = None
    credit_note_total: Decimal | None = None
    return_status: str | None = None
    # Number of documents applied. Deterministic — every node holding the
    # transaction holds the same revision — and what stores compare to refuse
    # a save based on state another writer has since changed.
    revision: int = 0

    @classmethod
    def from_rfq(cls, envelope: CommerceEnvelope) -> "CommerceTransaction":
        if envelope.document_type != "request_for_quote":
            raise TransactionError("A transaction must begin with request_for_quote")
        return cls(
            transaction_id=envelope.transaction_id,
            buyer=envelope.sender,
            supplier=envelope.recipient,
            currency=envelope.document["currency"],
            rfq_message_id=envelope.message_id,
            rfq_lines={
                item["lineId"]: (Decimal(item["quantity"]), item["unit"])
                for item in envelope.document["items"]
            },
        )

    def apply_quotation(self, envelope: CommerceEnvelope) -> None:
        if envelope.document_type != "quotation":
            raise TransactionError("Expected a quotation document")
        if envelope.transaction_id != self.transaction_id:
            raise TransactionError("Quotation transactionId does not match the RFQ")
        if self.status == "negotiating":
            if (
                not self.counteroffer_message_ids
                or envelope.in_reply_to != self.counteroffer_message_ids[-1]
            ):
                raise TransactionError(
                    "Revised quotation must reference the latest counteroffer"
                )
        elif envelope.in_reply_to != self.rfq_message_id:
            raise TransactionError("Quotation must reference the opening RFQ")
        if envelope.sender != self.supplier or envelope.recipient != self.buyer:
            raise TransactionError(
                "Quotation participants must reverse the RFQ participants"
            )
        if envelope.document["currency"] != self.currency:
            raise TransactionError("Quotation currency must match the RFQ")
        if self.status not in {"rfq_open", "quoted", "negotiating"}:
            raise TransactionError(
                f"Quotation is not allowed while transaction is {self.status}"
            )
        for line in envelope.document["lines"]:
            requested = self.rfq_lines.get(line["rfqLineId"])
            if not requested:
                raise TransactionError("Quotation references an unknown RFQ line")
            requested_quantity, requested_unit = requested
            if line["unit"] != requested_unit:
                raise TransactionError("Quotation unit must match the RFQ line")
            if Decimal(line["quantity"]) > requested_quantity:
                raise TransactionError(
                    "Quotation quantity cannot exceed the RFQ quantity"
                )
        if envelope.message_id not in self.quotation_message_ids:
            self.quotation_message_ids.append(envelope.message_id)
        self.active_quotation_message_id = envelope.message_id
        self.active_quotation_valid_until = datetime.fromisoformat(
            envelope.document["validUntil"].replace("Z", "+00:00")
        )
        self.active_quotation_total = Decimal(envelope.document["total"])
        self._record_negotiation(envelope, "quotation")
        self.status = "quoted"

    def apply_quotation_counteroffer(self, envelope: CommerceEnvelope) -> None:
        if self.status != "quoted" or not self.active_quotation_message_id:
            raise TransactionError("Counteroffer requires an active quotation")
        if self.negotiation_round >= self.MAX_COUNTEROFFERS:
            raise TransactionError(
                f"Quotation negotiation exceeds {self.MAX_COUNTEROFFERS} counteroffers"
            )
        self._require_participants(envelope, buyer_sends=True)
        document = envelope.document
        if (
            envelope.in_reply_to != self.active_quotation_message_id
            or document["quotationMessageId"] != self.active_quotation_message_id
        ):
            raise TransactionError("Counteroffer must reference the latest quotation")
        if document["currency"] != self.currency:
            raise TransactionError("Counteroffer currency must match the RFQ")
        for line in document["lines"]:
            requested = self.rfq_lines.get(line["rfqLineId"])
            if not requested:
                raise TransactionError("Counteroffer references an unknown RFQ line")
            if line["unit"] != requested[1] or Decimal(line["quantity"]) > requested[0]:
                raise TransactionError("Counteroffer exceeds the RFQ line")
        self.counteroffer_message_ids.append(envelope.message_id)
        self.negotiation_round += 1
        self._record_negotiation(envelope, "quotation_counteroffer")
        self.status = "negotiating"

    def _record_negotiation(
        self, envelope: CommerceEnvelope, document_type: str
    ) -> None:
        """Keep the commercial terms of each priced round for later comparison."""
        document = envelope.document
        self.negotiation_history.append(
            {
                "round": self.negotiation_round,
                "documentType": document_type,
                "messageId": envelope.message_id,
                "sender": envelope.sender,
                "currency": document["currency"],
                "total": str(Decimal(document["total"])),
                "lineCount": len(document["lines"]),
                "validUntil": document.get("validUntil"),
                "occurredAt": envelope.created_at.isoformat().replace("+00:00", "Z"),
            }
        )

    def _require_participants(
        self, envelope: CommerceEnvelope, *, buyer_sends: bool
    ) -> None:
        sender, recipient = (
            (self.buyer, self.supplier) if buyer_sends else (self.supplier, self.buyer)
        )
        if envelope.sender != sender or envelope.recipient != recipient:
            raise TransactionError(
                "Document participants do not match their lifecycle roles"
            )

    def apply_quotation_acceptance(self, envelope: CommerceEnvelope) -> None:
        if self.status != "quoted":
            raise TransactionError("Quotation acceptance requires quoted state")
        self._require_participants(envelope, buyer_sends=True)
        quotation_id = envelope.document["quotationMessageId"]
        if (
            quotation_id != self.active_quotation_message_id
            or envelope.in_reply_to != quotation_id
        ):
            raise TransactionError(
                "Quotation acceptance must reference the latest quotation"
            )
        if (
            self.active_quotation_valid_until
            and envelope.created_at > self.active_quotation_valid_until
        ):
            raise TransactionError("Quotation acceptance is after validUntil")
        self.accepted_quotation_message_id = quotation_id
        self.acceptance_message_id = envelope.message_id
        self.status = "quote_accepted"

    def apply_approval_evidence(self, envelope: CommerceEnvelope) -> None:
        if self.status != "quote_accepted":
            raise TransactionError("Approval evidence requires an accepted quotation")
        self._require_participants(envelope, buyer_sends=True)
        document = envelope.document
        if (
            envelope.in_reply_to != self.acceptance_message_id
            or document["acceptanceMessageId"] != self.acceptance_message_id
        ):
            raise TransactionError(
                "Approval evidence must reference quotation acceptance"
            )
        if document["approver"] != envelope.sender:
            raise TransactionError(
                "Approval evidence approver must be the signing sender"
            )
        self.approval_evidence_message_id = envelope.message_id
        self.approval_decision = document["decision"]
        self.status = (
            "approved" if document["decision"] == "approved" else "approval_rejected"
        )

    def apply_purchase_order(self, envelope: CommerceEnvelope) -> None:
        if self.status != "approved":
            raise TransactionError("Purchase order requires approved evidence")
        self._require_participants(envelope, buyer_sends=True)
        document = envelope.document
        if envelope.in_reply_to != self.approval_evidence_message_id:
            raise TransactionError("Purchase order must reference approval evidence")
        if document["quotationMessageId"] != self.accepted_quotation_message_id:
            raise TransactionError("Purchase order must use the accepted quotation")
        if document["currency"] != self.currency:
            raise TransactionError("Purchase order currency must match the RFQ")
        for line in document["lines"]:
            requested = self.rfq_lines.get(line["rfqLineId"])
            if not requested:
                raise TransactionError("Purchase order references an unknown RFQ line")
            if line["unit"] != requested[1] or Decimal(line["quantity"]) > requested[0]:
                raise TransactionError("Purchase order exceeds the RFQ line")
        self.purchase_order_message_id = envelope.message_id
        self.order_number = document["orderNumber"]
        self.order_total = Decimal(document["total"])
        self.order_lines = {
            line["rfqLineId"]: (Decimal(line["quantity"]), line["unit"])
            for line in document["lines"]
        }
        self.status = "ordered"

    def apply_order_acknowledgement(self, envelope: CommerceEnvelope) -> None:
        if self.status != "ordered":
            raise TransactionError("Order acknowledgement requires ordered state")
        self._require_participants(envelope, buyer_sends=False)
        document = envelope.document
        if (
            envelope.in_reply_to != self.purchase_order_message_id
            or document["purchaseOrderMessageId"] != self.purchase_order_message_id
        ):
            raise TransactionError(
                "Order acknowledgement must reference the purchase order"
            )
        if document["orderNumber"] != self.order_number:
            raise TransactionError("Order acknowledgement has the wrong order number")
        self.order_acknowledgement_message_id = envelope.message_id
        self.status = "order_acknowledged" if document["accepted"] else "order_rejected"

    def apply_transaction_cancellation(self, envelope: CommerceEnvelope) -> None:
        if self.status not in {
            "rfq_open",
            "quoted",
            "negotiating",
            "quote_accepted",
            "approved",
        }:
            raise TransactionError(
                "Transaction cancellation is only allowed before ordering"
            )
        self._require_participants(envelope, buyer_sends=True)
        latest = {
            "rfq_open": self.rfq_message_id,
            "quoted": self.active_quotation_message_id,
            "negotiating": (
                self.counteroffer_message_ids[-1]
                if self.counteroffer_message_ids
                else None
            ),
            "quote_accepted": self.acceptance_message_id,
            "approved": self.approval_evidence_message_id,
        }[self.status]
        if (
            envelope.in_reply_to != latest
            or envelope.document["againstMessageId"] != latest
        ):
            raise TransactionError(
                "Transaction cancellation must reference the latest lifecycle message"
            )
        self.transaction_cancellation_message_id = envelope.message_id
        self.cancellation_reason = envelope.document["reason"]
        self.status = "cancelled"

    def apply_order_cancellation_request(self, envelope: CommerceEnvelope) -> None:
        allowed = self.status in {"ordered", "order_acknowledged"} or (
            self.status == "fulfilling" and self.fulfillment_status == "processing"
        )
        if not allowed:
            raise TransactionError(
                "Order cancellation is unavailable at this lifecycle stage"
            )
        if {envelope.sender, envelope.recipient} != {self.buyer, self.supplier}:
            raise TransactionError(
                "Order cancellation participants do not match the transaction"
            )
        document = envelope.document
        latest = (
            self.fulfillment_message_ids[-1]
            if self.fulfillment_message_ids
            else self.order_acknowledgement_message_id or self.purchase_order_message_id
        )
        if (
            envelope.in_reply_to != latest
            or document["purchaseOrderMessageId"] != self.purchase_order_message_id
            or document["orderNumber"] != self.order_number
        ):
            raise TransactionError(
                "Order cancellation request has invalid order references"
            )
        self.order_cancellation_previous_status = self.status
        self.order_cancellation_request_message_id = envelope.message_id
        self.order_cancellation_requester = envelope.sender
        self.cancellation_reason = document["reason"]
        self.status = "order_cancellation_pending"

    def apply_order_cancellation_response(self, envelope: CommerceEnvelope) -> None:
        if self.status != "order_cancellation_pending":
            raise TransactionError("Cancellation response requires a pending request")
        counterparty = (
            self.supplier
            if self.order_cancellation_requester == self.buyer
            else self.buyer
        )
        if (
            envelope.sender != counterparty
            or envelope.recipient != self.order_cancellation_requester
        ):
            raise TransactionError("Only the cancellation counterparty may respond")
        document = envelope.document
        if (
            envelope.in_reply_to != self.order_cancellation_request_message_id
            or document["cancellationRequestMessageId"]
            != self.order_cancellation_request_message_id
            or document["orderNumber"] != self.order_number
        ):
            raise TransactionError(
                "Cancellation response has invalid request references"
            )
        self.order_cancellation_response_message_id = envelope.message_id
        if document["accepted"]:
            self.status = "order_cancelled"
        else:
            self.status = (
                self.order_cancellation_previous_status or "order_acknowledged"
            )
        self.order_cancellation_previous_status = None

    def apply_shipment_notice(self, envelope: CommerceEnvelope) -> None:
        if self.status not in {"order_acknowledged", "partially_received"}:
            raise TransactionError(
                "Shipment notice requires an acknowledged or partially received order"
            )
        self._require_participants(envelope, buyer_sends=False)
        document = envelope.document
        expected_reply = (
            self.goods_receipt_message_ids[-1]
            if self.goods_receipt_message_ids
            else self.order_acknowledgement_message_id
        )
        if (
            envelope.in_reply_to != expected_reply
            or document["purchaseOrderMessageId"] != self.purchase_order_message_id
            or document["orderNumber"] != self.order_number
        ):
            raise TransactionError("Shipment notice has invalid order references")
        shipment = {}
        for line in document["lines"]:
            reference = line["rfqLineId"]
            ordered = self.order_lines.get(reference)
            quantity = Decimal(line["quantity"])
            if not ordered or line["unit"] != ordered[1]:
                raise TransactionError(
                    "Shipment notice references an invalid order line"
                )
            shipped = self.shipped_quantities.get(reference, Decimal("0"))
            rejected = self.rejected_quantities.get(reference, Decimal("0"))
            if shipped + quantity > ordered[0] + rejected:
                raise TransactionError(
                    "Cumulative shipment exceeds outstanding order quantity"
                )
            shipment[reference] = (quantity, line["unit"])
        self.shipment_message_ids.append(envelope.message_id)
        self.shipment_lines[envelope.message_id] = shipment
        for reference, (quantity, _) in shipment.items():
            self.shipped_quantities[reference] = (
                self.shipped_quantities.get(reference, Decimal("0")) + quantity
            )
        self.fulfillment_status = "shipped"
        self.status = "shipment_in_transit"

    def apply_goods_receipt(self, envelope: CommerceEnvelope) -> None:
        if self.status != "shipment_in_transit":
            raise TransactionError("Goods receipt requires an outstanding shipment")
        self._require_participants(envelope, buyer_sends=True)
        document = envelope.document
        shipment_id = document["shipmentNoticeMessageId"]
        shipment = self.shipment_lines.get(shipment_id)
        if (
            not shipment
            or shipment_id in self.received_shipment_message_ids
            or envelope.in_reply_to != shipment_id
            or shipment_id != self.shipment_message_ids[-1]
            or document["orderNumber"] != self.order_number
        ):
            raise TransactionError("Goods receipt has invalid shipment references")
        received = {line["rfqLineId"]: line for line in document["lines"]}
        if set(received) != set(shipment):
            raise TransactionError("Goods receipt must account for every shipment line")
        for reference, (shipped, unit) in shipment.items():
            line = received[reference]
            accepted, rejected = Decimal(line["acceptedQuantity"]), Decimal(
                line["rejectedQuantity"]
            )
            if line["unit"] != unit or accepted + rejected != shipped:
                raise TransactionError(
                    "Goods receipt quantities must equal the shipment"
                )
            ordered = self.order_lines[reference][0]
            if (
                self.accepted_quantities.get(reference, Decimal("0")) + accepted
                > ordered
            ):
                raise TransactionError("Cumulative accepted quantity exceeds the order")
        for reference, line in received.items():
            self.accepted_quantities[reference] = self.accepted_quantities.get(
                reference, Decimal("0")
            ) + Decimal(line["acceptedQuantity"])
            self.rejected_quantities[reference] = self.rejected_quantities.get(
                reference, Decimal("0")
            ) + Decimal(line["rejectedQuantity"])
        self.received_shipment_message_ids.append(shipment_id)
        self.goods_receipt_message_ids.append(envelope.message_id)
        complete = all(
            self.accepted_quantities.get(reference, Decimal("0")) == quantity
            for reference, (quantity, _) in self.order_lines.items()
        )
        self.fulfillment_status = "delivered" if complete else "partially_received"
        self.status = "fulfilled" if complete else "partially_received"

    def apply_fulfillment_status(self, envelope: CommerceEnvelope) -> None:
        if self.status not in {"order_acknowledged", "fulfilling"}:
            raise TransactionError("Fulfillment status requires an acknowledged order")
        self._require_participants(envelope, buyer_sends=False)
        document = envelope.document
        expected_reply = (
            self.fulfillment_message_ids[-1]
            if self.fulfillment_message_ids
            else self.order_acknowledgement_message_id
        )
        if (
            envelope.in_reply_to != expected_reply
            or document["purchaseOrderMessageId"] != self.purchase_order_message_id
        ):
            raise TransactionError(
                "Fulfillment status has an invalid lifecycle reference"
            )
        if document["orderNumber"] != self.order_number:
            raise TransactionError("Fulfillment status has the wrong order number")
        ranks = {None: 0, "processing": 1, "shipped": 2, "delivered": 3}
        if ranks[document["status"]] < ranks[self.fulfillment_status]:
            raise TransactionError("Fulfillment status cannot move backwards")
        self.fulfillment_message_ids.append(envelope.message_id)
        self.fulfillment_status = document["status"]
        self.status = "fulfilled" if document["status"] == "delivered" else "fulfilling"

    def apply_invoice(self, envelope: CommerceEnvelope) -> None:
        if self.status != "fulfilled":
            raise TransactionError("Invoice requires delivered fulfillment")
        self._require_participants(envelope, buyer_sends=False)
        document = envelope.document
        fulfillment_reference = (
            self.goods_receipt_message_ids[-1]
            if self.goods_receipt_message_ids
            else self.fulfillment_message_ids[-1]
        )
        if (
            envelope.in_reply_to != fulfillment_reference
            or document["purchaseOrderMessageId"] != self.purchase_order_message_id
        ):
            raise TransactionError(
                "Invoice must reference the delivered purchase order"
            )
        if (
            document["currency"] != self.currency
            or Decimal(document["total"]) != self.order_total
        ):
            raise TransactionError(
                "Invoice currency and total must match the purchase order"
            )
        self.invoice_message_id = envelope.message_id
        self.invoice_total = Decimal(document["total"])
        self.status = "invoiced"

    def apply_payment_intent(self, envelope: CommerceEnvelope) -> None:
        if self.status not in {"invoiced", "payment_pending"}:
            raise TransactionError("Payment intent requires an invoice")
        self._require_participants(envelope, buyer_sends=True)
        document = envelope.document
        if (
            envelope.in_reply_to != self.invoice_message_id
            or document["invoiceMessageId"] != self.invoice_message_id
        ):
            raise TransactionError("Payment intent must reference the invoice")
        if (
            document["currency"] != self.currency
            or Decimal(document["amount"]) != self.invoice_total
        ):
            raise TransactionError("Payment intent must match the invoice amount")
        self.payment_intent_message_ids.append(envelope.message_id)
        self.status = "payment_pending"

    def apply_payment_result(self, envelope: CommerceEnvelope) -> None:
        if self.status not in {"payment_pending", "payment_authorized"}:
            raise TransactionError("Payment result requires a pending payment")
        self._require_participants(envelope, buyer_sends=False)
        document = envelope.document
        intent_id = self.payment_intent_message_ids[-1]
        if (
            envelope.in_reply_to != intent_id
            or document["paymentIntentMessageId"] != intent_id
        ):
            raise TransactionError(
                "Payment result must reference the latest payment intent"
            )
        if (
            document["currency"] != self.currency
            or Decimal(document["amount"]) != self.invoice_total
        ):
            raise TransactionError("Payment result must match the invoice amount")
        if self.payment_status == "authorized" and document["status"] == "failed":
            raise TransactionError("Authorized payment cannot move to failed")
        self.payment_result_message_ids.append(envelope.message_id)
        self.payment_status = document["status"]
        self.status = {
            "authorized": "payment_authorized",
            "captured": "payment_captured",
            "failed": "payment_failed",
        }[document["status"]]

    def apply_settlement_confirmation(self, envelope: CommerceEnvelope) -> None:
        if self.status not in {"payment_captured", "settled"}:
            raise TransactionError("Settlement requires a captured payment")
        self._require_participants(envelope, buyer_sends=False)
        document = envelope.document
        result_id = self.payment_result_message_ids[-1]
        if (
            envelope.in_reply_to != result_id
            or document["paymentResultMessageId"] != result_id
        ):
            raise TransactionError(
                "Settlement must reference the captured payment result"
            )
        if (
            document["currency"] != self.currency
            or Decimal(document["amount"]) != self.invoice_total
        ):
            raise TransactionError("Settlement must match the captured amount")
        self.settlement_message_ids.append(envelope.message_id)
        self.settlement_status = document["status"]
        self.status = (
            "settled" if document["status"] == "settled" else "settlement_reversed"
        )

    def apply_dispute_opened(self, envelope: CommerceEnvelope) -> None:
        if not self.purchase_order_message_id:
            raise TransactionError("A dispute requires an existing purchase order")
        participants = {self.buyer, self.supplier}
        if (
            envelope.sender not in participants
            or envelope.recipient not in participants
            or envelope.sender == envelope.recipient
        ):
            raise TransactionError(
                "Dispute participants must belong to the transaction"
            )
        if self.dispute_status == "open":
            raise TransactionError("Only one open dispute is supported in ACN 0.1")
        document = envelope.document
        if envelope.in_reply_to != document["againstMessageId"]:
            raise TransactionError("Dispute must reply to the challenged message")
        if document.get("currency") and document["currency"] != self.currency:
            raise TransactionError("Dispute currency must match the transaction")
        self.dispute_id = document["disputeId"]
        self.dispute_message_id = envelope.message_id
        self.dispute_opener = envelope.sender
        self.dispute_status = "open"
        self.dispute_resolution = None

    def apply_dispute_resolved(self, envelope: CommerceEnvelope) -> None:
        if self.dispute_status != "open":
            raise TransactionError("Dispute resolution requires an open dispute")
        document = envelope.document
        resolver = self.supplier if self.dispute_opener == self.buyer else self.buyer
        if envelope.sender != resolver or envelope.recipient != self.dispute_opener:
            raise TransactionError("The counterparty must resolve the dispute")
        if (
            envelope.in_reply_to != self.dispute_message_id
            or document["disputeMessageId"] != self.dispute_message_id
            or document["disputeId"] != self.dispute_id
        ):
            raise TransactionError("Resolution must reference the open dispute")
        if document.get("currency") and document["currency"] != self.currency:
            raise TransactionError("Resolution currency must match the transaction")
        self.dispute_status = "resolved"
        self.dispute_resolution = document["resolution"]

    def apply_return_authorization(self, envelope: CommerceEnvelope) -> None:
        if self.dispute_status != "open" or self.dispute_opener != self.buyer:
            raise TransactionError(
                "Return authorization requires a buyer-opened dispute"
            )
        self._require_participants(envelope, buyer_sends=False)
        document = envelope.document
        if (
            envelope.in_reply_to != self.dispute_message_id
            or document["disputeMessageId"] != self.dispute_message_id
            or document["orderNumber"] != self.order_number
        ):
            raise TransactionError(
                "Return authorization has invalid dispute references"
            )
        authorized = {}
        for line in document["lines"]:
            ordered = self.order_lines.get(line["rfqLineId"])
            quantity = Decimal(line["quantity"])
            if not ordered or ordered[1] != line["unit"] or quantity > ordered[0]:
                raise TransactionError(
                    "Return authorization exceeds the purchase order"
                )
            authorized[line["rfqLineId"]] = (quantity, line["unit"])
        self.return_authorization_message_id = envelope.message_id
        self.return_authorization_id = document["authorizationId"]
        self.authorized_return_lines = authorized
        self.return_status = "authorized"

    def apply_return_receipt(self, envelope: CommerceEnvelope) -> None:
        if self.return_status != "authorized":
            raise TransactionError("Return receipt requires an active authorization")
        self._require_participants(envelope, buyer_sends=False)
        document = envelope.document
        if (
            envelope.in_reply_to != self.return_authorization_message_id
            or document["authorizationMessageId"]
            != self.return_authorization_message_id
        ):
            raise TransactionError(
                "Return receipt has an invalid authorization reference"
            )
        returned = {}
        for line in document["lines"]:
            authorized = self.authorized_return_lines.get(line["rfqLineId"])
            quantity = Decimal(line["quantity"])
            if (
                not authorized
                or line["unit"] != authorized[1]
                or quantity > authorized[0]
            ):
                raise TransactionError("Return receipt exceeds the authorization")
            returned[line["rfqLineId"]] = (quantity, line["unit"])
        self.return_receipt_message_id = envelope.message_id
        self.returned_lines = returned
        self.return_status = "received"

    def apply_credit_note(self, envelope: CommerceEnvelope) -> None:
        if self.return_status != "received" or not self.invoice_message_id:
            raise TransactionError("Credit note requires a received return and invoice")
        self._require_participants(envelope, buyer_sends=False)
        document = envelope.document
        if (
            envelope.in_reply_to != self.return_receipt_message_id
            or document["returnReceiptMessageId"] != self.return_receipt_message_id
            or document["invoiceMessageId"] != self.invoice_message_id
        ):
            raise TransactionError(
                "Credit note has invalid invoice or return references"
            )
        total = Decimal(document["total"])
        if document["currency"] != self.currency or total > self.invoice_total:
            raise TransactionError("Credit note must not exceed the invoice")
        self.credit_note_message_id = envelope.message_id
        self.credit_note_total = total
        self.return_status = "credited"

    def apply(self, envelope: CommerceEnvelope) -> None:
        """Apply any non-opening document to this transaction."""
        if envelope.document_type == "request_for_quote":
            raise TransactionError("transactionId already exists")
        method = HANDLERS.get(envelope.document_type)
        if not method:
            raise TransactionError("Unsupported managed document type")
        getattr(self, method)(envelope)


# Every document type that advances an existing transaction, and the method
# that applies it. request_for_quote is absent because it opens one.
HANDLERS: dict[str, str] = {
    "quotation": "apply_quotation",
    "quotation_counteroffer": "apply_quotation_counteroffer",
    "transaction_cancellation": "apply_transaction_cancellation",
    "order_cancellation_request": "apply_order_cancellation_request",
    "order_cancellation_response": "apply_order_cancellation_response",
    "shipment_notice": "apply_shipment_notice",
    "goods_receipt": "apply_goods_receipt",
    "quotation_acceptance": "apply_quotation_acceptance",
    "approval_evidence": "apply_approval_evidence",
    "purchase_order": "apply_purchase_order",
    "order_acknowledgement": "apply_order_acknowledgement",
    "fulfillment_status": "apply_fulfillment_status",
    "invoice": "apply_invoice",
    "payment_intent": "apply_payment_intent",
    "payment_result": "apply_payment_result",
    "settlement_confirmation": "apply_settlement_confirmation",
    "dispute_opened": "apply_dispute_opened",
    "dispute_resolved": "apply_dispute_resolved",
    "return_authorization": "apply_return_authorization",
    "return_receipt": "apply_return_receipt",
    "credit_note": "apply_credit_note",
}

# Commercial states a transaction's `status` can take. Overlays — disputes,
# returns, payment and fulfillment progress — are tracked in their own fields
# so that opening a dispute never erases where the order actually stands.
STATUSES = (
    "rfq_open",
    "quoted",
    "negotiating",
    "quote_accepted",
    "approved",
    "approval_rejected",
    "ordered",
    "order_acknowledged",
    "order_rejected",
    "order_cancellation_pending",
    "order_cancelled",
    "cancelled",
    "fulfilling",
    "shipment_in_transit",
    "partially_received",
    "fulfilled",
    "invoiced",
    "payment_pending",
    "payment_authorized",
    "payment_captured",
    "payment_failed",
    "settled",
    "settlement_reversed",
)


def apply_envelope(
    transaction: CommerceTransaction | None, envelope: CommerceEnvelope
) -> CommerceTransaction:
    """Open a transaction from an RFQ, or advance an existing one.

    Mutates and returns `transaction`. On `TransactionError` the caller should
    discard the object rather than keep it: the checks run before any state is
    written, but a caller that persists only after success never has to rely
    on that.
    """
    if envelope.document_type == "request_for_quote":
        if transaction:
            raise TransactionError("transactionId already exists")
        opened = CommerceTransaction.from_rfq(envelope)
        opened.revision = 1
        return opened
    if not transaction:
        if envelope.document_type == "quotation":
            raise TransactionError("Quotation references an unknown transaction")
        raise TransactionError("Document references an unknown transaction")
    transaction.apply(envelope)
    transaction.revision += 1
    return transaction


def transaction_state(transaction: CommerceTransaction) -> dict[str, object]:
    """The portable summary of where a transaction stands.

    These are the fields sequence scenarios assert on, so every conforming
    implementation must be able to report them.
    """
    return {
        "status": transaction.status,
        "negotiationRound": transaction.negotiation_round,
        "fulfillmentStatus": transaction.fulfillment_status,
        "paymentStatus": transaction.payment_status,
        "settlementStatus": transaction.settlement_status,
        "disputeStatus": transaction.dispute_status,
        "returnStatus": transaction.return_status,
    }
