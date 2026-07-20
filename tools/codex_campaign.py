from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.research_campaign import DEFAULT_CAMPAIGN_DB, freeze_shortlist, get_campaign, initialize_campaign


def _db_path(raw: str) -> Path:
    path = Path(raw or DEFAULT_CAMPAIGN_DB)
    return path if path.is_absolute() else ROOT / path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Manage Codex strategy-search campaigns.")
    parser.add_argument("--db", default=str(DEFAULT_CAMPAIGN_DB))
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init")
    init.add_argument("--campaign-id", required=True)
    init.add_argument("--max-candidates", required=True, type=int)
    init.add_argument("--familywise-alpha", type=float, default=0.05)
    init.add_argument("--sealed-protocol-sha256", required=True)
    init.add_argument("--research-contract", default="", help="Optional pre-registered research contract JSON.")
    status = sub.add_parser("status")
    status.add_argument("--campaign-id", required=True)
    freeze = sub.add_parser("freeze")
    freeze.add_argument("--campaign-id", required=True)
    freeze.add_argument("--candidate-id", action="append", default=[], required=True)
    protocol_hash = sub.add_parser("protocol-hash")
    protocol_hash.add_argument("--protocol", required=True)
    args = parser.parse_args(argv)
    if args.command == "protocol-hash":
        from app.strategy_validation.protocol import load_protocol, protocol_to_dict
        from core.research_identity import stable_hash

        protocol = load_protocol(Path(args.protocol))
        payload = {
            "protocol": str(Path(args.protocol)),
            "protocol_sha256": stable_hash(protocol_to_dict(protocol)),
        }
        print(json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True))
        return 0
    path = _db_path(args.db)
    if args.command == "init":
        research_contract = None
        if str(args.research_contract or "").strip():
            research_contract = json.loads(Path(args.research_contract).read_text(encoding="utf-8"))
            if not isinstance(research_contract, dict):
                raise ValueError("research contract must contain a JSON object")
        payload = initialize_campaign(
            path,
            campaign_id=args.campaign_id,
            max_candidates=args.max_candidates,
            sealed_protocol_sha256=args.sealed_protocol_sha256,
            familywise_alpha=args.familywise_alpha,
            research_contract=research_contract,
        )
    elif args.command == "freeze":
        payload = freeze_shortlist(path, campaign_id=args.campaign_id, candidate_ids=list(args.candidate_id))
    else:
        payload = get_campaign(path, campaign_id=args.campaign_id)
    print(json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
