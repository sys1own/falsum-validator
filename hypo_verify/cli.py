"""Command line entry point: ``hypo-verify serve | run | vault``."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Optional, Sequence

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_NOT_CONFIGURED = 3
EXIT_NOT_VERIFIED = 4


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="hypo-verify", description="Physics and technology hypothesis falsifier/verifier")
    parser.add_argument("--workspace", default=None, help="workspace directory (default: ./workspace or HYPO_WORKSPACE_DIR)")
    sub = parser.add_subparsers(dest="command", required=True)

    serve = sub.add_parser("serve", help="launch the web console")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--provider", default=None, help="LLM provider override (deepseek, gemini, openai, ...)")

    run = sub.add_parser("run", help="run the five-stage pipeline once on a hypothesis")
    run.add_argument("question", help="the hypothesis, in natural language")
    run.add_argument("--provider", default=None)
    run.add_argument("--json", action="store_true", help="print the full receipt as JSON")

    vault = sub.add_parser("vault", help="inspect the Research Vault")
    vsub = vault.add_subparsers(dest="vault_command", required=True)
    vsub.add_parser("list", help="list archived runs")
    show = vsub.add_parser("show", help="print one run's report")
    show.add_argument("run_id")
    verify = vsub.add_parser("verify", help="verify a run's manifest and certificate receipt")
    verify.add_argument("run_id")
    export = vsub.add_parser("export", help="write a leak-scanned zip of one run")
    export.add_argument("run_id")
    export.add_argument("--out", default=None, help="output path (default: <run_id>.hypo-research.zip)")
    return parser


def _cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    from .server import create_app

    app = create_app(workspace_root=args.workspace, provider=args.provider)
    print(f"hypo-verify console on http://{args.host}:{args.port}/ (workspace: {app.state.hypo_state.workspace_root.name})")
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    return EXIT_OK


def _cmd_run(args: argparse.Namespace) -> int:
    from .research.broadcaster import ResearchEventBroadcaster
    from .research.pipeline import HypothesisPipeline
    from .research.search import LiteratureSearchClient
    from .server import _nl_llm_callable, _offline_literature, get_state

    state = get_state(args.workspace, provider=args.provider)
    nl_caller = _nl_llm_callable(state)
    if nl_caller is None:
        print("error: no LLM provider is configured. Set HYPO_API_KEY or a provider key such as DEEPSEEK_API_KEY.", file=sys.stderr)
        return EXIT_NOT_CONFIGURED
    broadcaster = ResearchEventBroadcaster()
    search = LiteratureSearchClient(state.workspace_root / ".hypo" / "literature_cache", offline=_offline_literature())

    async def _progress(channel: str, payload: dict) -> None:
        event = payload.get("event", "log")
        message = payload.get("message") or payload.get("query") or ""
        if channel == "activity_log" and message:
            print(f"[{payload.get('stage', '')}] {message}", file=sys.stderr)
        broadcaster.publish(channel, event, {k: v for k, v in payload.items() if k != "event"}, run_uid="cli")

    scratch = state.workspace_root / ".hypo" / "runs" / "cli"
    scratch.mkdir(parents=True, exist_ok=True)
    pipeline = HypothesisPipeline(scratch, progress_cb=_progress, search_client=search,
                                  workspace_root=state.workspace_root, nl_caller=nl_caller)
    receipt = asyncio.run(pipeline.execute(args.question))
    if args.json:
        print(json.dumps(receipt.__dict__ if hasattr(receipt, "__dict__") else str(receipt), indent=2, default=str))
    else:
        print(f"run_id:   {receipt.run_id}")
        print(f"status:   {receipt.status}")
        print(f"verdict:  {receipt.epistemic_verdict}")
        if receipt.report_markdown:
            print("\n" + receipt.report_markdown)
    return EXIT_OK if str(receipt.epistemic_verdict).startswith("VERIFIED_") else EXIT_NOT_VERIFIED


def _cmd_vault(args: argparse.Namespace) -> int:
    from .config import resolve_project_workspace
    from .research.vault import ResearchVaultManager, VaultIntegrityError, admit_vault_run, verify_vault_manifest

    workspace = resolve_project_workspace(args.workspace)
    vault = ResearchVaultManager(workspace)
    if args.vault_command == "list":
        for run in vault.list_runs():
            print(f"{run.get('run_id', '?'):<40} {run.get('epistemic_verdict') or run.get('status') or '?'}")
        return EXIT_OK
    if args.vault_command == "show":
        detail = vault.get_run(args.run_id)
        if detail is None:
            print(f"error: run not found: {args.run_id}", file=sys.stderr)
            return EXIT_USAGE
        print(detail.get("report_md") or "(no report archived)")
        return EXIT_OK
    if args.vault_command == "verify":
        directory = vault.run_dir(args.run_id)
        try:
            verify_vault_manifest(directory)
            admission = admit_vault_run(workspace, args.run_id)
        except VaultIntegrityError as exc:
            print(f"INTEGRITY ERROR [{exc.code}]: {exc.message}", file=sys.stderr)
            return EXIT_NOT_VERIFIED
        except ValueError as exc:
            print(f"manifest ok; not admissible as evidence: {getattr(exc, 'code', exc)}")
            return EXIT_NOT_VERIFIED
        print(f"manifest ok; certificate ok; role={admission.role}")
        return EXIT_OK
    if args.vault_command == "export":
        from .research.zip_export import ExportBlockedError, write_scanned_zip

        directory = vault.run_dir(args.run_id)
        if not directory.is_dir():
            print(f"error: run not found: {args.run_id}", file=sys.stderr)
            return EXIT_USAGE
        members = {f"{directory.name}/{p.relative_to(directory).as_posix()}": p for p in sorted(directory.rglob("*")) if p.is_file()}
        out = Path(args.out) if args.out else Path(f"{directory.name}.hypo-research.zip")
        try:
            write_scanned_zip(members, out, workspace_root=workspace)
        except ExportBlockedError as exc:
            print(f"export blocked [{exc.code}]: {exc.message}", file=sys.stderr)
            return EXIT_NOT_VERIFIED
        print(f"wrote {out}")
        return EXIT_OK
    return EXIT_USAGE


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _build_parser().parse_args(argv)
    handler = {"serve": _cmd_serve, "run": _cmd_run, "vault": _cmd_vault}[args.command]
    return handler(args)


if __name__ == "__main__":
    raise SystemExit(main())
