"""CLI for listing, running and auditing isolated SPICE experiments."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]


def load_cases(root: Path = ROOT) -> list[dict]:
    cases = []
    ids = set()
    for path in sorted((root / "cases").glob("*.json")):
        case = json.loads(path.read_text())
        case_id = case.get("id", "")
        if not re.fullmatch(r"[a-z0-9_.-]+", case_id) or case_id in ids:
            raise ValueError(f"Invalid or duplicate case ID in {path}")
        ids.add(case_id)
        case["case_source"] = str(path.relative_to(root))
        case["case_source_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        # Optional common parameter profile; case overrides are retained explicitly.
        profile = case.get("profile")
        if profile:
            config_path = root / "config" / "channels.json"
            config = json.loads(config_path.read_text())
            profiles = config.get("profiles", config)
            shared = profiles[profile]
            params = shared.get("parameters", shared)
            case["parameter_overrides"] = dict(case.get("parameters", {}))
            case["parameters"] = {**params, **case.get("parameters", {})}
            case["configuration_sources"] = {
                "config/channels.json": hashlib.sha256(config_path.read_bytes()).hexdigest()
            }
        cases.append(case)
    return cases


def coverage(results: list[dict], spec: Path) -> dict:
    """Report evidence, never infer complete qualification from a test association."""
    content = spec.read_text()
    requirements = set(re.findall(r"^\*\*([A-Z]+-\d+) —", content, re.M))
    requirements.update(re.findall(r"^\| (ACC-\d+) \|", content, re.M))
    mapped = {key: [] for key in sorted(requirements)}
    unmapped = []
    for result in results:
        for req in result.get("requirements", []):
            item = {"case_id": result.get("case_id"), "status": result.get("status"),
                    "qualification": result.get("qualification", False),
                    "run_dir": result.get("run_dir")}
            if req in mapped:
                mapped[req].append(item)
            else:
                unmapped.append({"requirement": req, **item})
    return {
        "schema_version": 1,
        "spec_sha256": hashlib.sha256(spec.read_bytes()).hexdigest(),
        "qualification_status": "NOT_ASSESSED",
        "note": "Test associations supply evidence only. Complete corner coverage and non-SPICE methods require separate acceptance.",
        "requirements": {req: {"status": "EVIDENCE_AVAILABLE" if evidence else "NOT_RUN",
                               "evidence": evidence} for req, evidence in mapped.items()},
        "unknown_requirement_ids": unmapped,
    }


def replay_inputs(run_dir: Path) -> tuple[dict, dict]:
    """Validate archived inputs, then replay compiled decks instead of live sources."""
    run_dir = run_dir.resolve()
    manifest = json.loads((run_dir / "manifest.json").read_text())
    def verify(relative, digest):
        path = (run_dir / relative).resolve()
        if not path.is_relative_to(run_dir) or not digest:
            raise ValueError(f"Invalid replay input path/hash: {relative}")
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Replay input hash mismatch: {relative}")
    verify("case.json", manifest.get("case_sha256"))
    if not manifest.get("runnable_files") or not manifest.get("runnable_deck"):
        raise ValueError("This run has no replayable circuit manifest")
    for entry in manifest.get("dependencies", []):
        verify(entry["snapshot"], entry["sha256"])
    for entry in manifest["runnable_files"]:
        verify(entry["path"], entry["sha256"])
    if manifest["runnable_deck"] not in {item["path"] for item in manifest["runnable_files"]}:
        raise ValueError("Replay deck is not in the hashed manifest")
    case = json.loads((run_dir / "case.json").read_text())
    case["replay_of"] = str(run_dir)
    case["original_parameters"] = case.get("parameters", {})
    case["parameters"] = {}
    case["deck"] = manifest["runnable_deck"]
    return case, manifest


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    listing = sub.add_parser("list", help="List available cases without running ngspice")
    listing.add_argument("--json", action="store_true")
    run = sub.add_parser("run", help="Run cases into isolated directories")
    run.add_argument("case_ids", nargs="*")
    run.add_argument("--suite", action="append", default=[])
    run.add_argument("--all", action="store_true")
    run.add_argument("--jobs", type=int, default=1)
    run.add_argument("--timeout", type=float)
    run.add_argument("--ngspice")
    run.add_argument("--output", type=Path, default=ROOT / "runs")
    report = sub.add_parser("coverage", help="Report Rev 5 evidence associations")
    report.add_argument("results", nargs="+", type=Path, help="result.json or campaign.json paths")
    audit = sub.add_parser("audit", help="Fresh schematic-to-shared-channel comparison")
    audit.add_argument("--kicad-cli")
    audit.add_argument("--output", type=Path, default=ROOT / "runs")
    replay = sub.add_parser("replay", help="Replay an existing run from verified archived circuit inputs")
    replay.add_argument("run_dir", type=Path)
    replay.add_argument("--ngspice", help="Explicit executable override; its version is recorded in the new run")
    replay.add_argument("--output", type=Path, default=ROOT / "runs")
    from .screening.cli import add_parser
    add_parser(sub)
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.command == "screen":
            from .screening.cli import execute
            return execute(args)
        if args.command == "coverage":
            results = []
            for path in args.results:
                data = json.loads(path.read_text())
                results.extend(data["results"] if "results" in data else [data])
            print(json.dumps(coverage(results, ROOT.parent / "docs" / "specification.md"), indent=2))
            return 0
        if args.command == "audit":
            from .schematic import audit_schematic
            result = audit_schematic(ROOT, args.output, executable=args.kicad_cli)
            print(json.dumps(result, indent=2))
            return 0 if result["status"] == "PASS" else 1
        if args.command == "replay":
            from .runner import run_case
            case, manifest = replay_inputs(args.run_dir)
            result = run_case(case, simulation_root=args.run_dir.resolve(), output_root=args.output,
                              executable=args.ngspice or manifest["executable"])
            print(json.dumps(result, indent=2))
            return 0 if result["status"] == "PASS" else 1
        cases = load_cases()
        if args.command == "list":
            if args.json:
                print(json.dumps(cases, indent=2))
            else:
                for case in cases:
                    print(f"{case['id']:<38} {case.get('suite', ''):<14} {case.get('description', '')}")
            return 0
        if args.jobs < 1 or (args.timeout is not None and args.timeout <= 0):
            raise ValueError("jobs and timeout must be positive")
        if not args.case_ids and not args.suite and not args.all:
            raise ValueError("Select case IDs, --suite, or --all explicitly")
        unknown = set(args.case_ids) - {c["id"] for c in cases}
        unknown_suites = set(args.suite) - {c.get("suite") for c in cases}
        if unknown or unknown_suites:
            raise ValueError(f"Unknown cases/suites: {sorted(unknown | unknown_suites)}")
        selected = [c for c in cases if args.all or c["id"] in args.case_ids or c.get("suite") in args.suite]
        if not selected:
            raise ValueError("No cases selected")
        from .runner import run_case
        campaign_dir = args.output.resolve() / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:10])
        campaign_dir.mkdir(parents=True, exist_ok=False)
        def execute(case):
            result = run_case(case, simulation_root=ROOT, output_root=campaign_dir,
                              executable=args.ngspice, timeout_s=args.timeout)
            print(f"{result['status']:<7} {case['id']}  {result.get('run_dir', '')}", flush=True)
            return result
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            results = list(pool.map(execute, selected))
        status = "INVALID" if any(r["status"] == "INVALID" for r in results) else (
            "FAIL" if any(r["status"] == "FAIL" for r in results) else "PASS")
        campaign = {"schema_version": 1, "status": status, "qualification_status": "NOT_ASSESSED",
                    "results": results, "coverage": coverage(results, ROOT.parent / "docs" / "specification.md")}
        (campaign_dir / "campaign.json").write_text(json.dumps(campaign, indent=2, allow_nan=False) + "\n")
        print(f"Campaign: {campaign_dir / 'campaign.json'}\nQualification: NOT_ASSESSED")
        return 0 if status == "PASS" else 1
    except (ValueError, KeyError, OSError, TypeError) as exc:
        print(f"INVALID: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

