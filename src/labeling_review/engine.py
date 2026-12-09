"""코어 검수 엔진.

JSON(할당 하나)을 받아 규칙을 돌려 findings 를 돌려준다.
MCP·브라우저와 완전히 독립이며 파이썬 표준 라이브러리 + pyyaml 만 쓴다.
민감정보(이메일·영상 URL·내부 경로)는 여기서 읽지 않고, 검수에 필요한
값만 추출한다.

번호 규칙:
  #n   = 툴 어노테이션 목록 순번(1부터) = data.annotations.video_1 의 인덱스+1
  구간 = data.annotationsData.video_1[*].section (startFrame/endFrame)
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, asdict
from importlib import resources
from pathlib import Path
from typing import Any

import yaml

# ----------------------------------------------------------------------
# 데이터 모델
# ----------------------------------------------------------------------

TIER_A = "A"  # JS 확정 — 화면 없이 바로 반려
TIER_B = "B"  # JS 검토 — 문장·일관성, 사람이 한 번 더 판단
TIER_C = "C"  # 화면 검수 — 영상을 봐야만 판단


@dataclass
class Finding:
    tier: str          # A / B / C
    code: str          # 규칙 코드 (R-...)
    cls: str           # shots / persons / actions / facial_expressions
    no: int            # #n (목록 순번)
    ann_id: str        # 어노테이션 ID (목록이 밀려도 안 바뀜)
    label: str         # 사람이 읽는 오류 이름
    detail: str = ""   # 한 줄 설명
    current: str = ""  # 현재 값
    suggest: str = ""  # 수정 제안(있으면)
    start: int | None = None
    end: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ReviewResult:
    assignment_id: int | None
    fps: float | None
    findings: list[Finding] = field(default_factory=list)
    stats: dict[str, int] = field(default_factory=dict)

    def by_tier(self, tier: str) -> list[Finding]:
        return [f for f in self.findings if f.tier == tier]

    def to_dict(self) -> dict[str, Any]:
        return {
            "assignment_id": self.assignment_id,
            "fps": self.fps,
            "stats": self.stats,
            "findings": [f.to_dict() for f in self.findings],
        }


# ----------------------------------------------------------------------
# 기준 로드
# ----------------------------------------------------------------------

_DEFAULT_RULES = Path(__file__).resolve().parents[2] / "config" / "rules.yaml"
_EXAMPLE_RULES = Path(__file__).resolve().parents[2] / "config" / "rules.example.yaml"


def load_rules(path: str | Path | None = None) -> dict[str, Any]:
    """검수 기준 설정을 읽는다.

    우선순위: 지정 경로 → config/rules.yaml → config/rules.example.yaml(개발 환경)
    → 패키지 내장 기본값(설치·uvx). 설치형에서는 소스 트리의 config/ 가 없으므로
    패키지에 번들된 default_rules.yaml 로 폴백해 FileNotFoundError 를 막는다.
    """
    if path is not None:
        with open(Path(path), encoding="utf-8") as fh:
            return yaml.safe_load(fh) or {}
    for p in (_DEFAULT_RULES, _EXAMPLE_RULES):
        if p.exists():
            with open(p, encoding="utf-8") as fh:
                return yaml.safe_load(fh) or {}
    text = resources.files("labeling_review").joinpath("default_rules.yaml").read_text("utf-8")
    return yaml.safe_load(text) or {}


# ----------------------------------------------------------------------
# 파싱·정규화
# ----------------------------------------------------------------------

@dataclass
class Ann:
    no: int
    id: str
    cls: str
    c: dict[str, Any]          # classification 원본
    start: int | None
    end: int | None


@dataclass
class Assignment:
    assignment_id: int | None
    fps: float | None
    duration_frames: int | None
    anns: list[Ann]

    def of(self, cls: str) -> list[Ann]:
        return [a for a in self.anns if a.cls == cls]


def _first_video_key(block: Any) -> str | None:
    """영상 키를 찾는다. 'video_1' 이 있으면 그걸, 없으면 첫 키를 쓴다.
    (멀티 비디오·다른 키명 할당에서 'video_1' 하드코딩이 조용히 통과되는 것 방지)"""
    if not isinstance(block, dict) or not block:
        return None
    if "video_1" in block:
        return "video_1"
    return next(iter(block))


def load_assignment(src: str | Path | dict) -> Assignment:
    """파일 경로 또는 dict 에서 할당을 읽어 정규화한다."""
    if isinstance(src, dict):
        d = src
    else:
        try:
            with open(src, encoding="utf-8-sig") as fh:
                d = json.load(fh)
        except FileNotFoundError:
            raise FileNotFoundError(f"할당 파일을 찾을 수 없습니다: {src}")
        except json.JSONDecodeError as e:
            raise ValueError(f"올바른 JSON 형식이 아닙니다 ({src}): {e}")
    if not isinstance(d, dict):
        raise ValueError("할당 JSON 의 최상위는 객체(object)여야 합니다.")

    assignment_id = d.get("id") or d.get("assignmentId")

    fps = None
    duration_frames = None
    try:
        files = d["task"]["data_unit"]["files"]
        vkey_file = _first_video_key(files)
        meta = files[vkey_file]["meta"]
        fps = meta.get("fps")
        if fps and meta.get("duration"):
            duration_frames = round(meta["duration"] * fps)
    except (KeyError, TypeError):
        pass

    # 최종 결과: data.annotations / 구간: data.annotationsData
    data = d.get("data", {})
    ann_root = data.get("annotations", {})
    sec_root = data.get("annotationsData", {})
    vkey = _first_video_key(ann_root) or _first_video_key(sec_root)
    anns_block = ann_root.get(vkey, []) if vkey else []
    secs_block = sec_root.get(vkey, []) if vkey else []
    sec_by_id = {s["id"]: s.get("section", {}) for s in secs_block}

    anns: list[Ann] = []
    for i, a in enumerate(anns_block, start=1):
        c = a.get("classification", {})
        sec = sec_by_id.get(a["id"], {})
        anns.append(Ann(
            no=i, id=a["id"], cls=c.get("class", ""), c=c,
            start=sec.get("startFrame"), end=sec.get("endFrame"),
        ))
    return Assignment(assignment_id, fps, duration_frames, anns)


# ----------------------------------------------------------------------
# 유틸
# ----------------------------------------------------------------------

def _has_edge_space(s: str) -> bool:
    return isinstance(s, str) and s != "" and s != s.strip()


def _overlap_ratio(a: Ann, b: Ann) -> float:
    if None in (a.start, a.end, b.start, b.end):
        return 0.0
    inter = max(0, min(a.end, b.end) - max(a.start, b.start) + 1)
    shorter = min(a.end - a.start + 1, b.end - b.start + 1)
    return inter / shorter if shorter > 0 else 0.0


def _norm_sep(s: str) -> str:
    """구분자(·, 가운뎃점, 콤마, 슬래시)와 공백을 지워 비교용으로 정규화.
    '거리,도로' 와 '거리·도로' 를 같은 것으로 본다."""
    for ch in (" ", "·", ",", "/", "ㆍ"):
        s = s.replace(ch, "")
    return s


def _contains_name(text: str, name: str) -> bool:
    """설명문에 인물명이 들어 있는지. 2글자 이하 이름은 경계(조사·공백·끝)를 요구해
    '아이디어'에 '아이'가 걸리는 식의 오탐을 줄인다."""
    if not text or not name:
        return False
    if len(name) >= 3:
        return name in text
    # 짧은 이름: 뒤에 조사/공백/문장부호/끝이 올 때만
    pat = re.escape(name) + r"(?=$|[\s,.!?]|으로|로|에게|에|을|를|은|는|이|가|와|과|도|의|께|한테)"
    return re.search(pat, text) is not None


# ----------------------------------------------------------------------
# 규칙
# ----------------------------------------------------------------------

_REQUIRED = {
    "shots": ["time_of_day", "shot_type", "location", "location_detail"],
    "persons": ["name", "gender", "in_pip"],
    "actions": ["name", "description", "has_emotion", "in_pip"],
    "facial_expressions": ["name", "description", "has_emotion", "gaze_direction", "in_pip"],
}
_CLS_KR = {"shots": "샷", "persons": "인물", "actions": "행동", "facial_expressions": "표정"}


def _empty(v: Any) -> bool:
    if v is None:
        return True
    if isinstance(v, str):
        return v.strip() == ""
    if isinstance(v, list):
        return len(v) == 0
    return False


def _check_required(a: Ann) -> list[Finding]:
    out = []
    for key in _REQUIRED.get(a.cls, []):
        if _empty(a.c.get(key)):
            out.append(Finding(TIER_A, "R-ATTR", a.cls, a.no, a.id,
                               f"{_CLS_KR.get(a.cls, a.cls)} 속성 누락",
                               detail=f"'{key}' 비어 있음", start=a.start, end=a.end))
    return out


def _check_space(a: Ann) -> list[Finding]:
    out = []
    for key in ("name", "description", "location_detail"):
        v = a.c.get(key)
        if _has_edge_space(v):
            out.append(Finding(TIER_A, "R-SPACE", a.cls, a.no, a.id,
                               f"{_CLS_KR.get(a.cls, a.cls)} 앞뒤 공백",
                               detail=f"'{key}' 앞뒤 공백 제거",
                               current=repr(v), suggest=v.strip(),
                               start=a.start, end=a.end))
    return out


def _check_location_detail(a: Ann, rules: dict) -> list[Finding]:
    if a.cls != "shots":
        return []
    out = []
    v = a.c.get("location_detail")
    if not isinstance(v, str) or v.strip() == "":
        return out
    val = v.strip()
    # 콤마 자체는 오류 아님 — 분할화면에서 여러 장소를 콤마로 적는 것은 허용.
    # 부적절 표현과 분류명은 겹칠 수 있으므로(예: '기타/불명') 하나만 보고한다.
    hit = None
    for banned in rules.get("location_detail_banned", []):
        if _contains_name(val, banned):
            hit = banned
            break
    if hit is not None:
        out.append(Finding(TIER_A, "R-LOCDETAIL-BANNED", a.cls, a.no, a.id,
                           "장소 상세 부적절 표현",
                           detail=f"'{hit}' → 실제 장소명으로",
                           current=val, start=a.start, end=a.end))
        return out
    # 분류명을 그대로(구분자만 다르게) 적은 경우만 오류. '거리,도로'='거리·도로'.
    # 콤마로 나눈 각 조각을 분류명과 정규화 비교 → 실제 다중 장소는 걸리지 않는다.
    nval = _norm_sep(val)
    pieces = [p for p in (nval,) + tuple(_norm_sep(x) for x in val.split(",")) if p]
    cats_norm = {_norm_sep(c): c for c in rules.get("location_category_names", [])}
    for piece in pieces:
        if piece in cats_norm:
            out.append(Finding(TIER_A, "R-LOCDETAIL-CATEGORY", a.cls, a.no, a.id,
                               "장소 상세에 분류명",
                               detail=f"분류명 '{cats_norm[piece]}' → 실제 장소명으로",
                               current=val, start=a.start, end=a.end))
            break
    return out


def _check_person_name(a: Ann, rules: dict) -> list[Finding]:
    if a.cls != "persons":
        return []
    out = []
    name = a.c.get("name")
    if not isinstance(name, str) or name.strip() == "":
        return out
    nm = name.strip()
    if "(" in nm or ")" in nm:
        out.append(Finding(TIER_A, "R-NAME-PAREN", a.cls, a.no, a.id,
                           "이름 괄호", detail="괄호 지우고 본명만",
                           current=nm, suggest=re.sub(r"\s*\(.*?\)\s*", "", nm).strip(),
                           start=a.start, end=a.end))
    for g in rules.get("generic_name_patterns", []):
        if g in nm:
            out.append(Finding(TIER_A, "R-NAME-GENERIC", a.cls, a.no, a.id,
                               "일반 명칭 이름", detail=f"'{g}' 류 일반 명칭 → 실명으로",
                               current=nm, start=a.start, end=a.end))
            break
    return out


def _check_description(a: Ann, rules: dict, person_names: list[str]) -> list[Finding]:
    if a.cls not in ("actions", "facial_expressions"):
        return []
    out = []
    desc = a.c.get("description")
    if not isinstance(desc, str) or desc.strip() == "":
        return out
    text = desc.strip()
    kr = _CLS_KR[a.cls]

    # 단독 어절
    if len(text.split()) < rules.get("min_description_tokens", 2):
        out.append(Finding(TIER_A, "R-DESC-SHORT", a.cls, a.no, a.id,
                           f"{kr} 설명 단독 어절", detail="묘사를 구체적으로 추가",
                           current=text, start=a.start, end=a.end))

    # 관계어 (확정) — 조사·공백 경계를 요구해 '이모→이모티콘' 류 오탐 방지
    for w in rules.get("relation_words", []):
        if _contains_name(text, w):
            out.append(Finding(TIER_A, "R-DESC-RELATION", a.cls, a.no, a.id,
                               f"{kr} 설명 관계어", detail=f"관계어 '{w}' → 대상 없이 서술",
                               current=text, start=a.start, end=a.end))
            break

    # 실명 (확정)
    for nm in person_names:
        if _contains_name(text, nm):
            out.append(Finding(TIER_A, "R-DESC-NAME", a.cls, a.no, a.id,
                               f"{kr} 설명 실명", detail=f"인물명 '{nm}' → 대상 없이 서술",
                               current=text, start=a.start, end=a.end))
            break

    # 지칭 (검토 — 예외 있음)
    allowed = rules.get("allowed_refs", [])
    masked = text
    for al in allowed:
        masked = masked.replace(al, "")
    for w in rules.get("person_ref_words", []):
        if w in masked:
            out.append(Finding(TIER_B, "R-DESC-REF", a.cls, a.no, a.id,
                               f"{kr} 설명 인물 지칭(검토)",
                               detail=f"'{w}' 지칭 — 대상 없이 서술할지 검토",
                               current=text, start=a.start, end=a.end))
            break

    # 의도 추측 (검토)
    for p in rules.get("intent_patterns", []):
        if p in text:
            out.append(Finding(TIER_B, "R-DESC-INTENT", a.cls, a.no, a.id,
                               f"{kr} 설명 의도 추측(검토)",
                               detail="과한 추측인지 문맥·화면으로 검토",
                               current=text, start=a.start, end=a.end))
            break
    return out


def _check_spelling(a: Ann, rules: dict) -> list[Finding]:
    """설명문의 명백한 오타 — 검토(B). 오탐 위험 때문에 확정하지 않고 사람이 확인.
    rules.spelling_fixes 에 '오타: 바른표기' 로 둔 항목만 본다."""
    if a.cls not in ("actions", "facial_expressions"):
        return []
    desc = a.c.get("description")
    if not isinstance(desc, str) or not desc.strip():
        return []
    text = desc.strip()
    out = []
    for wrong, right in (rules.get("spelling_fixes") or {}).items():
        if wrong and wrong in text:
            out.append(Finding(TIER_B, "R-SPELL", a.cls, a.no, a.id,
                               f"{_CLS_KR[a.cls]} 설명 오타(검토)",
                               detail=f"'{wrong}' → '{right}'",
                               current=text, start=a.start, end=a.end))
    return out


def _check_facial_gaze(a: Ann, rules: dict) -> list[Finding]:
    """표정 설명에 시선·응시 표현이 섞이면 오류 — 응시방향 필드로 분리(검토 B)."""
    if a.cls != "facial_expressions":
        return []
    desc = a.c.get("description")
    if not isinstance(desc, str) or not desc.strip():
        return []
    text = desc.strip()
    for w in rules.get("facial_gaze_words", []):
        if w in text:
            return [Finding(TIER_B, "R-FACE-GAZE", a.cls, a.no, a.id,
                            "표정 설명에 시선 표현(검토)",
                            detail=f"'{w}' — 응시방향 필드로 분리",
                            current=text, start=a.start, end=a.end)]
    return []


def _check_person_overlap(asg: Assignment, rules: dict) -> list[Finding]:
    """같은 인물의 두 구간이 실제로 겹치면 오류(검토 B). 연속 샷의 인접 구간은 제외."""
    persons = [p for p in asg.of("persons") if p.start is not None and p.end is not None]
    by_name: dict[str, list[Ann]] = {}
    for p in persons:
        nm = (p.c.get("name") or "").strip()
        if nm:
            by_name.setdefault(nm, []).append(p)
    out = []
    for nm, segs in by_name.items():
        segs.sort(key=lambda s: s.start)
        for i in range(len(segs)):
            for j in range(i + 1, len(segs)):
                a, b = segs[i], segs[j]
                inter = min(a.end, b.end) - max(a.start, b.start) + 1
                if inter > 1:  # 1프레임 접촉(인접)은 제외, 실제 겹침만
                    out.append(Finding(TIER_B, "R-PERSON-OVERLAP", "persons", b.no, b.id,
                                       "같은 인물 구간 겹침(검토)",
                                       detail=f"'{nm}' #{a.no}와 {inter}프레임 겹침",
                                       start=b.start, end=b.end))
                    break
    return out


def _check_pip_action(a: Ann) -> list[Finding]:
    # PIP 인물은 표정만 — 행동 라벨이 PIP면 오류
    if a.cls == "actions" and str(a.c.get("in_pip")).lower() == "true":
        return [Finding(TIER_A, "R-PIP-ACTION", a.cls, a.no, a.id,
                        "PIP 행동 라벨", detail="PIP는 표정만 — 행동 라벨 삭제",
                        start=a.start, end=a.end)]
    return []


def _check_shot_coverage(asg: Assignment, rules: dict) -> list[Finding]:
    shots = [s for s in asg.of("shots") if s.start is not None and s.end is not None]
    shots.sort(key=lambda s: s.start)
    out = []
    tol = rules.get("shot_coverage_tolerance", 2)
    prev_end = 0
    for s in shots:
        if s.start > prev_end + 1 + tol:
            out.append(Finding(TIER_A, "R-SHOT-GAP", "shots", s.no, s.id,
                               "샷 구간 빈틈", detail=f"{prev_end + 1}~{s.start - 1} 프레임 비어 있음",
                               start=s.start, end=s.end))
        elif s.start < prev_end + 1 - tol:
            out.append(Finding(TIER_A, "R-SHOT-OVERLAP", "shots", s.no, s.id,
                               "샷 구간 겹침", detail=f"이전 샷과 {prev_end - s.start + 1}프레임 겹침",
                               start=s.start, end=s.end))
        prev_end = max(prev_end, s.end)
    if asg.duration_frames and shots:
        if abs(prev_end - asg.duration_frames) > tol:
            out.append(Finding(TIER_A, "R-SHOT-END", "shots", shots[-1].no, shots[-1].id,
                               "샷 끝 불일치",
                               detail=f"마지막 샷 끝 {prev_end} ≠ 영상 길이 {asg.duration_frames}",
                               start=shots[-1].start, end=shots[-1].end))
    return out


def _check_emotion_mismatch(asg: Assignment, rules: dict) -> list[Finding]:
    thr = rules.get("emotion_overlap_threshold", 0.95)
    acts = asg.of("actions")
    faces = asg.of("facial_expressions")
    out = []
    for act in acts:
        a_emo = str(act.c.get("has_emotion")).lower()
        a_name = (act.c.get("name") or "").strip()
        for fac in faces:
            if (fac.c.get("name") or "").strip() != a_name:
                continue
            if _overlap_ratio(act, fac) < thr:
                continue
            f_emo = str(fac.c.get("has_emotion")).lower()
            if a_emo != f_emo:
                out.append(Finding(TIER_B, "R-EMOTION-MISMATCH", "actions", act.no, act.id,
                                   "행동·표정 감정 유무 불일치(검토)",
                                   detail=f"행동 감정={a_emo} / 표정(#{fac.no}) 감정={f_emo} — 95%↑ 겹침",
                                   start=act.start, end=act.end))
    return out


# 화면 검수(C) 안내 — JSON만으로는 판정 불가, 전수 확인 대상
_SCREEN_NOTES = [
    ("R-SCREEN-TIME", "shots", "시간대(낮/밤/기타) 화면 확인"),
    ("R-SCREEN-SHOTTYPE", "shots", "샷타입 화면 확인"),
    ("R-SCREEN-LOCATION", "shots", "장소 유형 화면 확인"),
    ("R-SCREEN-SPLIT", "shots", "샷 경계(전환 구간) 화면 확인"),
    ("R-SCREEN-GAZE", "facial_expressions", "응시방향 화면 확인"),
]


# ----------------------------------------------------------------------
# 진입점
# ----------------------------------------------------------------------

def review_assignment(src: str | Path | dict, rules_path: str | Path | None = None) -> ReviewResult:
    rules = load_rules(rules_path)
    asg = load_assignment(src)
    names: set[str] = set()
    for a in asg.of("persons"):
        nm = (a.c.get("name") or "").strip()
        if not nm:
            continue
        names.add(nm)
        stripped = re.sub(r"\s*\(.*?\)\s*", "", nm).strip()  # 괄호 제거 변형도 매칭
        if stripped:
            names.add(stripped)
    person_names = sorted(names, key=len, reverse=True)

    findings: list[Finding] = []
    for a in asg.anns:
        findings += _check_required(a)
        findings += _check_space(a)
        findings += _check_location_detail(a, rules)
        findings += _check_person_name(a, rules)
        findings += _check_description(a, rules, person_names)
        findings += _check_spelling(a, rules)
        findings += _check_facial_gaze(a, rules)
        findings += _check_pip_action(a)
    findings += _check_shot_coverage(asg, rules)
    findings += _check_emotion_mismatch(asg, rules)
    findings += _check_person_overlap(asg, rules)

    # 정렬: 티어(A<B<C) → 번호
    order = {TIER_A: 0, TIER_B: 1, TIER_C: 2}
    findings.sort(key=lambda f: (order.get(f.tier, 9), f.no))

    stats = {
        "A": sum(1 for f in findings if f.tier == TIER_A),
        "B": sum(1 for f in findings if f.tier == TIER_B),
        "shots": len(asg.of("shots")),
        "persons": len(asg.of("persons")),
        "actions": len(asg.of("actions")),
        "facial": len(asg.of("facial_expressions")),
    }
    return ReviewResult(asg.assignment_id, asg.fps, findings, stats)
