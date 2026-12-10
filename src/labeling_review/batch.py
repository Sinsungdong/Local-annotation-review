"""데이터셋 단위 배치 집계.

여러 할당 JSON 을 한 번에 스캔해서 규칙별 적발 분포·티어 비율·샷 길이·프레임
커버리지 요약을 낸다. 단건 검수(engine)와 달리 "데이터셋을 진단"하는 관점:
어떤 규칙이 얼마나 자주 깨지는지, 커버리지가 비는 할당이 몇 건인지 등을 본다.

출력:
  - Markdown 리포트 (사람이 읽는 요약)
  - CSV (할당별 행 — 스프레드시트/BI 로 바로 올림)
"""
from __future__ import annotations

import csv
import io
import statistics
from collections import Counter
from pathlib import Path
from typing import Any

from .engine import review_assignment, load_assignment


# ----------------------------------------------------------------------
# 스캔·집계
# ----------------------------------------------------------------------

def _iter_json(folder: Path, recursive: bool = True):
    pat = "**/*.json" if recursive else "*.json"
    for p in sorted(folder.glob(pat)):
        if p.is_file():
            yield p


def _covered_frames(shots) -> int:
    """샷 구간의 합집합 길이(프레임). 겹침은 한 번만 센다."""
    ivs = sorted((s.start, s.end) for s in shots if s.start is not None and s.end is not None)
    merged: list[list[int]] = []
    for a, b in ivs:
        if merged and a <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return sum(b - a + 1 for a, b in merged)


def scan_folder(folder: str | Path, rules_path: str | Path | None = None,
                recursive: bool = True) -> dict[str, Any]:
    """폴더 안 모든 할당 JSON 을 검수해 집계 결과를 돌려준다."""
    folder = Path(folder)
    rows: list[dict[str, Any]] = []          # 할당별 요약
    errors: list[dict[str, str]] = []        # 파싱 실패
    rule_counts: Counter[str] = Counter()
    rule_meta: dict[str, tuple[str, str]] = {}  # code -> (label, tier)
    tier_counts: Counter[str] = Counter()
    shot_lengths: list[int] = []
    coverages: list[float] = []              # 커버리지 비율(구할 수 있는 할당만)
    under_cover = 0                          # 커버리지 100% 미만 할당 수

    files = list(_iter_json(folder, recursive))
    for p in files:
        try:
            result = review_assignment(p, rules_path)
            asg = load_assignment(p)
        except Exception as e:  # noqa: BLE001 — 한 건 실패가 전체를 막지 않게
            errors.append({"file": p.name, "error": f"{type(e).__name__}: {e}"})
            continue

        for f in result.findings:
            rule_counts[f.code] += 1
            tier_counts[f.tier] += 1
            rule_meta.setdefault(f.code, (f.label, f.tier))

        shots = [s for s in asg.of("shots") if s.start is not None and s.end is not None]
        for s in shots:
            shot_lengths.append(s.end - s.start + 1)
        if asg.duration_frames and shots:
            cov = _covered_frames(shots) / asg.duration_frames
            coverages.append(cov)
            if cov < 0.999:
                under_cover += 1

        st = result.stats
        rows.append({
            "file": p.name,
            "assignment_id": result.assignment_id,
            "shots": st["shots"], "persons": st["persons"],
            "actions": st["actions"], "facial": st["facial"],
            "A": st["A"], "B": st["B"],
        })

    n = len(rows)
    summary = {
        "folder": str(folder),
        "assignments": n,
        "errors": errors,
        "totals": {
            "shots": sum(r["shots"] for r in rows),
            "persons": sum(r["persons"] for r in rows),
            "actions": sum(r["actions"] for r in rows),
            "facial": sum(r["facial"] for r in rows),
            "A": tier_counts.get("A", 0),
            "B": tier_counts.get("B", 0),
        },
        "per_assignment_avg": {
            "A": round(tier_counts.get("A", 0) / n, 2) if n else 0,
            "B": round(tier_counts.get("B", 0) / n, 2) if n else 0,
        },
        "rules": [
            {"code": c, "label": rule_meta.get(c, ("", ""))[0],
             "tier": rule_meta.get(c, ("", ""))[1], "count": cnt}
            for c, cnt in rule_counts.most_common()
        ],
        "shot_length": _dist(shot_lengths),
        "coverage": {
            "measured": len(coverages),
            "mean_pct": round(statistics.mean(coverages) * 100, 1) if coverages else None,
            "under_100_count": under_cover,
        },
        "rows": rows,
    }
    return summary


