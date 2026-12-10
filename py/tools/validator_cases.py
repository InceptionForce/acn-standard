"""Mutated envelopes with the Python validator's verdict on each.

Another implementation's validator must reach the same verdicts. CI writes
these cases and the TypeScript SDK checks itself against them
(npm/test/differential.mjs); an implementer in any language can do the same:

    python py/tools/validator_cases.py cases.json [--count N] [--seed S]

Each case is {"envelope": ..., "valid": bool, "error": str | null, "mutation": str}.
Mutations are deterministic for a given seed. Timestamps are only ever
replaced with RFC 3339 values or values Python also rejects, because
Python's datetime.fromisoformat accepts some non-RFC 3339 forms that a
stricter validator is right to refuse.
"""

from __future__ import annotations

import argparse
import copy
from decimal import Decimal, localcontext
import json
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "py" / "src"))
from open_acn import conformance_directory, validate_envelope  # noqa: E402
from open_acn.validation import ContractError  # noqa: E402

TIMESTAMPS = [
    "2026-12-08T10:00:00Z",
    "2026-12-08T10:00:00.5+02:00",
    "2030-01-01T00:00:00-05:30",
    "2026-12-08t10:00:00Z",
    "2000-02-29T00:00:00Z",
    "2099-12-31T23:59:59.999999999Z",
    "2020-01-01T00:00:00Z",
    # rejected by both
    "2026-02-30T10:00:00Z",
    "2026-12-08T10:00:00",
    "2026-12-08",
    "2026-12-08T25:00:00Z",
    "2026-12-08T10:00:00+24:00",
    "2026-12-08T10:00:00z",
    "2026-12-08T23:59:60Z",
    "not a date",
    "",
]
DECIMALS = [
    "0",
    "1",
    "1.0",
    "1.00",
    "10.10",
    "0.01",
    "01",
    "-1",
    "1e3",
    "1.234",
    "1.2345678",
    "99999999999999999999999999.99",
    "123456789012345678901234567890",
    "0.000001",
    "3.333333",
    " 1",
    "1,000",
    "",
]
STRINGS = [
    "",
    "x",
    "msg_short",
    "msg_abcdefgh",
    "txn_abcdefgh",
    "agent:ab",
    "agent:abc",
    "USD",
    "usd",
    "GHS1",
    "org:company-a",
    "é" * 129,
    "é" * 128,
    "a" * 501,
]
ODD = [None, True, False, 0, 1, 1.5, [], {}, [1], {"a": 1}]


def paths(value, prefix=()):
    """Every path into a JSON value."""
    yield prefix
    if isinstance(value, dict):
        for key, item in value.items():
            yield from paths(item, prefix + (key,))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from paths(item, prefix + (index,))


def get(value, path):
    for part in path:
        value = value[part]
    return value


def put(value, path, item):
    get(value, path[:-1])[path[-1]] = item


BIG = [
    "12345678901234567",
    "12345678901234.5",
    "99999999999999.999999",
    "123456789012345.123456",
    "7",
    "0.000001",
    "31415926535897932384626",
]


def precision(envelope, rng):
    """A one-line order whose quantity x price needs more than 28 digits.

    Python's default decimal context rounds the product to 28 significant
    digits, so its line total is the rounded value, not the exact one. Both
    are offered; a validator with different arithmetic disagrees on one.
    """
    value = copy.deepcopy(envelope)
    quantity, price = rng.choice(BIG), rng.choice(BIG)
    product = Decimal(quantity) * Decimal(price)  # rounded, as the validator does
    with localcontext() as context:
        context.prec = 100
        exact = Decimal(quantity) * Decimal(price)
    total = rng.choice([product, exact])
    text = format(total, "f")
    if "." in text:
        whole, fraction = text.split(".")
        text = whole if not fraction.strip("0") else f"{whole}.{fraction.rstrip('0')}"
    document = value["document"]
    document["lines"] = [
        {
            **document["lines"][0],
            "quantity": quantity,
            "unitPrice": price,
            "lineTotal": text,
        }
    ]
    document["total"] = text
    return value, f"precision {quantity} x {price} = {text}"


