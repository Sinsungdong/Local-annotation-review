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
