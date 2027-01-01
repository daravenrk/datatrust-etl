"""Explicit, versioned rules. No heuristic changes to ambiguous records."""
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
import re
from typing import Any

HEADERS = ("source_system", "order_id", "line_no", "sku", "quantity", "unit_price", "currency", "status", "order_date")
MAX_INT = 2**31 - 1
MAX_CENTS = 999_999_999_999


@dataclass
class Candidate:
    raw: dict[str, str]
    file_name: str
    record_no: int
    key: str | None = None
    value: dict[str, Any] = field(default_factory=dict)
    changes: list[tuple[str, str, str, str]] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    decision: str = "quarantined"
    winner: tuple[str, int] | None = None


def validate_rules(rules: dict) -> None:
    required = {"version", "source_date_formats", "allowed_skus", "sku_aliases", "allowed_currencies", "status_aliases"}
    if not isinstance(rules, dict) or set(rules) != required or not isinstance(rules["version"], str) or not rules["version"]:
        raise ValueError("Invalid rule configuration structure")
    for field_name in ("allowed_skus", "allowed_currencies"):
        values = rules[field_name]
        if not isinstance(values, list) or not values or not all(isinstance(v, str) and v and v == v.strip().upper() for v in values) or len(set(values)) != len(values):
            raise ValueError(f"Invalid {field_name}")
    for field_name in ("source_date_formats", "sku_aliases", "status_aliases"):
        values = rules[field_name]
        if not isinstance(values, dict) or not values or not all(isinstance(k, str) and k and isinstance(v, str) and v for k, v in values.items()):
            raise ValueError(f"Invalid {field_name}")
    if not set(rules["source_date_formats"].values()) <= {"%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y"}:
        raise ValueError("Unsupported date format")
    if not set(rules["sku_aliases"].values()) <= set(rules["allowed_skus"]):
        raise ValueError("SKU alias references unapproved SKU")
    if not set(rules["status_aliases"].values()) <= {"OPEN", "SHIPPED", "CANCELLED"}:
        raise ValueError("Unapproved canonical status")


def _positive_int(raw: str) -> int | None:
    s = raw.strip()
    if not re.fullmatch(r"[0-9]{1,10}", s):
        return None
    n = int(s)
    return n if 0 < n <= MAX_INT else None


def evaluate(raw: dict[str, str], file_name: str, record_no: int, rules: dict) -> Candidate:
    c = Candidate(raw, file_name, record_no)

    def change(field_name: str, canonical: str, rule_id: str) -> None:
        if raw[field_name] != canonical:
            c.changes.append((field_name, rule_id, raw[field_name], canonical))

    source = raw["source_system"].strip()
    date_fmt = rules["source_date_formats"].get(source)
    if date_fmt is None:
        c.reasons.append("UNKNOWN_SOURCE")
    order = raw["order_id"].strip().upper()
    line = _positive_int(raw["line_no"])
    if not re.fullmatch(r"ORD-[0-9]{1,20}", order):
        c.reasons.append("INVALID_ORDER_ID")
    elif line is not None:
        c.key = f"{order}:{line}"
        c.value.update(order_id=order, line_no=line)
        change("order_id", order, "ORDER_ID_NORMALIZE")
        change("line_no", str(line), "LINE_NO_NORMALIZE")
    if line is None:
        c.reasons.append("INVALID_LINE_NO")

    sku_input = raw["sku"].strip().upper()
    sku = rules["sku_aliases"].get(sku_input, sku_input)
    if sku not in rules["allowed_skus"]:
        c.reasons.append("UNKNOWN_SKU")
    else:
        c.value["sku"] = sku
        change("sku", sku, "APPROVED_SKU_ALIAS" if sku != sku_input else "SKU_NORMALIZE")

    qty = _positive_int(raw["quantity"])
    if qty is None:
        c.reasons.append("INVALID_QUANTITY")
    else:
        c.value["quantity"] = qty
        change("quantity", str(qty), "QUANTITY_NORMALIZE")

    price = raw["unit_price"].strip()
    if not re.fullmatch(r"[0-9]{1,10}(?:\.[0-9]{1,2})?", price):
        c.reasons.append("INVALID_PRICE")
    else:
        cents = int(Decimal(price) * 100)
        if cents > MAX_CENTS:
            c.reasons.append("INVALID_PRICE")
        else:
            c.value["unit_price_cents"] = cents
            change("unit_price", f"{Decimal(cents) / 100:.2f}", "PRICE_FORMAT")

    currency = raw["currency"].strip().upper()
    if currency not in rules["allowed_currencies"]:
        c.reasons.append("UNKNOWN_CURRENCY")
    else:
        c.value["currency"] = currency
        change("currency", currency, "CURRENCY_NORMALIZE")

    status_input = raw["status"].strip().upper()
    status = rules["status_aliases"].get(status_input)
    if status is None:
        c.reasons.append("UNKNOWN_STATUS")
    else:
        c.value["status"] = status
        change("status", status, "APPROVED_STATUS_ALIAS" if status != status_input else "STATUS_NORMALIZE")

    date = raw["order_date"].strip()
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
            parsed = datetime.strptime(date, "%Y-%m-%d").date()
        elif date_fmt and date_fmt != "%Y-%m-%d" and re.fullmatch(r"\d{2}/\d{2}/\d{4}", date):
            parsed = datetime.strptime(date, date_fmt).date()
        else:
            raise ValueError("unapproved format")
        canonical = parsed.isoformat()
        c.value["order_date"] = canonical
        change("order_date", canonical, "SOURCE_DATE_CONTRACT")
    except ValueError:
        c.reasons.append("INVALID_OR_AMBIGUOUS_DATE")
    if not c.reasons:
        c.decision = "corrected" if c.changes else "accepted"
    return c


def reconcile(candidates: list[Candidate]) -> list[Candidate]:
    """Fail closed for conflicting values or invalid peers with the same key."""
    groups: dict[str, list[Candidate]] = {}
    for c in candidates:
        if c.key:
            groups.setdefault(c.key, []).append(c)
    for records in groups.values():
        records.sort(key=lambda c: (c.file_name, c.record_no))
        if any(c.reasons for c in records):
            if len(records) > 1:
                for c in records:
                    c.decision = "quarantined"
                    if "KEY_HAS_INVALID_PEER" not in c.reasons:
                        c.reasons.append("KEY_HAS_INVALID_PEER")
            continue
        if any(c.value != records[0].value for c in records[1:]):
            for c in records:
                c.decision = "quarantined"
                c.reasons.append("CROSS_SOURCE_CONFLICT")
        else:
            winner = records[0]
            for c in records[1:]:
                c.decision = "duplicate"
                c.reasons.append("EXACT_CANONICAL_DUPLICATE")
                c.winner = (winner.file_name, winner.record_no)
    return candidates