def mutate(envelope, rng):
    if (
        envelope.get("documentType")
        in ("quotation", "quotation_counteroffer", "purchase_order")
        and rng.random() < 0.3
        and isinstance(envelope.get("document"), dict)
        and isinstance(envelope["document"].get("lines"), list)
        and envelope["document"]["lines"]
        and isinstance(envelope["document"]["lines"][0], dict)
    ):
        return precision(envelope, rng)
    value = copy.deepcopy(envelope)
    candidates = [path for path in paths(value) if path]
    path = rng.choice(candidates)
    leaf = path[-1]
    current = get(value, path)
    parent = get(value, path[:-1])
    kind = rng.choice(
        [
            "delete",
            "odd",
            "string",
            "decimal",
            "timestamp",
            "duplicate",
            "unknown",
            "swap-type",
            "total",
            "big",
            "extension",
        ]
    )
    if kind == "delete" and isinstance(parent, dict):
        del parent[leaf]
    elif kind == "delete" and isinstance(parent, list):
        parent.pop(leaf)
    elif kind == "odd":
        put(value, path, copy.deepcopy(rng.choice(ODD)))
    elif kind == "string":
        put(value, path, rng.choice(STRINGS))
    elif kind == "decimal":
        put(value, path, rng.choice(DECIMALS))
    elif kind == "timestamp":
        if isinstance(current, str) and current[:2] in {"20", "19"} and "T" in current:
            put(value, path, rng.choice(TIMESTAMPS))
        else:
            put(value, path, rng.choice(TIMESTAMPS))
    elif kind == "duplicate" and isinstance(current, list) and current:
        current.append(copy.deepcopy(current[0]))
    elif (
        kind == "duplicate"
        and isinstance(parent, dict)
        and leaf in {"lineId", "rfqLineId"}
    ):
        put(value, path, rng.choice([1, True, 1.0, "line-1", "line-2"]))
    elif kind == "unknown" and isinstance(current, dict):
        current[rng.choice(["extra", "Total", "note", "reason"])] = "x"
    elif kind == "swap-type":
        value["documentType"] = rng.choice(
            [
                "quotation",
                "invoice",
                "request_for_quote",
                "credit_note",
                "unknown",
                None,
                ["x"],
            ]
        )
    elif (
        kind == "total"
        and isinstance(current, str)
        and current.replace(".", "").isdigit()
    ):
        put(value, path, str(round(float(current) + rng.choice([-0.01, 0.01, 1]), 2)))
    elif (
        kind == "big"
        and isinstance(current, str)
        and current.replace(".", "").isdigit()
    ):
        put(
            value,
            path,
            rng.choice(["9" * 27 + ".99", "1" * 30, "12345678901234.123456"]),
        )
    elif kind == "extension":
        value["extensions"] = rng.choice(
            [
                None,
                [],
                {"acn.network": {"productCategories": ["construction/roofing"]}},
                {"acn.network": {"productCategories": ["a", "a"]}},
                {"acn.network": {"productCategories": None}},
                {"acn.network": None},
                {"Bad": 1},
                {"vendor.thing": {"any": "value"}},
                {
                    "acn.network": {
                        "reservationEvidence": {
                            "reservationId": "r1",
                            "quotationMessageId": "msg_quote00001",
                            "provider": "p",
                            "expiresAt": rng.choice(TIMESTAMPS),
                            "evidenceHash": "sha256:" + "a" * 64,
                        }
                    }
                },
            ]
        )
    else:
        put(value, path, copy.deepcopy(rng.choice(ODD + STRINGS)))
    return value, f"{kind} at {'/'.join(map(str, path))}"


def verdict(envelope):
    try:
        validate_envelope(copy.deepcopy(envelope))
        return True, None
    except ContractError as exc:
        return False, str(exc)
    except Exception as exc:  # a type error in Python is still a refusal
        return False, f"{type(exc).__name__}: {exc}"


def sources():
    corpus = conformance_directory()
    for path in sorted((corpus / "valid").glob("*.json")):
        yield json.loads(path.read_text())
    for path in sorted((corpus / "sequences").glob("*.json")):
        for step in json.loads(path.read_text())["steps"]:
            yield step["envelope"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("output", type=Path)
    parser.add_argument("--count", type=int, default=5000)
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()
    rng = random.Random(args.seed)
    bases = list(sources())
    cases = []
    for base in bases:
        valid, error = verdict(base)
        cases.append(
            {"envelope": base, "valid": valid, "error": error, "mutation": "none"}
        )
    while len(cases) < args.count:
        envelope, mutation = rng.choice(bases), None
        for _ in range(rng.choice([1, 1, 1, 2, 3])):
            envelope, mutation = mutate(envelope, rng)
        valid, error = verdict(envelope)
        cases.append(
            {"envelope": envelope, "valid": valid, "error": error, "mutation": mutation}
        )
    args.output.write_text(json.dumps(cases))
    accepted = sum(case["valid"] for case in cases)
    print(
        f"wrote {len(cases)} cases to {args.output}: {accepted} valid, "
        f"{len(cases) - accepted} invalid"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
