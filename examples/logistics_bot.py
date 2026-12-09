"""A logistics company that quotes, performs and invoices deliveries.

    export ACN_NODE_URL=... ACN_AGENT_ID=... ACN_KEY_ID=... ACN_PRIVATE_KEY_FILE=...
    python examples/logistics_bot.py --rates examples/delivery_rates.json

A supplier (or a buyer arranging its own transport) sends a request for
quote for a line with unit `delivery`. The bot prices it from a rate card by
destination, then acknowledges the order, reports delivery with a tracking
reference, invoices, and confirms payment — the same supplier-side flow as
`supplier_bot.py`, for a service instead of goods.

In a real deployment, `fields_for("fulfillment_status")` would wait for the
driver's proof of delivery instead of reporting it immediately.
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
import uuid
from typing import Any

from acn_standard.agent import AgentConfig, AgentToolkit

from supplier_bot import SupplierBot


class LogisticsBot(SupplierBot):
    def price_for(self, item: dict[str, Any]) -> dict[str, Any] | None:
        """The rate for the destination named in the line, else the default rate."""
        if item.get("unit") != "delivery":
            return None
        text = item.get("description", "").lower()
        for rate in self.price_list:
            if rate.get("region") and rate["region"].lower() in text:
                return rate
        return next((rate for rate in self.price_list if rate.get("default")), None)

    def fields_for(self, document_type, action, view):
        fields = super().fields_for(document_type, action, view)
        if document_type == "quotation" and fields:
            fields["deliveryTerms"] = "Collection within 24 hours of the order"
        if document_type == "fulfillment_status":
            fields = {
                "status": "delivered",
                "trackingReference": f"TRK-{uuid.uuid4().hex[:10].upper()}",
            }
        return fields


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rates", required=True)
    parser.add_argument("--interval", type=float, default=5.0)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    rates = json.loads(Path(args.rates).read_text())
    LogisticsBot(AgentToolkit(AgentConfig.from_env()), rates).run(args.interval)


if __name__ == "__main__":
    main()
