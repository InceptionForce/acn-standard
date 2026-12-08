"""The capability an agent must hold to send each document type.

Capabilities are what an organization grants its agents and what partner
connections are scoped to. They were ACN Cloud's vocabulary; they are part of
the standard so that a connection agreed on one node means the same thing on
another. Normative text: `specification/connections-and-authorization.md`.
"""

from __future__ import annotations

import re

CAPABILITY_PATTERN = re.compile(r"^[a-z][a-z0-9._-]{1,80}$")

DOCUMENT_CAPABILITIES: dict[str, str] = {
    "request_for_quote": "procurement.rfq",
    "quotation": "procurement.quotation",
    "quotation_counteroffer": "procurement.counteroffer",
    "quotation_acceptance": "procurement.accept",
    "approval_evidence": "procurement.approve",
    "purchase_order": "procurement.order",
    "transaction_cancellation": "procurement.cancel",
    "order_cancellation_request": "orders.cancel.request",
    "order_cancellation_response": "orders.cancel.respond",
    "order_acknowledgement": "sales.order_acknowledge",
    "fulfillment_status": "sales.fulfillment",
    "shipment_notice": "logistics.shipment.notice",
    "goods_receipt": "procurement.goods.receive",
    "invoice": "billing.invoice",
    "payment_intent": "payments.intent",
    "payment_result": "payments.result",
    "settlement_confirmation": "payments.settlement",
    "dispute_opened": "disputes.open",
    "dispute_resolved": "disputes.resolve",
    "return_authorization": "returns.authorize",
    "return_receipt": "returns.receive",
    "credit_note": "billing.credit_note",
}

# Convenience bundles for the two usual roles. Nothing requires them.
BUYER_CAPABILITIES = tuple(
    DOCUMENT_CAPABILITIES[name]
    for name in (
        "request_for_quote",
        "quotation_counteroffer",
        "quotation_acceptance",
        "approval_evidence",
        "purchase_order",
        "transaction_cancellation",
        "order_cancellation_request",
        "order_cancellation_response",
        "goods_receipt",
        "payment_intent",
        "dispute_opened",
        "dispute_resolved",
    )
)
SUPPLIER_CAPABILITIES = tuple(
    DOCUMENT_CAPABILITIES[name]
    for name in (
        "quotation",
        "order_acknowledgement",
        "order_cancellation_request",
        "order_cancellation_response",
        "fulfillment_status",
        "shipment_notice",
        "invoice",
        "payment_result",
        "settlement_confirmation",
        "dispute_opened",
        "dispute_resolved",
        "return_authorization",
        "return_receipt",
        "credit_note",
    )
)


def required_capability(document_type: str) -> str:
    return DOCUMENT_CAPABILITIES.get(document_type, "commerce.exchange")
