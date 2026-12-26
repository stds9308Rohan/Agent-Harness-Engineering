"""Shared enterprise tools for Agent Harness Engineering (M2, M4, M6, M8, MCP & A2A).

Every tool uses Agent Framework's ``@tool`` decorator with Pydantic field
descriptions and explicit ``approval_mode`` so they work identically across:
- Jupyter notebooks (M1-M8)
- Multi-agent workflows (M5)
- Evaluation harnesses (M6)
- Capstone agents (M8)
- Local MCP server (``harness_lab.mcp_server``)
- Interactive web studio (``app.server``)
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from typing import Annotated, Any

from agent_framework import tool
from pydantic import Field

REPO_ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = REPO_ROOT / "eval" / "contoso_catalog.json"
CYPHER_SCHEDULE_PATH = REPO_ROOT / "opening-demo" / "data" / "cypher2026.json"
DOCS_DIR = REPO_ROOT / "docs"

_MONTHS = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)

_CURRENCY_RATES_USD = {
    "USD": 1.0,
    "EUR": 0.92,
    "JPY": 157.0,
    "GBP": 0.79,
    "INR": 83.2,
    "SGD": 1.34,
    "AUD": 1.52,
    "CAD": 1.36,
}

_DEMO_WEATHER = {
    "tokyo": ("clear", 21, "Light breeze, ideal for walking in Shibuya and Asakusa."),
    "kyoto": ("partly cloudy", 19, "Mild afternoon; bring a light layer for evening."),
    "seattle": ("rainy", 14, "Steady drizzle expected — bring a compact umbrella."),
    "bengaluru": ("sunny", 28, "Warm afternoon; comfortable AC venues indoors."),
    "mumbai": ("humid", 31, "Warm coastal breeze; stay hydrated."),
    "london": ("cloudy", 15, "Overcast with occasional light showers."),
    "new york": ("sunny", 22, "Crisp and clear across Manhattan."),
    "paris": ("partly cloudy", 18, "Pleasant daylight hours for sightseeing."),
    "singapore": ("warm", 30, "Tropical humidity; brief afternoon shower possible."),
}

_UNIT_FACTORS: dict[tuple[str, str], tuple[float, float]] = {
    # (multiplier, offset) -> result = value * multiplier + offset
    ("mi", "km"): (1.60934, 0.0),
    ("km", "mi"): (0.621371, 0.0),
    ("lb", "kg"): (0.453592, 0.0),
    ("kg", "lb"): (2.20462, 0.0),
    ("gal", "l"): (3.78541, 0.0),
    ("l", "gal"): (0.264172, 0.0),
    ("ft", "m"): (0.3048, 0.0),
    ("m", "ft"): (3.28084, 0.0),
    ("c", "f"): (1.8, 32.0),
    ("f", "c"): (5.0 / 9.0, -32.0 * 5.0 / 9.0),
}

_UNIT_ALIASES = {
    "mile": "mi", "miles": "mi", "mi": "mi",
    "kilometer": "km", "kilometers": "km", "kilometre": "km", "km": "km",
    "pound": "lb", "pounds": "lb", "lb": "lb", "lbs": "lb",
    "kilogram": "kg", "kilograms": "kg", "kg": "kg",
    "gallon": "gal", "gallons": "gal", "gal": "gal",
    "liter": "l", "liters": "l", "litre": "l", "litres": "l", "l": "l",
    "foot": "ft", "feet": "ft", "ft": "ft",
    "meter": "m", "meters": "m", "metre": "m", "m": "m",
    "c": "c", "celsius": "c", "f": "f", "fahrenheit": "f",
}


def _load_catalog_data() -> dict[str, Any]:
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))


def _pretty_date(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{_MONTHS[d.month - 1]} {d.day}, {d.year}"


def canonical_order_id(order_id: str) -> str:
    """Normalize customer inputs like ``'#cr-1044'`` or ``' cr 1044 '`` to ``'CR-1044'``."""
    return order_id.strip().lstrip("#").replace(" ", "").upper()


@tool(approval_mode="never_require")
def lookup_order(
    order_id: Annotated[str, Field(description="The customer's order id, e.g. CR-1001.")],
) -> str:
    """Look up a Contoso Retail order: status, item, carrier, delivery date, and price."""
    catalog = _load_catalog_data()
    orders = {o["order_id"]: o for o in catalog["orders"]}
    oid = canonical_order_id(order_id)
    order = orders.get(oid)
    if order is None:
        return (
            f"NOT FOUND: there is no order {oid} in the Contoso order system. "
            "Do not guess a status; ask the customer to re-check the number "
            "or hand off to a human support agent."
        )
    when = order["delivered_date"] or order["eta"]
    when_str = f"{when} ({_pretty_date(when)})" if when else "not scheduled yet"
    label = "delivered" if order["delivered_date"] else "estimated delivery"
    return (
        f"Order {order['order_id']} | status: {order['status'].replace('_', ' ')} "
        f"| item: {order['item']} | carrier: {order['carrier'] or 'not assigned yet'} "
        f"| {label}: {when_str} | ordered: {order['order_date']} "
        f"| price: ${order['price_usd']:.2f}"
    )


@tool(approval_mode="never_require")
def check_return_eligibility(
    order_id: Annotated[str, Field(description="The customer's order id, e.g. CR-1133.")],
) -> str:
    """Decide whether a Contoso order can be returned under policy CONTOSO-RET-30."""
    catalog = _load_catalog_data()
    policy = catalog["policy"]
    as_of = date.fromisoformat(catalog["as_of"])
    orders = {o["order_id"]: o for o in catalog["orders"]}
    oid = canonical_order_id(order_id)
    order = orders.get(oid)
    if order is None:
        return (
            f"NOT FOUND: there is no order {oid} in the Contoso order system, so "
            "eligibility cannot be assessed. Do not guess; hand off to a human agent."
        )
    if not order["delivered_date"]:
        return (
            f"Order {oid} is NOT eligible yet: status is {order['status'].replace('_', ' ')} "
            f"and the {policy['return_window_days']}-day window (policy {policy['policy_id']}) "
            "starts at delivery."
        )
    if order["category"] in policy["excluded_categories"]:
        return (
            f"Order {oid} ({order['item']}) is NOT eligible: the "
            f"{order['category'].replace('_', ' ')} category is excluded from returns "
            f"under the {policy['return_window_days']}-day policy {policy['policy_id']}."
        )
    days = (as_of - date.fromisoformat(order["delivered_date"])).days
    if days <= policy["return_window_days"]:
        return (
            f"Order {oid} ({order['item']}) IS eligible: delivered {order['delivered_date']} "
            f"({_pretty_date(order['delivered_date'])}), {days} days ago, inside the "
            f"{policy['return_window_days']}-day return window (policy {policy['policy_id']})."
        )
    return (
        f"Order {oid} ({order['item']}) is NOT eligible: delivered {order['delivered_date']} "
        f"({_pretty_date(order['delivered_date'])}), {days} days ago — outside the "
        f"{policy['return_window_days']}-day return window (policy {policy['policy_id']}). "
        "Offer to escalate to a human agent."
    )


@tool(approval_mode="never_require")
def get_weather(
    location: Annotated[str, Field(description="City name, e.g. Tokyo, Seattle, Bengaluru.")],
) -> str:
    """Get weather forecast conditions for a travel city (deterministic local reference)."""
    key = location.strip().lower()
    if key in _DEMO_WEATHER:
        cond, temp_c, tip = _DEMO_WEATHER[key]
        return f"{location.strip()}: {cond}, high {temp_c}°C ({round(temp_c * 1.8 + 32)}°F). {tip}"
    temp_c = 16 + (sum(ord(ch) for ch in key) % 14)
    return f"{location.strip()}: partly cloudy, high {temp_c}°C ({round(temp_c * 1.8 + 32)}°F). Pack layers."


@tool(approval_mode="never_require")
def convert_currency(
    amount: Annotated[float, Field(description="Numeric amount to convert.")],
    to_currency: Annotated[str, Field(description="Target ISO currency code, e.g. JPY, EUR, INR, GBP.")],
    from_currency: Annotated[str, Field(description="Source ISO currency code (default USD).")] = "USD",
) -> str:
    """Convert an amount between supported currencies using reference demo rates."""
    src = from_currency.strip().upper()
    dst = to_currency.strip().upper()
    if src not in _CURRENCY_RATES_USD:
        return f"Unsupported source currency: {src}. Supported: {', '.join(sorted(_CURRENCY_RATES_USD))}."
    if dst not in _CURRENCY_RATES_USD:
        return f"Unsupported target currency: {dst}. Supported: {', '.join(sorted(_CURRENCY_RATES_USD))}."
    usd = amount / _CURRENCY_RATES_USD[src]
    converted = usd * _CURRENCY_RATES_USD[dst]
    return f"{amount:,.2f} {src} ≈ {converted:,.2f} {dst} (reference rate)"


@tool(approval_mode="never_require")
def convert_units(
    value: Annotated[float, Field(description="Numeric measurement value.")],
    from_unit: Annotated[str, Field(description="Source unit, e.g. mi, km, lb, kg, gal, l, c, f.")],
    to_unit: Annotated[str, Field(description="Target unit, e.g. km, mi, kg, lb, l, gal, f, c.")],
) -> str:
    """Convert common distance, weight, volume, and temperature units."""
    u1 = _UNIT_ALIASES.get(from_unit.strip().lower(), from_unit.strip().lower())
    u2 = _UNIT_ALIASES.get(to_unit.strip().lower(), to_unit.strip().lower())
    if u1 == u2:
        return f"{value} {u1} = {value:.2f} {u2}"
    factor = _UNIT_FACTORS.get((u1, u2))
    if factor is None:
        return f"Unsupported conversion: {from_unit} -> {to_unit}."
    result = value * factor[0] + factor[1]
    return f"{value} {u1} = {result:.2f} {u2}"


@tool(approval_mode="never_require")
def search_knowledge_base(
    query: Annotated[str, Field(description="Keywords to search across project docs and policies.")],
) -> str:
    """Search the local enterprise knowledge base (docs + Contoso policy) with source citations."""
    terms = [t for t in re.findall(r"[a-z0-9]+", query.lower()) if len(t) > 2]
    if not terms:
        return "Provide at least one keyword (3+ characters) to search."

    sources: list[tuple[str, str]] = []
    for md_file in sorted(DOCS_DIR.glob("*.md")) + [REPO_ROOT / "README.md", REPO_ROOT / "agenda.md"]:
        if md_file.exists():
            sources.append((md_file.relative_to(REPO_ROOT).as_posix(), md_file.read_text(encoding="utf-8", errors="ignore")))

    catalog = _load_catalog_data()
    sources.append((
        "eval/contoso_catalog.json#policy",
        f"Policy {catalog['policy']['policy_id']}: {catalog['policy']['summary']} "
        f"Excluded: {', '.join(catalog['policy']['excluded_categories'])}.",
    ))

    hits: list[tuple[int, str, str]] = []
    for src, text in sources:
        for para in re.split(r"\n\s*\n", text):
            clean = " ".join(para.split())
            if len(clean) < 25:
                continue
            low = clean.lower()
            score = sum(low.count(t) for t in terms)
            if score > 0:
                hits.append((score, src, clean[:260]))

    hits.sort(key=lambda h: -h[0])
    if not hits:
        return f"No knowledge-base matches found for '{query}'."
    return "\n".join(f"[{src}] {snippet}" for _, src, snippet in hits[:4])


@tool(approval_mode="never_require")
def search_conference_sessions(
    query: Annotated[str, Field(description="Keywords to search in Cypher 2026 titles, tracks, and descriptions.")],
    day: Annotated[int | None, Field(description="Optional conference day filter: 1, 2, or 3.")] = None,
) -> str:
    """Search the Cypher 2026 conference schedule snapshot with speaker and hall details."""
    if not CYPHER_SCHEDULE_PATH.exists():
        return "Cypher 2026 schedule snapshot is not present in opening-demo/data/cypher2026.json."
    data = json.loads(CYPHER_SCHEDULE_PATH.read_text(encoding="utf-8"))
    words = [w for w in query.lower().split() if len(w) > 2]
    scored = []
    for s in data.get("sessions", []):
        if day is not None and s.get("day") != day:
            continue
        hay = f"{s.get('title', '')} {s.get('description', '')} {s.get('category', '')}".lower()
        hits = sum(w in hay for w in words) if words else 1
        if hits:
            scored.append((hits, s))
    scored.sort(key=lambda x: (-x[0], x[1].get("day", 0), x[1].get("start", "")))
    if not scored:
        return f"No Cypher 2026 sessions matched '{query}'."
    lines = []
    for _, s in scored[:8]:
        sp = ", ".join(p.get("name", "") for p in s.get("speakers", [])) or "TBA"
        lines.append(
            f"{s['id']} | Day {s['day']} {s['start']}-{s['end']} | Hall {s['hall']} | "
            f"{s['category']} | {s['title']} ({sp})"
        )
    return "\n".join(lines)


def get_all_tools() -> list[Any]:
    """Return the complete Agent Harness Engineering tool belt."""
    return [
        lookup_order,
        check_return_eligibility,
        get_weather,
        convert_currency,
        convert_units,
        search_knowledge_base,
        search_conference_sessions,
    ]
