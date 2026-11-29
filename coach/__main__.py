"""命令行入口。

    python3 -m coach assess            能力核对、矛盾与缺段、已发出安排复核
    python3 -m coach plan              同一堂补练的联合排课
    python3 -m coach sheet 小程        给某位学员的补练单
    python3 -m coach review n6         一条教师复核的影响分析
    python3 -m coach replan 阿瑶 d3    课堂前置未通过后的重排
    python3 -m coach --materials 目录 assess   换一批资料（如下一组学员）
"""
from __future__ import annotations

import argparse
import sys

from . import assess as assess_mod
from . import loader, report, schedule


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="coach", description="实训能力核对与补练排课")
    ap.add_argument("--materials", default="materials", help="资料目录，默认 ./materials")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("assess", help="能力核对与已发出安排复核")
    sub.add_parser("plan", help="联合排课")
    p_sheet = sub.add_parser("sheet", help="给学员的补练单")
    p_sheet.add_argument("learner")
    p_rev = sub.add_parser("review", help="教师复核的影响分析")
    p_rev.add_argument("note")
    p_re = sub.add_parser("replan", help="课堂前置未通过后的重排")
    p_re.add_argument("learner")
    p_re.add_argument("drill")
    args = ap.parse_args(argv)

    try:
        materials = loader.load(args.materials)
    except loader.MaterialError as exc:
        print(f"资料不符合约定：{exc}", file=sys.stderr)
        return 2

    asm = assess_mod.assess(materials)
    if args.cmd == "assess":
        print(report.render_assessment(materials, asm))
        return 0
    if args.cmd == "review":
        print(report.render_review(materials, args.note))
        return 0

    result = schedule.build_plans(materials, asm.passed)
    if args.cmd == "plan":
        print(report.render_plan(materials, asm, result))
        return 0
    if args.cmd == "sheet":
        if args.learner not in asm.results:
            print(f"没有学员 {args.learner} 的记录", file=sys.stderr)
            return 2
        print(report.render_sheet(materials, asm, result, args.learner))
        return 0
    if args.cmd == "replan":
        try:
            print(report.render_replan(materials, asm, result, args.learner, args.drill))
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
