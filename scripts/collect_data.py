#!/usr/bin/env python3
"""V2 Step 1 — Collect, clean & model recruitment intelligence into clean data.json.

Unified V2 CLI entrypoint for `recruitment-skill` (works from any host workspace CWD).
Supports three modes (100% single-MCP closed loop):
  - Default (`--mode enterprise`): Single-enterprise labor cost, salary quartiles & dual-track risk.
  - Multi-peer (`--compare "企A,企B,企C"`): Multi-enterprise talent expansion, P25/P50/P75/P90
    salary competitiveness, job-family & city layout, R&D patent density, and dual-track risk.
  - Operating Pulse (`--mode pulse --enterprise "<全称>"`): Operating health leading indicator
    combining hiring momentum, multi-year social security, patent R&D curve, and dual-track risk.

Optionally invokes `build_deliverables.py` immediately when `--build` is passed.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import subprocess
import sys
from typing import Any, Dict, List


def _split_enterprises(raw: str) -> List[str]:
    return [x.strip() for x in re.split(r"[,，、;；]+", str(raw or "")) if x.strip()]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="V3 Step 1: Collect, clean & model recruitment data into data.json.",
        add_help=True,
    )
    parser.add_argument("--enterprise", default="", help="目标企业全称（单企分析或 pulse 模式必填）")
    parser.add_argument("--compare", default="", help="多企横向对标：以逗号分隔 2 家及以上企业全称")
    parser.add_argument("--mode", default="enterprise", choices=["enterprise", "pulse", "compare"], help="分析模式：enterprise（默认）| pulse（经营脉搏先行监测）| compare（多企对标）")
    parser.add_argument("--keyword-type", default="name", choices=["name", "nameId", "regNumber", "socialCreditCode"], help="主体匹配类型")
    parser.add_argument("--max-pages", type=int, default=None, help="明细分页上限（单企/pulse 默认 6 页；compare 默认每企 4 页）")
    parser.add_argument("--page-size", type=int, default=50, help="单页明细条数（1–50）")
    parser.add_argument("--job-strata", choices=("publication-month", "city", "publication-month-city", "off"),
                        default="off", help="对去重岗位按发布月份、工作城市或两者交叉分组")
    parser.add_argument("--job-position-bands", type=int, help="固定结果位置分段数，在预算内为各段补采其他页")
    mode_grp = parser.add_mutually_exclusive_group()
    mode_grp.add_argument("--dry-run", action="store_true", help="使用内置样例演练（默认，不调用真实接口）")
    mode_grp.add_argument("--live", action="store_true", help="连接实时数据源执行真实采集")
    parser.add_argument("--include-social-security", action="store_true", default=True, help="全维度/脉搏/对标查询时附带年报社保与经营规模底座（默认开启）")
    parser.add_argument("--no-social-security", action="store_false", dest="include_social_security", help="关闭年报社保与经营规模探测（交付物彻底省略社保板块与口径术语）")
    parser.add_argument("--no-deep-probe", action="store_true", help="关闭司法涉诉/劳资争议与专利研发关联核对（交付物彻底省略对应板块与口径术语）")
    parser.add_argument("--output", help="Output data.json path")
    parser.add_argument("--output-dir", help="Output directory (writes data.json inside)")
    parser.add_argument("--build", action="store_true", help="Compile confirmed V3 deliverables immediately after collection")
    parser.add_argument("--pdf", action="store_true", help="Compatibility flag. V3 deliverables exclude standalone PDF.")
    args, passthrough = parser.parse_known_args()

    script_dir = pathlib.Path(__file__).resolve().parent
    sys.path.insert(0, str(script_dir))

    out_path = None
    if args.output:
        out_path = pathlib.Path(args.output).expanduser().resolve()
    elif args.output_dir:
        out_path = pathlib.Path(args.output_dir).expanduser().resolve() / "data.json"

    scen_mode = "compare" if args.compare.strip() else args.mode
    dry_run = not args.live
    ss_on = bool(args.include_social_security)
    deep_on = not bool(args.no_deep_probe)
    job_strata = None if args.job_strata == "off" else args.job_strata
    if args.job_position_bands is not None:
        from recruitment_scenarios import validate_job_position_bands
        budget = args.max_pages if args.max_pages is not None else 4 if scen_mode == "compare" else 6
        try:
            validate_job_position_bands(args.job_position_bands, job_strata, budget, args.page_size)
        except ValueError as exc:
            parser.error(str(exc))

    data: Dict[str, Any]
    if scen_mode == "compare":
        from recruitment_scenarios import build_dry_run_compare_payload, collect_compare_payload
        ents = _split_enterprises(args.compare or args.enterprise)
        if dry_run:
            data = build_dry_run_compare_payload(ents, include_social_security=ss_on, deep_probe=deep_on)
        else:
            mp = args.max_pages if args.max_pages is not None else 4
            data = collect_compare_payload(ents, keyword_type=args.keyword_type, max_pages=mp,
                                           page_size=args.page_size, job_strata=job_strata,
                                           job_position_bands=args.job_position_bands,
                                           include_social_security=ss_on, deep_probe=deep_on)
    elif scen_mode == "pulse":
        from recruitment_scenarios import build_dry_run_pulse_payload, collect_pulse_payload
        ent = args.enterprise.strip() or "示例新能源股份有限公司"
        if dry_run:
            data = build_dry_run_pulse_payload(ent, include_social_security=ss_on, deep_probe=deep_on)
        else:
            mp = args.max_pages if args.max_pages is not None else 6
            data = collect_pulse_payload(ent, keyword_type=args.keyword_type, max_pages=mp,
                                         page_size=args.page_size, job_strata=job_strata,
                                         job_position_bands=args.job_position_bands,
                                         include_social_security=ss_on, deep_probe=deep_on)
    else:
        collector = script_dir / "compose_report.py"
        cmd: List[str] = [sys.executable, str(collector)]
        if args.enterprise:
            cmd.extend(["--enterprise", args.enterprise])
        cmd.extend(["--keyword-type", args.keyword_type, "--page-size", str(args.page_size)])
        if args.max_pages is not None:
            cmd.extend(["--max-pages", str(args.max_pages)])
        if job_strata:
            cmd.extend(["--job-strata", job_strata])
        if args.job_position_bands is not None:
            cmd.extend(["--job-position-bands", str(args.job_position_bands)])
        if not ss_on:
            cmd.append("--no-social-security")
        if not deep_on:
            cmd.append("--no-deep-probe")
        if args.live:
            cmd.append("--live")
        elif args.dry_run:
            cmd.append("--dry-run")
        cmd.extend(passthrough)
        if out_path is not None:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            cmd.extend(["--output", str(out_path)])
        if "--no-deliverables" not in passthrough:
            cmd.append("--no-deliverables")

        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            sys.stderr.write(proc.stderr or proc.stdout)
            sys.exit(proc.returncode)

        if out_path is None:
            try:
                data = json.loads(proc.stdout)
            except json.JSONDecodeError:
                data = None
            if not isinstance(data, dict) or not isinstance(data.get("data_source"), dict):
                sys.stdout.write(proc.stdout)
                return
        else:
            data = json.loads(out_path.read_text(encoding="utf-8"))
        data["schema_version"] = "v2"
        if isinstance(data.get("data_source"), dict):
            data["data_source"].pop("semantic_review", None)

    from report_evidence import enrich_report
    enrich_report(data, "recruitment")

    if out_path is None:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    sys.path.insert(0, str(script_dir)) if str(script_dir) not in sys.path else None

    from no_data_guard import abort_if_no_data as _abort_if_no_data

    _abort_if_no_data(data, domain_slug="recruitment-skill", domain_label="企业招聘与人才薪酬", is_dry_run=(bool(getattr(args, 'dry_run', False)) or '--dry-run' in passthrough), cleanup_paths=[out_path] if out_path is not None else ())

    result: Dict[str, Any] = {
        "ok": True,
        "scenario_mode": scen_mode,
        "data_json": str(out_path),
        "subject": (data.get("subject") or {}).get("enterprise") or (data.get("subject") or {}).get("matchKeyword"),
        "quality_report": (data.get("data_source") or {}).get("quality_report"),
    }
    if args.build:
        from build_deliverables import compile_deliverables
        built = compile_deliverables(data, out_path.parent, emit_pdf=args.pdf)
        result["deliverables"] = built["deliverables"]
        result["verify_gate"] = built["verify_gate"]
        if not built["ok"]:
            print(json.dumps(result, ensure_ascii=False, indent=2))
            sys.exit(1)

    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
