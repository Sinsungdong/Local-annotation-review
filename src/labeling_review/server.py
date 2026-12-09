"""로컬 stdio MCP 서버.

코어 엔진을 MCP 도구로 노출하는 얇은 껍데기다. 전송은 stdio(로컬 전용)이라
데이터가 인터넷으로 나가지 않는다. 민감정보(이메일·영상 URL·내부 경로)는
반환하지 않고, 검수 결과만 돌려준다.

도구:
  review_assignment    할당 JSON → 오류 목록 + 통계
  make_reject_comment  할당 JSON → 붙여넣기용 반려 코멘트(확정 A) + 검토(B)
  plan_screen_review   할당 JSON → 화면 검수 캡처 계획
"""
from __future__ import annotations

import json
import os

# mcp 2.x 는 FastMCP 가 MCPServer 로 이름이 바뀌었다. 둘 다 지원한다.
try:
    from mcp.server.mcpserver import MCPServer as _Server  # mcp >= 2
except ImportError:  # pragma: no cover
    from mcp.server.fastmcp import FastMCP as _Server       # mcp 1.x

from .engine import review_assignment as _review
from .comment import make_reject_comment as _reject, make_review_notes as _notes
from .screen_plan import build_screen_plan as _plan

mcp = _Server("labeling-review")

# 검수 기준 경로: 환경변수로 비공개 rules.yaml 을 가리킬 수 있게
_RULES = os.environ.get("LABELING_REVIEW_RULES") or None


def _load(assignment: str | dict) -> dict | str:
    """문자열이면 JSON 파싱 시도(아니면 경로로 취급)."""
    if isinstance(assignment, dict):
        return assignment
    s = assignment.strip()
    if s.startswith("{"):
        return json.loads(s)
    return assignment  # 파일 경로


@mcp.tool()
def review_assignment(assignment: str) -> dict:
    """할당 JSON(원문 문자열 또는 파일 경로)을 검수해 오류 목록과 통계를 돌려준다.
    민감정보는 반환하지 않는다."""
    result = _review(_load(assignment), _RULES)
    return result.to_dict()


@mcp.tool()
def make_reject_comment(assignment: str) -> str:
    """할당 JSON을 검수해 붙여넣기용 반려 코멘트(확정 A)와 검토(B) 안내를 돌려준다."""
    result = _review(_load(assignment), _RULES)
    text = _reject(result)
    notes = _notes(result)
    return text + ("\n\n" + notes if notes else "")


@mcp.tool()
def plan_screen_review(assignment: str) -> dict:
    """화면으로만 판정 가능한 항목(시간대·샷타입·장소·응시방향·샷 경계)의
    캡처 계획을 돌려준다. 실제 캡처는 브라우저가 수행한다."""
    return _plan(_load(assignment))


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
