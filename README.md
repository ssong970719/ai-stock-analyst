# AI 분석팀 종목 리포트

[주식 스크리너](https://ssong970719.github.io/stock-screener/)가 숫자 규칙으로 고른 상위 종목을,
AI 분석팀이 한 번 더 검토해 매주 5단계 투자 의견을 내는 사이트입니다.
[TradingAgents](https://github.com/TauricResearch/TradingAgents)(Apache-2.0)의 구조를 참고했습니다
(전문 분석가 → 리스크 점검 → 찬반 토론 → 최종 판단, 모든 근거에 출처 표시).
AI 의견은 마지막에 **숫자로 한 번 더 검증**합니다. [day-trader-skill](https://github.com/Jakeschincariol/day-trader-skill)(Jake Schincariol, MIT)의
손절·목표 계획, 타임머신(1만 번 모의 실험), 수량 계산 방법을 일봉 20거래일 스윙에 맞게 다시 짰습니다(코드는 가져오지 않음).
차트는 [TradingView Lightweight Charts](https://github.com/tradingview/lightweight-charts)(Apache-2.0)를 씁니다.

**투자 권유가 아닌 참고용 분석입니다.**

## 흐름

| 단계 | 파일 | 하는 일 |
| --- | --- | --- |
| 1 | `gather.py` | 스크리너 `latest.json`에서 시장마다 종합 상위 5 + 차트 종합 상위 5를 고르고, 야후 주가 2년·재무 요약, 네이버 지표, 구글 뉴스 제목(2주), 매크로 지표, 2027 분야 전망을 모아 `data/input.json`으로 저장 |
| 2 | `agents.py` | 종목마다 Claude 7회: 기업·매크로·퀀트 분석가(동시) → 리스크 분석가 → 상승론자·하락론자(동시) → 최종 판단자. 결과는 `data/reports/<날짜>/` (다시 돌리면 이어서 함) |
| 3 | `verify.py` | 숫자 검증: 진입 = 마지막 종가, 손절 = AI가 말한 하단 가격 → 최근 20일 최저가 → 2 ATR 순(손절 폭 1~3 ATR일 때만), 목표 = 2R. 최근 500거래일 일봉을 5일 묶음으로 다시 뽑는 모의 실험 10,000회(시드 19), 과거 모든 날·비슷한 날에 같은 규칙 적용, 수수료·세금 반영, 계좌 1,000만원·1% 손실 기준 수량. 판정: 유리 / 동전 던지기 / 불리. 결과는 `data/verify/<날짜>/` |
| 4 | `build.py` | `archive/<날짜>.json`으로 보관하고, 지난주 대비 의견 변화와 성적표(의견 후 수익률 vs 지수)를 계산해 `public/`에 페이지 생성. 일봉은 `data/ohlc/`(최근 400일)로 저장해 차트에 씀 |

## 자동 실행

`.github/workflows/weekly.yml`: 매주 월요일 오후 4시(KST). Actions 화면의 **Run workflow**로 바로 돌릴 수도 있습니다
(`build_only`를 켜면 AI 분석 없이 페이지만 다시 만듭니다).

저장소 **Settings → Secrets → Actions**에 `CLAUDE_CODE_OAUTH_TOKEN`(터미널에서 `claude setup-token`으로 발급)이 있어야 합니다.
API 추가 비용은 없고 Claude 구독 사용량을 씁니다(한 주에 최대 20종목 × 7회 = 140회 호출, 약 10~15분).

## 설정 (`config.json`)

- `pick`: 시장마다 고를 종목 수 (`composite` 종합, `chart_composite` 차트 종합)
- `model`: 사용할 Claude 모델 (기본 `sonnet`)
- `horizon`: 의견의 기간 (기본 3~6개월)
- `stock_workers`: 동시에 분석할 종목 수
- `verify`: 숫자 검증 설정(기간 20일, 목표 2R, 모의 실험 횟수·시드, ATR·손절 규칙, 예시 계좌, 수수료·세금 가정)

## 로컬에서

```bash
pip install -r requirements.txt
python gather.py
python agents.py --limit 2   # 2종목만 시험
python verify.py              # 숫자 검증(Claude 호출 없음)
python build.py
python -m http.server -d public 8000
```
