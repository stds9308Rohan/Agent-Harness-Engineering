"""CLI CI Quality Gate for the Contoso Retail evaluation suite (M6).

Usage:
    python scripts/run_eval.py                 # 6 golden cases (local demo or live provider)
    python scripts/run_eval.py --extended      # 9 cases (includes CR-1090, CR-1118, CR-1125)
    python scripts/run_eval.py --live          # use MODEL_PROVIDER from .env if configured
    python scripts/run_eval.py --json out.json # write machine-readable CI report
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from harness_lab.demo_client import resolve_chat_client  # noqa: E402
from harness_lab.evaluation import run_contoso_evaluation  # noqa: E402


async def _main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extended", action="store_true", help="Include extended cases (CR-1090, CR-1118, CR-1125)")
    parser.add_argument("--live", action="store_true", help="Use live MODEL_PROVIDER from .env when configured")
    parser.add_argument("--reps", type=int, default=1, help="Repetitions per golden case (default: 1)")
    parser.add_argument("--json", type=Path, help="Optional path to save JSON evaluation report")
    args = parser.parse_args()

    client, mode = resolve_chat_client(prefer_live=args.live)
    result = await run_contoso_evaluation(
        include_extended=args.extended,
        num_repetitions=args.reps,
        client=client,
    )
    result["mode"] = mode

    g = result["golden"]
    b = result["comparison"]["before_vague"]
    a = result["comparison"]["after_improved"]
    print(f"Mode:             {mode}")
    print(f"Policy:           {result['policy_id']} (as_of={result['as_of']})")
    print(f"GOLDEN SET:       {g['passed']}/{g['total']} passed")
    print(f"NAIVE OVERLAP:    {result['naive_overlap']['passed']}/{result['naive_overlap']['total']} passed")
    print(f"BEFORE (vague):   {b['passed']}/{b['total']} passed")
    print(f"AFTER (improved): {a['passed']}/{a['total']} passed")
    print()
    print("Per-check breakdown (Golden):")
    for name, counts in g["per_evaluator"].items():
        print(f"  {name:22} {counts['passed']} passed / {counts['failed']} failed")

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(f"\nReport written to {args.json}")

    if not result["ci_gate_passed"]:
        print("\nCI QUALITY GATE: FAILED")
        return 1
    print("\nCI QUALITY GATE: PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_main()))
