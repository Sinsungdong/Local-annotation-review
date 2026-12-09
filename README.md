# labeling-review

영상 데이터라벨링 어노테이션 **검수 보조 도구**. 할당 JSON을 받아 규칙 위반을
찾아내고, 붙여넣기용 반려 코멘트와 화면 검수 계획을 만든다. 로컬 MCP 서버로
붙여 쓰거나, 명령줄로 직접 돌릴 수 있다.

## 설계 원칙 — 데이터 경계

- **로컬 전용(stdio).** MCP 서버는 표준 입출력으로만 통신한다. 할당 JSON이
  인터넷으로 나가지 않고 내 PC 안에서 처리된다.
- **민감정보는 반환하지 않는다.** JSON에는 이메일·서명된 영상 URL·내부 경로가
  들어 있다. 엔진은 검수에 필요한 값만 읽고, 결과에는 오류 목록만 담는다.
- **실제 데이터는 커밋하지 않는다.** `.gitignore`가 모든 `*.json`(합성 샘플
  제외)·영상·결과물을 막는다. 공개 저장소에는 가짜 샘플만 올라간다.
- **검수 기준은 비공개.** 프로젝트별 상세 기준이 담기는 `config/rules.yaml`은
  `.gitignore` 된다. 공개 저장소에는 구조만 보여주는 `config/rules.example.yaml`(예시값)만 둔다.

## 구조

```
src/labeling_review/
  engine.py       코어 규칙 엔진 (순수 Python, MCP와 독립)
  comment.py      findings → 반려 코멘트
  screen_plan.py  화면 검수 캡처 계획
  cli.py          명령줄 도구
  server.py       MCP 서버 (얇은 껍데기)
  default_rules.yaml   설치형(uvx·pip) 폴백용 내장 기본 기준
config/
  rules.example.yaml   공개용 예시 기준 (복사해서 rules.yaml 로 쓴다)
samples/
  sample_assignment.json   합성 샘플(가짜 데이터, 오류 심어둠)
browser/
  helper.js       화면 캡처용 브라우저 스크립트
tests/
  test_engine.py
```

## 설치

```bash
pip install -e .
# 또는 의존성만: pip install pyyaml "mcp>=1.2"
```

검수 기준을 내 것으로:

```bash
cp config/rules.example.yaml config/rules.yaml   # rules.yaml 은 커밋되지 않음
```

규칙 로드 우선순위: `LABELING_REVIEW_RULES`(또는 CLI 인자) → `config/rules.yaml`
→ `config/rules.example.yaml`(소스 체크아웃) → **패키지 내장 기본값**(`uvx`·일반
설치처럼 `config/` 가 없는 환경). 그래서 설치만 해도 바로 동작하고, 자기 기준을
쓰려면 `rules.yaml` 을 만들거나 환경변수로 가리키면 된다.

## 명령줄 사용

```bash
labeling-review 할당.json                 # 반려 코멘트 출력
labeling-review 할당.json --plan          # 화면 검수 계획까지
labeling-review 할당.json --json          # 결과를 JSON으로
python -m labeling_review.cli 할당.json   # 설치 없이도
```

## MCP 연결 (로컬 stdio)

Claude Desktop 의 `claude_desktop_config.json` 에 추가:

```json
{
  "mcpServers": {
    "labeling-review": {
      "command": "labeling-review-mcp",
      "env": { "LABELING_REVIEW_RULES": "/절대경로/config/rules.yaml" }
    }
  }
}
```

`uvx` 로 설치 없이 실행하려면 `command` 를 `uvx` 로, `args` 를
`["--from", "git+https://github.com/Sinsungdong/Local-annotation-review", "labeling-review-mcp"]`
로 둔다.

노출되는 도구:

| 도구 | 입력 | 출력 |
|---|---|---|
| `review_assignment` | 할당 JSON(문자열/경로) | 오류 목록 + 통계 |
| `make_reject_comment` | 할당 JSON | 붙여넣기용 반려 코멘트(A) + 검토(B) |
| `plan_screen_review` | 할당 JSON | 화면 검수 캡처 계획 |

## 검수 흐름

1. **규칙 검사(로컬)** — `review_assignment` / `make_reject_comment`.
   JSON만으로 판정하는 확정(A)·검토(B) 항목을 잡는다.
2. **화면 검수** — `plan_screen_review` 로 계획을 받고, 열린 라벨링 탭에
   `browser/helper.js` 를 주입해 시트를 떠 시간대·샷타입·장소·응시방향·샷 경계를
   전수 확인한다.
3. **반려 코멘트** — 확정 항목을 번호 코멘트로 붙여넣는다.

## 규칙 티어

- **A (확정)** — 화면 없이 바로 반려: 속성 누락, 앞뒤 공백, 장소 상세 분류명·
  부적절 표현(콤마로 여러 장소를 적는 분할화면 표기는 허용), 이름 괄호·일반 명칭,
  설명 속 관계어·실명, 단독 어절 설명, PIP 행동 라벨, 샷 구간 빈틈·겹침.
- **B (검토)** — 사람이 한 번 더: 인물 지칭, 의도 추측, 감정 유무 불일치.
- **C (화면)** — 영상을 봐야만: 시간대·샷타입·장소·응시방향·샷 경계.

기준 세부는 `config/rules.yaml` 에서 조정한다.

## 커밋 전 체크리스트

- [ ] `git status` 에 실제 할당 `*.json` 이 없다 (samples 제외).
- [ ] `config/rules.yaml` 이 추적되지 않는다 (example 만 올라간다).
- [ ] 영상·캡처(`*.mp4`, `*.png`, `out/`)가 없다.
- [ ] 코드·샘플에 실제 이름·이메일·URL이 없다.
