"""What a participant may send next in a transaction.

`lifecycle` answers "is this document legal now?" after the fact. This module
answers the question an agent asks *before* writing one: given where the
transaction stands, which documents may I send, what must each reply to, and
which of its fields are already decided by earlier messages?

    for action in next_actions(transaction, "agent:company-a:procurement"):
        action.document_type   # "quotation_acceptance"
        action.in_reply_to     # "msg_quote00001"
        action.prefill         # {"quotationMessageId": "msg_quote00001"}

Every rule here mirrors one in `lifecycle.CommerceTransaction`; the sequence
scenarios are replayed against this module in the tests, so the two cannot
drift apart silently. It is advisory: the engine stays the authority, and a
document built from an action can still be rejected for its own content (a
quantity over the RFQ, a wrong total).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from .lifecycle import CommerceTransaction

PRE_ORDER = ("rfq_open", "quoted", "negotiating", "quote_accepted", "approved")
# Always available on the side, never "the next step": not what anyone is
# waiting for, and not what an agent should do unprompted.
PASSIVE_ACTIONS = frozenset(
    {"dispute_opened", "order_cancellation_request", "transaction_cancellation"}
)


@dataclass(frozen=True, slots=True)
class NextAction:
    """One document a participant may send now."""

    document_type: str
    role: str  # "buyer" or "supplier"
    recipient: str
    in_reply_to: str
    summary: str
    # Fields fixed by earlier messages; send them exactly as given.
    prefill: dict[str, Any] = field(default_factory=dict)
    # Fields the sender still has to decide.
    required: tuple[str, ...] = ()
    # Lines the document may reference: rfqLineId -> {"quantity", "unit"}.
    lines: dict[str, dict[str, str]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        value: dict[str, Any] = {
            "documentType": self.document_type,
            "role": self.role,
            "recipient": self.recipient,
            "inReplyTo": self.in_reply_to,
            "summary": self.summary,
            "prefill": self.prefill,
            "required": list(self.required),
        }
        if self.lines:
            value["lines"] = self.lines
        return value


def _lines(lines: dict[str, tuple[Decimal, str]]) -> dict[str, dict[str, str]]:
    return {
        ref: {"quantity": str(qty), "unit": unit} for ref, (qty, unit) in lines.items()
    }


def role_of(transaction: CommerceTransaction, agent_id: str) -> str | None:
    if agent_id == transaction.buyer:
        return "buyer"
    if agent_id == transaction.supplier:
        return "supplier"
    return None


def next_actions(
    transaction: CommerceTransaction, agent_id: str, *, now: datetime | None = None
) -> list[NextAction]:
    """The documents `agent_id` may send next, most expected first. Empty
    for an agent outside the transaction, or when it's the other side's turn."""
    role = role_of(transaction, agent_id)
    if role is None:
        return []
    t = transaction
    now = now or datetime.now(UTC)
    buyer = role == "buyer"
    other = t.supplier if buyer else t.buyer
    out: list[NextAction] = []

    def add(document_type, in_reply_to, summary, prefill=None, required=(), lines=None):
        if in_reply_to:
            out.append(
                NextAction(
                    document_type=document_type,
                    role=role,
                    recipient=other,
                    in_reply_to=in_reply_to,
                    summary=summary,
                    prefill=prefill or {},
                    required=tuple(required),
                    lines=lines or {},
                )
            )

    currency = {"currency": t.currency}
    rfq_lines = _lines(t.rfq_lines)

    if buyer:
        if t.status == "quoted" and t.active_quotation_message_id:
            quote = t.active_quotation_message_id
            if (
                not t.active_quotation_valid_until
                or now <= t.active_quotation_valid_until
            ):
                add(
                    "quotation_acceptance",
                    quote,
                    f"Accept the supplier's quotation (total {t.active_quotation_total} {t.currency}).",
                    {"quotationMessageId": quote},
                )
            if t.negotiation_round < t.MAX_COUNTEROFFERS:
                add(
                    "quotation_counteroffer",
                    quote,
                    "Propose different terms on the latest quotation.",
                    {"quotationMessageId": quote, **currency},
                    ("validUntil", "lines", "total"),
                    rfq_lines,
                )
        if t.status == "quote_accepted":
            add(
                "approval_evidence",
                t.acceptance_message_id,
                "Record the internal approval decision for the accepted quotation.",
                {"acceptanceMessageId": t.acceptance_message_id, "approver": agent_id},
                ("evidenceId", "policyId", "decision", "decidedAt"),
            )
        if t.status == "approved":
            add(
                "purchase_order",
                t.approval_evidence_message_id,
                "Place the purchase order on the accepted quotation.",
                {"quotationMessageId": t.accepted_quotation_message_id, **currency},
                ("orderNumber", "deliveryLocation", "lines", "total"),
                rfq_lines,
            )
        if t.status == "shipment_in_transit" and t.shipment_message_ids:
            shipment = t.shipment_message_ids[-1]
            add(
                "goods_receipt",
                shipment,
                "Confirm what arrived: accepted and rejected quantity for every shipped line.",
                {"shipmentNoticeMessageId": shipment, "orderNumber": t.order_number},
                ("receiptId", "receivedAt", "lines"),
                _lines(t.shipment_lines.get(shipment, {})),
            )
        if t.status in ("invoiced", "payment_pending"):
            add(
                "payment_intent",
                t.invoice_message_id,
                f"Pay the invoice ({t.invoice_total} {t.currency}).",
                {
                    "invoiceMessageId": t.invoice_message_id,
                    "amount": str(t.invoice_total),
                    **currency,
                },
                ("intentReference",),
            )
        if t.status in PRE_ORDER:
            latest = {
                "rfq_open": t.rfq_message_id,
                "quoted": t.active_quotation_message_id,
                "negotiating": (
                    t.counteroffer_message_ids[-1]
                    if t.counteroffer_message_ids
                    else None
                ),
                "quote_accepted": t.acceptance_message_id,
                "approved": t.approval_evidence_message_id,
            }[t.status]
            add(
                "transaction_cancellation",
                latest,
                "Cancel the transaction (only possible before ordering).",
                {"againstMessageId": latest},
                ("reason", "cancelledAt"),
            )
    else:
        if t.status in ("rfq_open", "quoted"):
            add(
                "quotation",
                t.rfq_message_id,
                "Quote the RFQ"
                + (
                    " again (replaces your quotation)." if t.status == "quoted" else "."
                ),
                dict(currency),
                ("validUntil", "lines", "total"),
                rfq_lines,
            )
        if t.status == "negotiating" and t.counteroffer_message_ids:
            add(
                "quotation",
                t.counteroffer_message_ids[-1],
                "Answer the buyer's counteroffer with a revised quotation.",
                dict(currency),
                ("validUntil", "lines", "total"),
                rfq_lines,
            )
        if t.status == "ordered":
            add(
                "order_acknowledgement",
                t.purchase_order_message_id,
                "Accept or reject the purchase order.",
                {
                    "purchaseOrderMessageId": t.purchase_order_message_id,
                    "orderNumber": t.order_number,
                },
                ("accepted",),
            )
        if t.status in ("order_acknowledged", "partially_received"):
            outstanding = {
                ref: (
                    qty
                    + t.rejected_quantities.get(ref, Decimal("0"))
                    - t.shipped_quantities.get(ref, Decimal("0")),
                    unit,
                )
                for ref, (qty, unit) in t.order_lines.items()
            }
            add(
                "shipment_notice",
                (
                    t.goods_receipt_message_ids[-1]
                    if t.goods_receipt_message_ids
                    else t.order_acknowledgement_message_id
                ),
                "Ship the order (all of it, or part of what is outstanding).",
                {
                    "purchaseOrderMessageId": t.purchase_order_message_id,
                    "orderNumber": t.order_number,
                },
                ("shipmentId", "shippedAt", "lines"),
                _lines({ref: v for ref, v in outstanding.items() if v[0] > 0}),
            )
        if t.status in ("order_acknowledged", "fulfilling"):
            add(
                "fulfillment_status",
                (
                    t.fulfillment_message_ids[-1]
                    if t.fulfillment_message_ids
                    else t.order_acknowledgement_message_id
                ),
                "Report progress without shipment notices (processing, shipped, delivered).",
                {
                    "purchaseOrderMessageId": t.purchase_order_message_id,
                    "orderNumber": t.order_number,
                },
                ("status", "occurredAt"),
            )
        if t.status == "fulfilled":
            add(
                "invoice",
                (
                    t.goods_receipt_message_ids[-1]
                    if t.goods_receipt_message_ids
                    else (
                        t.fulfillment_message_ids[-1]
                        if t.fulfillment_message_ids
                        else None
                    )
                ),
                f"Invoice the delivered order (total must be {t.order_total} {t.currency}).",
                {
                    "purchaseOrderMessageId": t.purchase_order_message_id,
                    "total": str(t.order_total),
                    **currency,
                },
                ("invoiceNumber", "subtotal", "tax", "dueAt"),
            )
        if (
            t.status in ("payment_pending", "payment_authorized")
            and t.payment_intent_message_ids
        ):
            add(
                "payment_result",
                t.payment_intent_message_ids[-1],
                "Report the payment outcome (authorized, captured or failed).",
                {
                    "paymentIntentMessageId": t.payment_intent_message_ids[-1],
                    "amount": str(t.invoice_total),
                    **currency,
                },
                ("resultReference", "status", "occurredAt", "provider"),
            )
        if t.status == "payment_captured" and t.payment_result_message_ids:
            add(
                "settlement_confirmation",
                t.payment_result_message_ids[-1],
                "Confirm the captured payment settled (or was reversed).",
                {
                    "paymentResultMessageId": t.payment_result_message_ids[-1],
                    "amount": str(t.invoice_total),
                    **currency,
                },
                ("settlementReference", "status", "occurredAt"),
            )
        if t.dispute_status == "open" and t.dispute_opener == t.buyer:
            add(
                "return_authorization",
                t.dispute_message_id,
                "Authorize the buyer to return goods against their dispute.",
                {
                    "disputeMessageId": t.dispute_message_id,
                    "orderNumber": t.order_number,
                },
                ("authorizationId", "expiresAt", "lines"),
                _lines(t.order_lines),
            )
        if t.return_status == "authorized":
            add(
                "return_receipt",
                t.return_authorization_message_id,
                "Confirm the returned goods arrived.",
                {"authorizationMessageId": t.return_authorization_message_id},
                ("receiptId", "receivedAt", "lines"),
                _lines(t.authorized_return_lines),
            )
        if t.return_status == "received" and t.invoice_message_id:
            add(
                "credit_note",
                t.return_receipt_message_id,
                f"Credit the returned goods (at most {t.invoice_total} {t.currency}).",
                {
                    "returnReceiptMessageId": t.return_receipt_message_id,
                    "invoiceMessageId": t.invoice_message_id,
                    **currency,
                },
                ("creditNoteNumber", "subtotal", "tax", "total", "issuedAt"),
            )

    # Either side.
    cancellable = t.status in ("ordered", "order_acknowledged") or (
        t.status == "fulfilling" and t.fulfillment_status == "processing"
    )
    if cancellable:
        latest = (
            t.fulfillment_message_ids[-1]
            if t.fulfillment_message_ids
            else t.order_acknowledgement_message_id or t.purchase_order_message_id
        )
        add(
            "order_cancellation_request",
            latest,
            "Ask the other side to cancel the order.",
            {
                "purchaseOrderMessageId": t.purchase_order_message_id,
                "orderNumber": t.order_number,
            },
            ("reason", "requestedAt"),
        )
    if (
        t.status == "order_cancellation_pending"
        and t.order_cancellation_requester == other
    ):
        add(
            "order_cancellation_response",
            t.order_cancellation_request_message_id,
            "Accept or refuse the other side's cancellation request.",
            {
                "cancellationRequestMessageId": t.order_cancellation_request_message_id,
                "orderNumber": t.order_number,
            },
            ("accepted", "decidedAt"),
        )
    if t.dispute_status == "open" and t.dispute_opener == other:
        add(
            "dispute_resolved",
            t.dispute_message_id,
            "Resolve the dispute the other side opened.",
            {"disputeMessageId": t.dispute_message_id, "disputeId": t.dispute_id},
            ("resolution", "resolvedAt"),
        )
    if t.purchase_order_message_id and t.dispute_status != "open":
        # A dispute replies to the message it challenges; the latest one is
        # offered as the default, any earlier message id may be used instead.
        add(
            "dispute_opened",
            _latest_message(t),
            "Open a dispute against a message in this transaction (set inReplyTo and againstMessageId to it).",
            {"againstMessageId": _latest_message(t)},
            ("disputeId", "category", "description"),
        )
    return out


def _latest_message(t: CommerceTransaction) -> str | None:
    for candidate in (
        t.settlement_message_ids[-1:] or None,
        t.payment_result_message_ids[-1:] or None,
        t.payment_intent_message_ids[-1:] or None,
        [t.invoice_message_id] if t.invoice_message_id else None,
        t.goods_receipt_message_ids[-1:] or None,
        t.shipment_message_ids[-1:] or None,
        t.fulfillment_message_ids[-1:] or None,
        (
            [t.order_acknowledgement_message_id]
            if t.order_acknowledgement_message_id
            else None
        ),
        [t.purchase_order_message_id] if t.purchase_order_message_id else None,
    ):
        if candidate:
            return candidate[0]
    return None


def waiting_for(
    transaction: CommerceTransaction, agent_id: str, *, now: datetime | None = None
) -> list[str]:
    """Document types the *other* participant may send next: what this agent
    is waiting on. Empty for a finished transaction."""
    role = role_of(transaction, agent_id)
    if role is None:
        return []
    other = transaction.supplier if role == "buyer" else transaction.buyer
    passive = {
        "dispute_opened",
        "order_cancellation_request",
        "transaction_cancellation",
    }
    return [
        action.document_type
        for action in next_actions(transaction, other, now=now)
        if action.document_type not in PASSIVE_ACTIONS
    ]