def _dist(vals: list[int]) -> dict[str, Any]:
    if not vals:
        return {"n": 0}
    return {
        "n": len(vals),
        "mean": round(statistics.mean(vals), 1),
        "median": statistics.median(vals),
        "min": min(vals),
        "max": max(vals),
    }


# ----------------------------------------------------------------------
# 출력 포맷
# ----------------------------------------------------------------------

def to_markdown(summary: dict[str, Any]) -> str:
    t = summary["totals"]
    n = summary["assignments"]
    out = io.StringIO()
    w = out.write
    w(f"# 데이터셋 검수 리포트\n\n")
    w(f"- 대상 폴더: `{summary['folder']}`\n")
    w(f"- 할당 수: **{n}건**")
    if summary["errors"]:
        w(f" (파싱 실패 {len(summary['errors'])}건)")
    w("\n")
    w(f"- 어노테이션 합계: 샷 {t['shots']} · 인물 {t['persons']} · "
      f"행동 {t['actions']} · 표정 {t['facial']}\n")
    w(f"- 지적 합계: 확정(A) **{t['A']}** · 검토(B) **{t['B']}** "
      f"(할당당 평균 A {summary['per_assignment_avg']['A']} / B {summary['per_assignment_avg']['B']})\n\n")

    w("## 규칙별 적발 분포\n\n")
    w("| 규칙 | 티어 | 이름 | 건수 |\n|---|---|---|---|\n")
    for r in summary["rules"]:
        w(f"| `{r['code']}` | {r['tier']} | {r['label']} | {r['count']} |\n")
    if not summary["rules"]:
        w("| (적발 없음) | | | 0 |\n")
    w("\n")

    sl = summary["shot_length"]
    if sl.get("n"):
        w("## 샷 길이 분포 (프레임)\n\n")
        w(f"- 샷 {sl['n']}개 · 평균 {sl['mean']} · 중앙값 {sl['median']} "
          f"· 최소 {sl['min']} · 최대 {sl['max']}\n\n")

    cov = summary["coverage"]
    if cov["measured"]:
        w("## 프레임 커버리지\n\n")
        w(f"- 측정 가능 {cov['measured']}건 · 평균 커버리지 {cov['mean_pct']}% "
          f"· 100% 미만(빈틈 의심) {cov['under_100_count']}건\n\n")

    w("## 할당별 요약\n\n")
    w("| 파일 | 할당ID | 샷 | 인물 | 행동 | 표정 | A | B |\n")
    w("|---|---|---|---|---|---|---|---|\n")
    for r in summary["rows"]:
        w(f"| {r['file']} | {r['assignment_id']} | {r['shots']} | {r['persons']} "
          f"| {r['actions']} | {r['facial']} | {r['A']} | {r['B']} |\n")

    if summary["errors"]:
        w("\n## 파싱 실패\n\n")
        for e in summary["errors"]:
            w(f"- `{e['file']}` — {e['error']}\n")
    return out.getvalue()


def to_csv(summary: dict[str, Any]) -> str:
    """할당별 행을 CSV 로 — 스프레드시트/Power BI 로 바로 올리는 용도."""
    buf = io.StringIO()
    cols = ["file", "assignment_id", "shots", "persons", "actions", "facial", "A", "B"]
    wr = csv.DictWriter(buf, fieldnames=cols)
    wr.writeheader()
    for r in summary["rows"]:
        wr.writerow(r)
    return buf.getvalue()


def to_rules_csv(summary: dict[str, Any]) -> str:
    """규칙별 적발 건수 CSV — 차트 스크립트(plot_rules.py)의 입력."""
    buf = io.StringIO()
    wr = csv.DictWriter(buf, fieldnames=["code", "tier", "label", "count"])
    wr.writeheader()
    for r in summary["rules"]:
        wr.writerow(r)
    return buf.getvalue()
