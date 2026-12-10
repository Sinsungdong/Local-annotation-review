"""엔진 규칙 검증. 합성 샘플이 각 규칙을 제대로 잡는지 확인한다.

실행:  PYTHONPATH=src python3 -m pytest tests/  (pytest 있으면)
       PYTHONPATH=src python3 tests/test_engine.py  (없어도 실행됨)
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from labeling_review.engine import review_assignment, TIER_A, TIER_B  # noqa: E402
from labeling_review.comment import make_reject_comment  # noqa: E402

SAMPLE = ROOT / "samples" / "sample_assignment.json"


def _codes(result):
    return {f.code for f in result.findings}


def _codes_at(result, no):
    return {f.code for f in result.findings if f.no == no}


def test_rules_fire():
    r = review_assignment(SAMPLE)
    c = _codes(r)
    for code in ["R-ATTR", "R-SPACE", "R-LOCDETAIL-CATEGORY",
                 "R-LOCDETAIL-BANNED", "R-NAME-PAREN", "R-NAME-GENERIC",
                 "R-DESC-RELATION", "R-DESC-NAME", "R-DESC-SHORT", "R-PIP-ACTION",
                 "R-SHOT-GAP", "R-DESC-REF", "R-DESC-INTENT", "R-EMOTION-MISMATCH",
                 "R-SPELL"]:
        assert code in c, f"규칙 미발화: {code}"


def test_comma_multi_location_allowed():
    # 콤마 자체는 오류 아님 — '거리,도로'(분류명)만 분류명 오류로 잡혀야
    r = review_assignment(SAMPLE)
    # sh3(#3) '거리,도로' → 분류명 오류
    assert "R-LOCDETAIL-CATEGORY" in _codes_at(r, 3)
    # 콤마 단독 규칙은 제거됨
    assert "R-LOCDETAIL-COMMA" not in _codes(r)


def test_banned_not_double_reported():
    # '기타/불명' 은 부적절 표현 하나로만 보고 (분류명과 중복 금지)
    r = review_assignment(SAMPLE)
    c5 = _codes_at(r, 5)
    assert "R-LOCDETAIL-BANNED" in c5
    assert "R-LOCDETAIL-CATEGORY" not in c5


def test_allowed_ref_not_flagged():
    # '옆 사람' 은 지칭이어도 허용 → a4(#15)에 R-DESC-REF 없어야
    r = review_assignment(SAMPLE)
    assert "R-DESC-REF" not in _codes_at(r, 15)


def test_clean_person_no_finding():
    # #6 (김영희, 깨끗한 인물 라벨) 은 오류 없음
    r = review_assignment(SAMPLE)
    assert _codes_at(r, 6) == set()


def test_reject_comment_lists_all_numbers():
    r = review_assignment(SAMPLE)
    txt = make_reject_comment(r)
    assert "[할당 9999001] 반려" in txt
    assert "등" not in txt  # '~등' 축약 금지
    assert "#2" in txt


def _mini(desc: str) -> dict:
    """표정 1건짜리 최소 할당 — 설명문만 바꿔 관계어 매칭을 테스트."""
    ann = {"id": "f1", "classification": {
        "class": "facial_expressions", "name": "인물1", "description": desc,
        "has_emotion": "true", "gaze_direction": "front", "in_pip": "false"}}
    sec = {"id": "f1", "section": {"startFrame": 1, "endFrame": 10}}
    return {"id": 123, "data": {"annotations": {"video_1": [ann]},
                                "annotationsData": {"video_1": [sec]}}}


def test_relation_word_boundary():
    # '이모티콘' 은 관계어 '이모' 로 오탐되면 안 됨 (단어 경계 회귀 방지)
    r = review_assignment(_mini("이모티콘 같은 표정"))
    assert "R-DESC-RELATION" not in _codes(r)
    # 반면 조사 경계가 맞는 실제 관계어는 확정으로 잡혀야
    r2 = review_assignment(_mini("이모가 웃는다"))
    assert "R-DESC-RELATION" in _codes(r2)


def test_default_rules_matches_example():
    # 패키지 내장 기본값과 공개 예시가 어긋나지 않게(드리프트 방지)
    example = (ROOT / "config" / "rules.example.yaml").read_text(encoding="utf-8")
    bundled = (ROOT / "src" / "labeling_review" / "default_rules.yaml").read_text(encoding="utf-8")
    assert example == bundled, "config/rules.example.yaml 과 패키지 내장 default_rules.yaml 이 다름"


def test_dynamic_video_key():
    # 'video_1' 이 아닌 키로 와도 조용히 통과(silent pass)하지 않아야
    a = _mini("웃으며 손을 든다")
    a["data"]["annotations"] = {"video_2": a["data"]["annotations"].pop("video_1")}
    a["data"]["annotationsData"] = {"video_2": a["data"]["annotationsData"].pop("video_1")}
    r = review_assignment(a)
    assert r.stats["facial"] == 1  # 어노테이션이 실제로 읽혔는지


def test_batch_scan():
    from labeling_review.batch import scan_folder, to_markdown, to_csv, to_rules_csv
    s = scan_folder(ROOT / "samples")
    assert s["assignments"] == 1
    assert s["totals"]["A"] >= 1
    codes = {r["code"] for r in s["rules"]}
    assert "R-ATTR" in codes                      # 규칙별 집계가 채워졌는지
    assert s["shot_length"]["n"] >= 1             # 샷 길이 분포 수집
    md = to_markdown(s)
    assert "데이터셋 검수 리포트" in md
    csv_text = to_csv(s)
    assert csv_text.splitlines()[0].startswith("file,assignment_id")
    assert to_rules_csv(s).splitlines()[0] == "code,tier,label,count"


def test_evaluate_against_truth():
    from labeling_review.evaluate import compare, to_markdown as ev_md
    ev = compare(ROOT / "samples", ROOT / "samples" / "ground_truth.example.csv")
    # 샘플 9999001 은 Tier A 가 있고 정답지에서 rejected=true → 선검출(TP)
    assert ev["n_matched"] == 1
    assert ev["detected"] == 1
    assert ev["missed"] == 0
    assert ev["recall"] == 1.0
    # 정답지에만 있는 2건은 매칭 제외로 집계
    assert len(ev["unmatched_truth"]) == 2
    assert "정답지 대조" in ev_md(ev)


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    ok = 0
    for fn in fns:
        try:
            fn()
            print(f"PASS {fn.__name__}")
            ok += 1
        except AssertionError as e:
            print(f"FAIL {fn.__name__}: {e}")
    print(f"\n{ok}/{len(fns)} 통과")
    sys.exit(0 if ok == len(fns) else 1)
