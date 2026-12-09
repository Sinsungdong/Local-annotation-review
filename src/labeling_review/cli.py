"""명령줄 도구 — PC에서 직접 돌릴 때 쓴다.

사용:
    labeling-review 할당.json
    python -m labeling_review.cli 할당.json [--rules config/rules.yaml] [--json]
"""
from __future__ import annotations

import argparse
import json
import sys

from .engine import review_assignment
from .comment import make_reject_comment, make_review_notes
from .screen_plan import build_screen_plan


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="영상 라벨링 어노테이션 검수")
    ap.add_argument("json", help="할당 JSON 경로")
    ap.add_argument("--rules", help="검수 기준 YAML 경로", default=None)
    ap.add_argument("--json", dest="as_json", action="store_true",
                    help="결과를 JSON으로 출력")
    ap.add_argument("--plan", action="store_true", help="화면 검수 계획도 출력")
    args = ap.parse_args(argv)

    result = review_assignment(args.json, args.rules)

    if args.as_json:
        out = result.to_dict()
        if args.plan:
            out["screen_plan"] = build_screen_plan(args.json)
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
        plan = build_screen_plan(args.json)
        print(f"\n[화면 검수] 시트 {len(plan['sheets'])}장: "
              + ", ".join(f"{sh['title']}({len(sh['items'])})" for sh in plan["sheets"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
