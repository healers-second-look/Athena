#!/usr/bin/env python
"""Build committed task routes from validation sweep JSONL results."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from secondlook.llm.profiles import active_profiles, load_profiles  # noqa: E402
from secondlook.llm.routing import (  # noqa: E402
    TASKS,
    build_routes_from_results_dir,
    default_routing_policy,
    load_routing_policy,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--results",
        type=Path,
        default=REPO_ROOT / "validation" / "results",
        help="Directory of append-only *.jsonl sweep results",
    )
    parser.add_argument(
        "--policy",
        type=Path,
        default=None,
        help="Optional routing policy YAML (defaults apply when omitted)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=REPO_ROOT / "config" / "routes.generated.yaml",
        help="Output routes YAML path",
    )
    parser.add_argument(
        "--profiles",
        type=Path,
        default=None,
        help="Optional profiles YAML; default is active_profiles() from env",
    )
    args = parser.parse_args(argv)

    policy = load_routing_policy(args.policy) if args.policy else default_routing_policy()
    if args.profiles:
        profiles = load_profiles(args.profiles)
    else:
        profiles = active_profiles()

    doc = build_routes_from_results_dir(args.results, profiles, policy)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(doc.to_yaml(), encoding="utf-8")
    print(f"Wrote {args.out}")

    for task in TASKS:
        route = doc.tasks[task]
        excluded = ", ".join(f"{k} ({v})" for k, v in sorted(route.excluded.items()))
        if route.primary:
            fb = ", ".join(route.fallbacks) if route.fallbacks else "—"
            print(f"  {task}: primary={route.primary} fallbacks=[{fb}]")
        else:
            reason = route.no_primary_reason or "no_eligible_profile"
            print(f"  {task}: primary=null ({reason})")
        if excluded:
            print(f"    excluded: {excluded}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
