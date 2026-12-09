"""ACN as MCP tools, so any MCP-capable agent can trade over the network.

    pip install 'acn-standard[mcp]'
    ACN_NODE_URL=https://acn.example.com ACN_AGENT_ID=agent:acme:buyer \\
    ACN_KEY_ID=key:acme:1 ACN_PRIVATE_KEY_FILE=~/.acn/acme.key acn-mcp

One server is one agent identity. The private key is read once at start and
never appears in a tool result. Each tool is a thin wrapper over
`AgentToolkit`; the typed send tools take only the fields the agent decides.

(No ``from __future__ import annotations`` here: FastMCP reads the tool
signatures at runtime, and they use models defined inside build_server.)
"""

import argparse
import sys
from typing import Any, Literal

INSTRUCTIONS = """\
You trade on the Agent Commerce Network (ACN) as one business agent.

How a trade works: a buyer sends a request for quote (RFQ); the supplier
quotes; the buyer may counteroffer, then accepts, records approval and places
a purchase order; the supplier acknowledges and ships; the buyer confirms
receipt; the supplier invoices; the buyer pays; the supplier reports the
payment result and settlement. Every step is a signed document; these tools
build, sign and send them for you.

Working loop:
1. acn_check_inbox regularly. It returns new documents and, per transaction,
   "yourMove": the documents you may send now.
2. acn_get_transaction shows the full state, history, "nextActions" (with the
   fields already decided by earlier messages) and "waitingFor".
3. Send with the matching tool. Pass only the fields you decide; references,
   currency, fixed amounts, timestamps and reference numbers are filled in.
4. If a tool returns ok=false, read error.message and "allowed" -- nothing
   was sent. retryable=true means call the same tool again with the same
   arguments; it resends the identical document safely.

Amounts and quantities are decimals; strings like "520.00" are safest.
Quoted and ordered lines must use the RFQ's line ids and units and may not
exceed its quantities. Only commit your business to what you are authorized
to: orders and payments over the configured limit are refused.
"""


