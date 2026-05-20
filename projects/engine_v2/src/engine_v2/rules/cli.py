"""CLI for Engine V2 rule repository operations."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Sequence

from engine_v2.rules import (
    build_ai_rule_authoring_contract,
    build_rule_approval_timeline,
    build_rule_profile_approval_event,
    build_rule_registry_index,
    get_builtin_rule_template,
    get_latest_rule_version,
    init_rule_repository,
    load_rule_profile_events,
    write_rule_release,
)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Manage Engine V2 rule repositories.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_repo = subparsers.add_parser("init-repo", help="Initialize a rule repository.")
    init_repo.add_argument("--root", required=True, help="Repository root directory.")

    release_rule = subparsers.add_parser("release-rule", help="Write a built-in rule release to the repository.")
    release_rule.add_argument("--root", required=True, help="Repository root directory.")
    release_rule.add_argument("--template-id", required=True, help="Built-in template id.")
    release_rule.add_argument("--actor", required=True, help="Release actor.")
    release_rule.add_argument(
        "--actor-role",
        required=True,
        choices=("rule_reviewer", "rule_admin"),
        help="Release actor role.",
    )
    release_rule.add_argument("--note", required=True, help="Release note.")
    release_rule.add_argument("--overwrite", action="store_true", help="Allow overwriting existing version files.")

    list_rules = subparsers.add_parser("list-rules", help="List rules in the repository.")
    list_rules.add_argument("--root", required=True, help="Repository root directory.")

    show_timeline = subparsers.add_parser("show-timeline", help="Show approval timeline for a rule version.")
    show_timeline.add_argument("--root", required=True, help="Repository root directory.")
    show_timeline.add_argument("--template-id", required=True, help="Template id.")
    show_timeline.add_argument("--version", type=int, default=None, help="Template version. Defaults to latest.")

    subparsers.add_parser(
        "show-authoring-contract",
        help="Show the machine-readable AI rule authoring contract.",
    )

    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.command == "init-repo":
        path = init_rule_repository(args.root)
        print(path)
        return 0

    if args.command == "release-rule":
        spec = get_builtin_rule_template(args.template_id)
        result = write_rule_release(
            args.root,
            spec,
            actor=args.actor,
            actor_role=args.actor_role,
            note=args.note,
            overwrite=args.overwrite,
        )
        print(json.dumps({key: str(value) for key, value in result.items()}, ensure_ascii=False))
        return 0

    if args.command == "list-rules":
        index = build_rule_registry_index(args.root)
        print(json.dumps(index, ensure_ascii=False, indent=2))
        return 0

    if args.command == "show-timeline":
        version = args.version
        if version is None:
            version = get_latest_rule_version(args.root, args.template_id)
        if version is None:
            raise SystemExit(f"No versions found for template_id={args.template_id!r}.")
        from engine_v2.rules import build_rule_storage_layout

        layout = build_rule_storage_layout(root=args.root, template_id=args.template_id, template_version=version)
        events = load_rule_profile_events(layout["approval_events_dir"])
        timeline = build_rule_approval_timeline(events)
        print(json.dumps(timeline, ensure_ascii=False, indent=2))
        return 0

    if args.command == "show-authoring-contract":
        contract = build_ai_rule_authoring_contract()
        print(json.dumps(contract, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    raise SystemExit(f"Unknown command: {args.command}")


__all__ = ["main"]


if __name__ == "__main__":
    raise SystemExit(main())
