"""findings → 붙여넣기용 반려 코멘트.

규칙:
- 번호를 매긴다.
- '~등'으로 줄이지 않고 해당하는 #번호를 모두 기입한다.
- 한 항목은 한 줄로 간단하게.
- 할당번호로 구분한다.
- 반려 코멘트에는 확정(A) 항목만 넣는다. 검토(B)·화면(C)은 따로 안내.
"""
from __future__ import annotations

from collections import OrderedDict

from .engine import ReviewResult, Finding, TIER_A, TIER_B


def _group(findings: list[Finding]) -> "OrderedDict[tuple[str, str], list[int]]":
    """(라벨, 설명) 으로 묶어 번호 목록을 만든다. 등장 순서 유지."""
    groups: "OrderedDict[tuple[str, str], list[int]]" = OrderedDict()
    for f in findings:
        key = (f.label, f.detail)
        groups.setdefault(key, [])
        if f.no not in groups[key]:
            groups[key].append(f.no)
    for nums in groups.values():
        nums.sort()
    return groups


def _nums(nums: list[int]) -> str:
    return ", ".join(f"#{n}" for n in nums)


def make_reject_comment(result: ReviewResult) -> str:
    """확정(A) 항목만으로 붙여넣기용 반려 코멘트를 만든다."""
    a = result.by_tier(TIER_A)
    head = f"[할당 {result.assignment_id}] 반려" if result.assignment_id else "[반려]"
    if not a:
        return f"{head}\n(확정 반려 항목 없음)"
    lines = [head]
    for i, ((label, detail), nums) in enumerate(_group(a).items(), start=1):
        phrase = f"{label} — {detail}" if detail else label
        lines.append(f"{i}. {phrase} {_nums(nums)}")
    return "\n".join(lines)


def make_review_notes(result: ReviewResult) -> str:
    """검토(B) 항목 안내 — 사람이 한 번 더 판단할 것."""
    b = result.by_tier(TIER_B)
    if not b:
        return ""
    lines = ["[검토 필요 — 문맥/판단]"]
    for i, ((label, detail), nums) in enumerate(_group(b).items(), start=1):
        phrase = f"{label} — {detail}" if detail else label
        lines.append(f"{i}. {phrase} {_nums(nums)}")
    return "\n".join(lines)
