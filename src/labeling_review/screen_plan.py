"""화면 검수 계획 생성.

JSON만으로 판정할 수 없는 항목(시간대·샷타입·장소·응시방향·샷 경계)을
화면으로 전수 확인하기 위한 캡처 계획을 만든다. 실제 캡처는 브라우저
helper.js 가 이 계획을 읽어 수행한다.

계획은 '시트' 단위로, 각 시트는 여러 라벨의 대표 프레임을 담는다.
대표 프레임은 구간 중앙 프레임을 쓴다.
"""
from __future__ import annotations

from .engine import load_assignment, Assignment


def _mid(start, end):
    if start is None or end is None:
        return None
    return (start + end) // 2


def build_screen_plan(src, cols: int = 4, rows: int = 3) -> dict:
    asg: Assignment = load_assignment(src)
    per_sheet = cols * rows

    # 샷 시트: 시간대·샷타입·장소 전수 확인
    shot_items = []
    for s in asg.of("shots"):
        f = _mid(s.start, s.end)
        if f is None:
            continue
        loc = ",".join(s.c.get("location", []) or [])
        st = ",".join(s.c.get("shot_type", []) or [])
        td = ",".join(s.c.get("time_of_day", []) or [])
        shot_items.append({"no": s.no, "frame": f,
                           "label": f"#{s.no} {td}/{st}/{loc}"})

    # 표정 시트: 응시방향·감정 확인
    face_items = []
    for fa in asg.of("facial_expressions"):
        f = _mid(fa.start, fa.end)
        if f is None:
            continue
        gaze = fa.c.get("gaze_direction", "")
        face_items.append({"no": fa.no, "frame": f,
                           "label": f"#{fa.no} {gaze}"})

    sheets = []
    for k in range(0, len(shot_items), per_sheet):
        sheets.append({"title": "샷(시간대·샷타입·장소)", "cols": cols, "rows": rows,
                       "items": shot_items[k:k + per_sheet]})
    fc, fr = 3, 2
    for k in range(0, len(face_items), fc * fr):
        sheets.append({"title": "표정(응시방향)", "cols": fc, "rows": fr,
                       "items": face_items[k:k + fc * fr]})

    return {
        "assignment_id": asg.assignment_id,
        "fps": asg.fps,
        "sheets": sheets,
        "note": "각 프레임을 화면으로 확인해 시간대/샷타입/장소/응시방향/샷 경계를 전수 점검",
    }
