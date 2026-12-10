#!/usr/bin/env python3
"""규칙별 적발 분포 막대 차트 — 배치 리포트의 rules CSV 를 PNG 로.

패키지 본체와 분리된 독립 스크립트다. matplotlib 은 기본 설치에 넣지 않으므로
(설치를 가볍게 유지), 쓸 때만 따로 깐다:

    pip install matplotlib            # 또는: pip install -e ".[viz]"
    labeling-review 내폴더/ --rules-csv rules.csv
    python scripts/plot_rules.py rules.csv -o assets/rule_distribution.png

입력 CSV 컬럼: code,tier,count  (labeling-review --rules-csv 가 만든 형식)
라벨은 ASCII(규칙 코드)만 쓰므로 한글 폰트가 없어도 깨지지 않는다.
"""
from __future__ import annotations

import argparse
import csv
import sys


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="규칙별 적발 분포 막대 차트")
    ap.add_argument("rules_csv", help="code,tier,count 형식 CSV")
    ap.add_argument("-o", "--out", default="rule_distribution.png", help="PNG 저장 경로")
    ap.add_argument("--title", default="Rule hit distribution", help="차트 제목")
    ap.add_argument("--top", type=int, default=20, help="상위 N개만 표시")
    args = ap.parse_args(argv)

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib 이 필요합니다:  pip install matplotlib", file=sys.stderr)
        return 1

    rows = []
    with open(args.rules_csv, encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            try:
                rows.append((r["code"], r.get("tier", ""), int(r["count"])))
            except (KeyError, ValueError):
                continue
    rows.sort(key=lambda x: x[2], reverse=True)
    rows = rows[: args.top]
    if not rows:
        print("표시할 데이터가 없습니다.", file=sys.stderr)
        return 1

    codes = [r[0] for r in rows]
    counts = [r[2] for r in rows]
    # Tier A/B 색 구분
    colors = ["#c0392b" if r[1] == "A" else "#2980b9" for r in rows]

    fig, ax = plt.subplots(figsize=(10, max(3, len(rows) * 0.4)))
    ax.barh(codes, counts, color=colors)
    ax.invert_yaxis()                       # 많은 것이 위로
    ax.set_xlabel("hits")
    ax.set_title(args.title)
    for i, c in enumerate(counts):
        ax.text(c, i, f" {c}", va="center", fontsize=9)
    handles = [plt.Rectangle((0, 0), 1, 1, color="#c0392b"),
               plt.Rectangle((0, 0), 1, 1, color="#2980b9")]
    ax.legend(handles, ["Tier A (auto-reject)", "Tier B (review)"], loc="lower right")
    fig.tight_layout()
    fig.savefig(args.out, dpi=130)
    print(f"저장: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
