"""정답지 대조 — 엔진의 확정(A) 적발 vs 사람이 실제로 반려한 결과.

선검출률·오탐률을 정직하게 내려면 "엔진이 뭘 잡았나"만으로는 부족하고, "사람이
실제로 뭘 반려했나"라는 정답지가 필요하다. 이 모듈은 그 둘을 할당 단위로 대조해
세 숫자만 요약한다. 복잡한 스키마를 피해 가볍게 유지한다.

정답지 포맷 (둘 중 하나):
  CSV : assignment_id,rejected,reason   (reason 은 선택, 내 메모용)
  JSON: [{"assignment_id": 123, "rejected": true, "reason": "..."}]

판정(할당 단위):
  엔진 확정 = 그 할당에 Tier A 지적이 1건 이상 → '반려 대상'으로 봄
  - 선검출(TP) : 엔진 확정 AND 실제 반려
  - 오탐후보(FP): 엔진 확정 AND 실제 미반려
  - 미탐(FN)   : 엔진 미확정 AND 실제 반려
"""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from .batch import _iter_json
from .engine import review_assignment


_TRUE = {"true", "1", "y", "yes", "o", "반려", "t"}


def _as_bool(v: Any) -> bool:
    return str(v).strip().lower() in _TRUE


def load_truth(path: str | Path) -> dict[str, bool]:
    """정답지(CSV/JSON)를 {assignment_id(str): rejected(bool)} 로 읽는다."""
    p = Path(path)
    truth: dict[str, bool] = {}
    if p.suffix.lower() == ".json":
        data = json.loads(p.read_text(encoding="utf-8-sig"))
        for row in data:
            truth[str(row["assignment_id"])] = _as_bool(row.get("rejected"))
    else:
        with open(p, encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                if row.get("assignment_id") in (None, ""):
                    continue
                truth[str(row["assignment_id"]).strip()] = _as_bool(row.get("rejected"))
    return truth


def compare(folder: str | Path, truth_path: str | Path,
            rules_path: str | Path | None = None) -> dict[str, Any]:
    """폴더의 할당들을 검수해 정답지와 대조한 요약을 돌려준다."""
    truth = load_truth(truth_path)

    engine_a: dict[str, int] = {}   # assignment_id -> Tier A 건수
    for fp in _iter_json(Path(folder)):
        try:
            r = review_assignment(fp, rules_path)
        except Exception:  # noqa: BLE001 — 깨진 파일은 대조에서 제외
            continue
        if r.assignment_id is not None:
            engine_a[str(r.assignment_id)] = r.stats.get("A", 0)

    matched = sorted(set(engine_a) & set(truth))
    tp = fp_ = fn = tn = 0
    for aid in matched:
        flagged = engine_a[aid] >= 1
        rejected = truth[aid]
        if flagged and rejected:
            tp += 1
        elif flagged and not rejected:
            fp_ += 1
        elif not flagged and rejected:
            fn += 1
        else:
            tn += 1

    recall = tp / (tp + fn) if (tp + fn) else None          # 선검출률
    precision = tp / (tp + fp_) if (tp + fp_) else None      # 확정 정밀도
    return {
        "n_matched": len(matched),
        "n_truth": len(truth),
        "n_engine": len(engine_a),
        "unmatched_truth": sorted(set(truth) - set(engine_a)),
        "unmatched_engine": sorted(set(engine_a) - set(truth)),
        "detected": tp,            # 선검출(일치)
        "false_positive": fp_,     # 오탐 후보(규칙만 적발)
        "missed": fn,              # 미탐(사람만 반려)
        "true_negative": tn,
        "recall": round(recall, 3) if recall is not None else None,
        "precision": round(precision, 3) if precision is not None else None,
    }


def to_markdown(ev: dict[str, Any]) -> str:
    rc = "—" if ev["recall"] is None else f"{ev['recall'] * 100:.1f}%"
    pr = "—" if ev["precision"] is None else f"{ev['precision'] * 100:.1f}%"
    lines = [
        "## 정답지 대조 (확정 반려 기준)",
        "",
        f"- 표본 N = **{ev['n_matched']}건** (정답지 {ev['n_truth']} · 엔진 {ev['n_engine']} 중 매칭)",
        f"- 선검출(일치) {ev['detected']} · 오탐 후보 {ev['false_positive']} · 미탐 {ev['missed']}",
        f"- **선검출률 {rc}** · 확정 정밀도 {pr}",
    ]
    if ev["unmatched_truth"] or ev["unmatched_engine"]:
        lines.append(
            f"- 매칭 안 됨: 정답지에만 {len(ev['unmatched_truth'])}건 · "
            f"폴더에만 {len(ev['unmatched_engine'])}건")
    return "\n".join(lines) + "\n"