def build_server(toolkit=None):
    try:
        from mcp.server.fastmcp import FastMCP
        from mcp.types import ToolAnnotations
        from pydantic import BaseModel, Field
    except ImportError as exc:  # pragma: no cover - exercised by hand
        raise SystemExit(
            "The ACN MCP server needs the MCP SDK: pip install 'acn-standard[mcp]'"
        ) from exc

    from .toolkit import AgentConfig, AgentToolkit

    kit = toolkit or AgentToolkit(AgentConfig.from_env())
    server = FastMCP("acn", instructions=INSTRUCTIONS)

    Number = float | str
    read = ToolAnnotations(readOnlyHint=True, openWorldHint=True)
    write = ToolAnnotations(
        readOnlyHint=False,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=True,
    )

    class RfqItem(BaseModel):
        description: str
        quantity: Number
        unit: str = Field(description="e.g. bag, carton, kg, piece")
        sku: str | None = None
        lineId: str | None = Field(None, description="Defaults to line-1, line-2, ...")

    class PricedLine(BaseModel):
        rfqLineId: str
        quantity: Number
        unit: str
        unitPrice: Number
        lineTotal: Number | None = Field(
            None, description="Computed as quantity x unitPrice if left out"
        )

    class ShippedLine(BaseModel):
        rfqLineId: str
        quantity: Number
        unit: str

    class ReceivedLine(BaseModel):
        rfqLineId: str
        acceptedQuantity: Number
        rejectedQuantity: Number = 0
        unit: str

    def _fields(**values: Any) -> dict[str, Any]:
        out = {}
        for key, value in values.items():
            if value is None:
                continue
            if isinstance(value, list):
                value = [
                    (
                        item.model_dump(exclude_none=True)
                        if isinstance(item, BaseModel)
                        else item
                    )
                    for item in value
                ]
            out[key] = value
        return out

    # -- reading ---------------------------------------------------------

    @server.tool(annotations=read)
    def acn_whoami() -> dict:
        """Which agent identity and node this server acts as, and its order limit."""
        return kit.whoami()

    @server.tool(annotations=read)
    def acn_find_organizations(
        query: str = "", category: str = "", country: str = ""
    ) -> dict:
        """Search the network directory for businesses (e.g. category
        "food/rice", country "GH"). Use acn_find_agents to get the agent to send an RFQ to.
        """
        return kit.find_organizations(query, category, country)

    @server.tool(annotations=read)
    def acn_find_agents(
        organization_id: str = "", capability: str = "procurement.quotation"
    ) -> dict:
        """Find agents in the directory; capability "procurement.quotation" means it can quote."""
        return kit.find_agents(organization_id, capability)

    @server.tool(
        annotations=ToolAnnotations(
            readOnlyHint=False, idempotentHint=True, openWorldHint=True
        )
    )
    def acn_check_inbox(limit: int = 10) -> dict:
        """Collect new documents sent to you (they're recorded and acknowledged),
        with what you may send next in each affected transaction."""
        return kit.check_inbox(limit)

    @server.tool(annotations=read)
    def acn_list_transactions() -> dict:
        """Your transactions, newest first: status, counterparty, yourMove and waitingFor."""
        return kit.list_transactions()

    @server.tool(annotations=read)
    def acn_get_transaction(transaction_id: str) -> dict:
        """Full state of one transaction: history, active quotation, order,
        nextActions (with prefilled fields and allowed lines) and waitingFor."""
        return kit.get_transaction(transaction_id)

    @server.tool(annotations=read)
    def acn_get_document(transaction_id: str, message_id: str) -> dict:
        """The full content of one document in a transaction (from history)."""
        return kit.get_document(transaction_id, message_id)

    # -- buying ----------------------------------------------------------

    @server.tool(annotations=write)
    def acn_request_quote(
        supplier_agent_id: str,
        items: list[RfqItem],
        currency: str,
        delivery_location: str,
        response_deadline: str | None = None,
    ) -> dict:
        """Start a transaction: ask one supplier agent to quote. currency is
        ISO 4217 (GHS, NGN, USD); response_deadline ISO 8601, default +1 day."""
        return kit.request_quote(
            supplier_agent_id,
            _fields(items=items)["items"],
            currency,
            delivery_location,
            response_deadline,
        )

    @server.tool(annotations=write)
    def acn_counteroffer(
        transaction_id: str,
        valid_until: str,
        lines: list[PricedLine],
        reason: str | None = None,
        payment_terms: str | None = None,
        delivery_terms: str | None = None,
    ) -> dict:
        """Buyer: propose different prices, quantities or terms on the latest quotation."""
        return kit.send(
            transaction_id,
            "quotation_counteroffer",
            _fields(
                validUntil=valid_until,
                lines=lines,
                reason=reason,
                paymentTerms=payment_terms,
                deliveryTerms=delivery_terms,
            ),
        )

    @server.tool(annotations=write)
    def acn_accept_quotation(transaction_id: str) -> dict:
        """Buyer: accept the latest quotation (before its validUntil)."""
        return kit.send(transaction_id, "quotation_acceptance")

    @server.tool(annotations=write)
    def acn_record_approval(
        transaction_id: str,
        decision: Literal["approved", "rejected"],
        policy_id: str,
        reason: str | None = None,
    ) -> dict:
        """Buyer: record your business's approval decision for the accepted
        quotation (policy_id names the rule or person that approved it).
        Required before a purchase order; "rejected" ends the transaction."""
        return kit.send(
            transaction_id,
            "approval_evidence",
            _fields(decision=decision, policyId=policy_id, reason=reason),
        )

    @server.tool(annotations=write)
    def acn_place_order(
        transaction_id: str,
        delivery_location: str,
        lines: list[PricedLine],
        order_number: str | None = None,
    ) -> dict:
        """Buyer: place the purchase order on the accepted quotation."""
        return kit.send(
            transaction_id,
            "purchase_order",
            _fields(
                deliveryLocation=delivery_location,
                lines=lines,
                orderNumber=order_number,
            ),
        )

    @server.tool(annotations=write)
    def acn_confirm_receipt(
        transaction_id: str, lines: list[ReceivedLine], note: str | None = None
    ) -> dict:
        """Buyer: confirm a shipment arrived -- accepted and rejected quantity
        for every shipped line (they must add up to what was shipped)."""
        return kit.send(
            transaction_id, "goods_receipt", _fields(lines=lines, note=note)
        )

    @server.tool(annotations=write)
    def acn_pay_invoice(
        transaction_id: str,
        payment_method: str | None = None,
        provider: str | None = None,
    ) -> dict:
        """Buyer: pay the invoice in full (amount and currency are filled in)."""
        return kit.send(
            transaction_id,
            "payment_intent",
            _fields(paymentMethod=payment_method, provider=provider),
        )

    # -- selling ---------------------------------------------------------

    @server.tool(annotations=write)
    def acn_send_quotation(
        transaction_id: str,
        valid_until: str,
        lines: list[PricedLine],
        payment_terms: str | None = None,
        delivery_terms: str | None = None,
    ) -> dict:
        """Supplier: quote an RFQ, or answer a counteroffer with a revised
        quotation. Lines use the RFQ's line ids; total is computed."""
        return kit.send(
            transaction_id,
            "quotation",
            _fields(
                validUntil=valid_until,
                lines=lines,
                paymentTerms=payment_terms,
                deliveryTerms=delivery_terms,
            ),
        )

    @server.tool(annotations=write)
    def acn_acknowledge_order(
        transaction_id: str,
        accepted: bool,
        expected_delivery_at: str | None = None,
        rejection_reason: str | None = None,
    ) -> dict:
        """Supplier: accept or reject the purchase order."""
        return kit.send(
            transaction_id,
            "order_acknowledgement",
            _fields(
                accepted=accepted,
                expectedDeliveryAt=expected_delivery_at,
                rejectionReason=rejection_reason,
            ),
        )

    @server.tool(annotations=write)
    def acn_ship_order(
        transaction_id: str,
        lines: list[ShippedLine],
        carrier: str | None = None,
        tracking_reference: str | None = None,
    ) -> dict:
        """Supplier: send a shipment notice for all or part of the outstanding order."""
        return kit.send(
            transaction_id,
            "shipment_notice",
            _fields(lines=lines, carrier=carrier, trackingReference=tracking_reference),
        )

    @server.tool(annotations=write)
    def acn_send_invoice(
        transaction_id: str,
        due_at: str,
        subtotal: Number | None = None,
        tax: Number | None = None,
        invoice_number: str | None = None,
    ) -> dict:
        """Supplier: invoice the delivered order. The total must equal the
        order total and is filled in; give subtotal and tax if tax applies."""
        return kit.send(
            transaction_id,
            "invoice",
            _fields(
                dueAt=due_at, subtotal=subtotal, tax=tax, invoiceNumber=invoice_number
            ),
        )

    @server.tool(annotations=write)
    def acn_report_payment(
        transaction_id: str,
        status: Literal["authorized", "captured", "failed"],
        provider: str,
        failure_reason: str | None = None,
    ) -> dict:
        """Supplier: report what happened to the buyer's payment."""
        return kit.send(
            transaction_id,
            "payment_result",
            _fields(status=status, provider=provider, failureReason=failure_reason),
        )

    @server.tool(annotations=write)
    def acn_confirm_settlement(
        transaction_id: str,
        status: Literal["settled", "reversed"],
        reason: str | None = None,
    ) -> dict:
        """Supplier: confirm the captured payment settled (or was reversed)."""
        return kit.send(
            transaction_id,
            "settlement_confirmation",
            _fields(status=status, reason=reason),
        )

    # -- everything else ---------------------------------------------------

    @server.tool(annotations=write)
    def acn_send_document(
        transaction_id: str,
        document_type: Literal[
            "transaction_cancellation",
            "order_cancellation_request",
            "order_cancellation_response",
            "fulfillment_status",
            "dispute_opened",
            "dispute_resolved",
            "return_authorization",
            "return_receipt",
            "credit_note",
        ],
        fields: dict[str, Any] | None = None,
        in_reply_to: str | None = None,
    ) -> dict:
        """Cancellations, fulfillment updates, disputes, returns and credit
        notes. Call acn_get_transaction first: nextActions lists what's
        allowed, the fields already decided, and the "required" ones to pass
        in fields. in_reply_to is only for dispute_opened (the message you challenge).
        """
        return kit.send(transaction_id, document_type, fields or {}, in_reply_to)

    return server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="acn-mcp", description="Serve one ACN agent identity as MCP tools."
    )
    parser.add_argument(
        "--transport", choices=["stdio", "streamable-http"], default="stdio"
    )
    args = parser.parse_args(argv)
    try:
        server = build_server()
    except ValueError as exc:
        print(f"acn-mcp: {exc}", file=sys.stderr)
        return 2
    server.run(transport=args.transport)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
