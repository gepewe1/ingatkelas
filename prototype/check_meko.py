#!/usr/bin/env python3
"""Meko preflight: prove configuration + tool schemas before seeding.

    python3 check_meko.py            # mock check: no key, no network
    python3 check_meko.py --live     # needs MEKO_API_KEY in env/.env

Mock check (default) verifies the adapter wiring locally. Live check
spends the minimum possible quota: initialize + tools/list +
datapack_list (1 tool call), then snapshots the real tool schemas to
output/meko_tools_schema.json (contains no secret) and reports which
expected tools exist, which are missing, and whether datapack
'ingatkelas' is visible. Seeding must not start until this passes —
see MEKO_ACTIVATION.md. This script never creates an account, a
datapack, or an API key, and never prints the key.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ingatkelas.agent_mapping import validate_mapping
from ingatkelas.meko_client import (EXPECTED_TOOLS, MekoConfig,
                                    MekoError, MekoMCPClient, make_client)


def mock_check() -> int:
    config = MekoConfig.from_env(env={})  # empty env => mock default
    client = make_client(config)
    problems = validate_mapping()
    print(f"config: {json.dumps(config.public_summary())}")
    print(f"client: {type(client).__name__} mode={client.mode} "
          f"datapack={client.datapack_id}")
    print(f"agent mapping invariants: "
          f"{'OK' if not problems else problems}")
    print("mock check OK — no key, no network, $0. "
          "Live activation: MEKO_ACTIVATION.md")
    return 0 if not problems else 1


def live_check() -> int:
    config = MekoConfig.from_env()
    if config.mode != "live":
        print("MEKO_MODE is not 'live'. Set MEKO_MODE=live and "
              "MEKO_API_KEY in the local .env first "
              "(MEKO_ACTIVATION.md). Nothing was sent anywhere.",
              file=sys.stderr)
        return 2
    print(f"config: {json.dumps(config.public_summary())}")
    client = MekoMCPClient(config)
    tools = client.list_tools()
    names = {t.get("name") for t in tools if isinstance(t, dict)}
    missing = sorted(EXPECTED_TOOLS - names)
    extra = sorted(n for n in names - EXPECTED_TOOLS if n)
    print(f"tools/list: {len(names)} tools; expected present: "
          f"{len(EXPECTED_TOOLS & names)}/{len(EXPECTED_TOOLS)}")
    if missing:
        print(f"  MISSING expected tools: {missing} — fix the adapter "
              "mapping in ingatkelas/meko_client.py before seeding.")
    if extra:
        print(f"  additional tools available: {extra}")
    datapacks = client.datapack_list()
    text = json.dumps(datapacks, ensure_ascii=False)
    found = config.datapack_name in text
    print(f"datapack_list: '{config.datapack_name}' "
          f"{'FOUND' if found else 'NOT FOUND — check portal/datapack name'}")
    out = Path(__file__).parent / "output" / "meko_tools_schema.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(
        {"datapack_name": config.datapack_name, "tools": tools,
         "missing_expected": missing},
        ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"schema snapshot (no secret): {out}")
    print(f"live calls spent this run: {sum(client.call_counts.values())} "
          f"tool call(s) {dict(client.call_counts)}")
    return 0 if not missing and found else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--live", action="store_true",
                    help="actually contact Meko Cloud (needs key in .env)")
    args = ap.parse_args()
    try:
        return live_check() if args.live else mock_check()
    except MekoError as exc:
        print(f"preflight failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
