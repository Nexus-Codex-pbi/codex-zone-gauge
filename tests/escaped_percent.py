#!/usr/bin/env python3
"""Gauge-only escaped percent compatibility; use actual renderer and mock model metadata."""
import copy
from playwright.sync_api import sync_playwright
import formats
import harness

base = next(x for x in formats.cases() if x["name"] == "fmt-default__fraction__dpmodel__pressureDial__617x335")
tests = [
    (0.25, r"0.0\%", None, "25.0%"),
    (-0.25, r"0.0\%", None, "-25.0%"),
    (0.25, r"0.0\%", 2, "25.00%"),
    (-0.25, r"0.0\%", 2, "-25.00%"),
    (0., r"0.0\%", None, "0.0%"),
    (0.25, "0.0%", None, "25.0%"),
    (0.25, '0.0"%"', None, "0.3%"),
    (0.25, r'0.0\m', None, "0.3m"),
    (3., '0.00 "kPa; ±0.5"', None, "3.00 kPa; ±0.5"),
]
with sync_playwright() as p:
    browser = harness.launch(p, False)
    for n, mask, dp, expected in tests:
        case = copy.deepcopy(base)
        case["extra"]["rows"] = [dict(category="Engineering", value=n, target=n, comparison=n,
                                      minimum=min(0., n), maximum=max(1., n))]
        case["extra"]["formats"] = {role: mask for role in case["extra"]["formats"]}
        if dp is not None:
            case["objects"].setdefault("valueDisplay", {})["decimalPlaces"] = dp
        ctx, page, errors, receipts = harness.open_case(browser, harness.bundle_for("head"), "quirks", case)
        result = page.evaluate(formats.EXTRACT_JS)
        assert not errors and not receipts["failed"], (errors, receipts)
        assert result["value"] == expected and expected in result["aria"], (mask, n, dp, result)
        assert result["readout"] and expected in (result["readout"]["full"], result["readout"]["text"]), result
        if mask.endswith(r"\%") and dp is None:
            for t in result["tips"]:
                if t["displayName"] in ("Target", "Comparison"):
                    assert t["value"] == expected, (t, result)
        if mask.endswith(r"\%"):
            assert any(t["text"].startswith("100") and t["text"].endswith("%") for t in result["texts"]), result
        ctx.close()
        print("PASS", repr(mask), n, dp, expected, flush=True)
