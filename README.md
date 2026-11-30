# 큐캐스트 (QueueCast)

2026 한국체육산업개발(주) 공공데이터 활용 경진대회 출품작 · 팀 33℃

올림픽공원 공연 관객이 야외에서 기다리는 시간대의 폭염·한파 위험을 3일 전부터 예보하고,
공단·주최사에는 단계별 대응 카드를, 관객에게는 도착·준비 안내(한·영)를 제공하는 웹 서비스.

- 데모: https://sseii.github.io/queuecast/
- 마감: 2026-12-01(화) 18:00 / 팀 목표: 12-01 오전 제출

## 동작 구조

```
기상청 단기예보 ─┐
KOPIS 공연목록 ──┼─▶ engine/ (체감온도·위험 단계 계산) ─▶ web/public/data/forecast.json ─▶ web/ (화면)
영문 공연정보 ───┤
편의시설 정보 ───┘
```

데이터 형식은 [`docs/JSON_형식.md`](docs/JSON_형식.md)를 기준으로 한다.

### 갱신 정책 (GitHub Actions)

| 시점 | 갱신 시각 (한국시간) | 내용 |
|---|---|---|
| 공연 3일 전~전날 | 매일 05:13·05:43, 17:13·17:43 | 기상청 단기예보 + KOPIS 공연 일정 + 영문 공연정보 |
| 공연 당일 | 05시부터 3시간마다 13분·43분 (05·08·11·14·17·20시) | 기상청 단기예보만 다시 받아 그날 공연 예보 갱신 |
| KOPIS 장애 | ― | 직전 forecast.json의 공연 목록으로 기상 예보만 다시 계산 (stale=false) |
| 기상청 장애 | ― | 직전 정상 forecast.json 유지 (stale=true), 화면에 기준 시각 표시 |

- cron은 UTC 기준: `13,43 20,23,2,5,8,11 * * *` (한국시간 05:13·05:43 … 20:13·20:43). GitHub 예약 실행은 :00·:30에 몰려 누락·지연되기 쉬워 13분·43분으로, 시간대마다 2번 돌린다
- 05시대·17시대 실행(지연 대비 05:00~07:59, 17:00~19:59 시작)은 전체 갱신, 나머지는 "오늘 공연이 있을 때만" 기상 갱신
- 기존 forecast.json이 6시간보다 오래됐으면 시각과 상관없이 전체 갱신 (예약 실행이 늦게 시작돼 기상 갱신만 하고 끝나는 문제 대비)
- 시작 시각이 지난 공연은 목록에서 뺀다

## 역할

| 역할 | 담당 | 브랜치 | 기획서 |
|---|---|---|---|
| 팀장 (데이터·문서 총괄) | 분석·그림, 대응 문구(actions.json), 만차 예상 시각 표, 제출 | `docs` | 전체 편집 |
| 예보 엔진 | 배수하 — API 호출, 체감온도·단계 계산, forecast.json 자동 생성 | `engine` | 3-(1), 5-1·5-2 검토 |
| 웹 데모 | 김채린 — 공연 카드·대응 카드·관객 안내·편의시설 화면, 화면 캡처 | `web` | 그림 1(구성도), 3-(4)~(6) 화면 |

## 폴더 구조

| 폴더 | 내용 | 담당 |
|---|---|---|
| `engine/` | 예보 엔진 (Python) | 수하 |
| `web/` | 웹 서비스 (Vite). main 에 push 되면 자동 배포 | 채린 |
| `web/public/data/` | forecast.json·replay_2025.json(엔진), actions.json(팀장) | 수하, 팀장 |
| `analysis/` | 엔진이 읽는 기준 데이터 (replay_input.csv, parking_full_eta.json, facilities.json) | 팀장 |
| `scripts/` | 공공데이터 내려받기·점검 스크립트 (kspo_check.py) | 팀장 |
| `docs/` | 기획서, 데이터 형식 문서, 그림(`docs/images/`) | 팀장 |

## 브랜치 규칙

- `main` 은 배포용. 직접 push 하지 않고 Pull Request 로 합친다.
- 각자 작업 브랜치: `engine`, `web`, `docs`
- 작업 시작 전 항상 `git pull origin main` 으로 main 최신 내용을 내 브랜치에 받는다.
- 작업 → commit → 자기 브랜치에 push → GitHub 에서 Pull Request → 한 명 이상 확인 후 merge
- 커밋 메시지: `타입(영역): 내용 (#이슈번호)` 예) `feat(engine): 체감온도 계산 추가 (#4)`
- Claude로 작업할 때도 같다: "engine(또는 web) 브랜치에 올리고 PR 만들어 줘"처럼 브랜치를 꼭 지정한다.

## 실행 방법

웹
```
cd web
npm install
npm run dev
```
브라우저에서 표시되는 주소(http://localhost:5173/queuecast/)로 접속.

엔진 (로컬 테스트)
```
cd engine
pip install -r requirements.txt
set DATAGOKR_KEY=본인_공공데이터포털_키
set KOPIS_KEY=본인_KOPIS_키
python forecast.py
```
- 오늘 공연만 기상 갱신 (KOPIS 호출 없음): `python forecast.py --weather-only`
- 자동 갱신 수동 실행: GitHub → Actions → forecast → Run workflow (mode: full / weather-only)

## 데이터 이용 조건 (꼭 지킬 것)

| API | 제한 | 우리 사용량 | 지킬 것 |
|---|---|---|---|
| 기상청 단기예보 | 개발계정 일일 10,000건 | 하루 약 7건 | 한도 초과 오류(코드 22) 시 직전 예보 유지 |
| KOPIS | 초당 10회 이상 호출 시 서비스 중지, 출처 미표기 시 중단 | 하루 약 30건 | 호출 사이 `time.sleep(0.3)` 이상, 요청에 User-Agent 헤더 필수 |
| 영문 공연정보 | 포털 기준 | 하루 1건 | 05:30 실행에서만 조회 |

- 웹 화면 하단 출처 표기 (필수):
  `출처: (재)예술경영지원센터 공연예술통합전산망(www.kopis.or.kr), 한국체육산업개발(주)·국민체육진흥공단·기상청 공공데이터`
- 편의시설 정보는 2021년 조사 기준 → 화면에 "2021년 조사 기준" 표기

## 절대 하지 말 것

- API 키를 코드·커밋·단톡에 올리지 않는다. 키는 로컬 환경변수·`keys.json`(gitignore 처리)이나 GitHub Secrets(`DATAGOKR_KEY`, `KOPIS_KEY`)에만 둔다.
- 원천 CSV(입출차 등)를 커밋하지 않는다 (GitHub 파일 하나 100MB 제한). 분석 결과 요약 CSV·JSON만 올린다.
- 예보 생성에 실패했을 때 기존 forecast.json을 빈 파일이나 오류 내용으로 덮어쓰지 않는다.
