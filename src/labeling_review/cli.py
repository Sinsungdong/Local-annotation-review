"""명령줄 도구 — PC에서 직접 돌릴 때 쓴다.

사용:
    labeling-review 할당.json                 # 단건 검수
    labeling-review 할당폴더/ --md report.md   # 폴더면 데이터셋 배치 리포트
    python -m labeling_review.cli 할당.json [--rules config/rules.yaml] [--json]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .engine import review_assignment
from .comment import make_reject_comment, make_review_notes
from .screen_plan import build_screen_plan
from .batch import scan_folder, to_markdown, to_csv, to_rules_csv


def _run_batch(args) -> int:
    summary = scan_folder(args.path, args.rules)
    md = to_markdown(summary)

    # 정답지 대조(선택) — 리포트에 선검출/오탐/미탐 섹션을 덧붙인다
    if args.truth:
        from .evaluate import compare, to_markdown as ev_md
        ev = compare(args.path, args.truth, args.rules)
        md = md + "\n" + ev_md(ev)

    if args.md:
        Path(args.md).write_text(md, encoding="utf-8")
    if args.csv:
        Path(args.csv).write_text(to_csv(summary), encoding="utf-8")
    if args.rules_csv:
        Path(args.rules_csv).write_text(to_rules_csv(summary), encoding="utf-8")
    if args.as_json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0
    # 파일 출력이 없으면 리포트를 화면에, 있으면 짧은 요약만
    if args.md or args.csv or args.rules_csv:
        t = summary["totals"]
        print(f"할당 {summary['assignments']}건 집계 | 확정(A) {t['A']} 검토(B) {t['B']}")
        for label, val in (("리포트", args.md), ("CSV", args.csv), ("규칙CSV", args.rules_csv)):
            if val:
                print(f"  {label}: {val}")
    else:
        print(md)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="영상 라벨링 어노테이션 검수")
    ap.add_argument("path", help="할당 JSON 경로 (폴더를 주면 배치 리포트)")
    ap.add_argument("--rules", help="검수 기준 YAML 경로", default=None)
    ap.add_argument("--json", dest="as_json", action="store_true",
                    help="결과를 JSON으로 출력")
    ap.add_argument("--plan", action="store_true", help="화면 검수 계획도 출력")
    ap.add_argument("--md", help="(배치) Markdown 리포트 저장 경로", default=None)
    ap.add_argument("--csv", help="(배치) 할당별 CSV 저장 경로", default=None)
    ap.add_argument("--rules-csv", dest="rules_csv", default=None,
                    help="(배치) 규칙별 적발 건수 CSV 저장 경로 (차트 입력)")
    ap.add_argument("--truth", default=None,
                    help="(배치) 정답지(실제 반려 여부) CSV/JSON — 선검출률 대조")
    args = ap.parse_args(argv)

    # 폴더면 데이터셋 배치 모드
    if Path(args.path).is_dir():
        return _run_batch(args)

    result = review_assignment(args.path, args.rules)

    if args.as_json:
        out = result.to_dict()
        if args.plan:
            out["screen_plan"] = build_screen_plan(args.path)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0

    s = result.stats
    print(f"할당 {result.assignment_id} | 샷 {s['shots']} 인물 {s['persons']} "
          f"행동 {s['actions']} 표정 {s['facial']} | 확정(A) {s['A']} 검토(B) {s['B']}\n")
    print(make_reject_comment(result))
    notes = make_review_notes(result)
    if notes:
        print("\n" + notes)
    if args.plan:
        plan = build_screen_plan(args.path)
        print(f"\n[화면 검수] 시트 {len(plan['sheets'])}장: "
              + ", ".join(f"{sh['title']}({len(sh['items'])})" for sh in plan["sheets"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
