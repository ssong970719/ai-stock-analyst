"""2단계: AI 분석팀 → data/reports/<날짜>/<티커>.json

종목마다
  1) 기업·매크로·퀀트 분석가(동시에)
  2) 리스크 분석가(세 보고서를 받아서)
  3) 상승론자·하락론자(한 번씩, 상대 논리 예상 반박 포함, 동시에)
  4) 최종 판단자(5단계 의견)
claude CLI 를 쓴다. GitHub Actions 에서는 CLAUDE_CODE_OAUTH_TOKEN 이 필요하다.
같은 날짜 보고서가 이미 있으면 건너뛰므로, 중간에 끊겨도 다시 돌리면 이어서 한다.
"""
import json
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
RATINGS = ["Buy", "Overweight", "Hold", "Underweight", "Sell"]
RATING_KO = {"Buy": "매수", "Overweight": "비중 확대", "Hold": "보유", "Underweight": "비중 축소", "Sell": "매도"}


def run_claude(prompt):
    exe = shutil.which("claude")
    if not exe:
        raise RuntimeError("claude CLI 없음")
    last = None
    for wait in (0, 10, 30):
        time.sleep(wait)
        try:
            r = subprocess.run([exe, "-p", "--model", CFG.get("model", "sonnet"), "--output-format", "text"],
                               input=prompt, capture_output=True, text=True, encoding="utf-8", timeout=900)
            if r.returncode != 0:
                raise RuntimeError(r.stderr.strip()[:400] or r.stdout.strip()[:400])
            m = re.search(r"\{.*\}", r.stdout, re.S)
            if not m:
                raise RuntimeError("JSON 없음: " + r.stdout[:300])
            return json.loads(m.group(0))
        except Exception as e:  # noqa: BLE001
            last = e
    raise RuntimeError(str(last))


# ---------------------------------------------------------------- 자료 정리
def P(x, d=1):
    return "–" if x is None else f"{x * 100:+.{d}f}%"


def N(x, d=2):
    if x is None:
        return "–"
    if isinstance(x, (int, float)):
        if abs(x) >= 1e8:
            return f"{x:,.0f}"
        return f"{x:,.{d}f}"
    return str(x)


def block_screen(s):
    if not s.get("picked_by"):
        L = ["이 종목은 스크리너가 고른 종목이 아니라 사용자가 직접 추가한 관심 종목이다. 스크리너 선정 이유·점수 자료는 없다."]
    else:
        L = [f"선정한 기법: {', '.join(s['picked_by'])}"]
        if "mine" in (s.get("source") or []):
            L.append("사용자의 관심 종목 목록에도 들어 있다.")
    for k, v in (s.get("screen_reasons") or {}).items():
        if v:
            L.append(f"- {k}: " + " / ".join(v))
    if s.get("outlook"):
        L.append("이 종목 자신의 과거 기간별 수익률 분포(스크리너 계산: 이 종목의 지난 주가에서 같은 길이 구간을 굴려 잰 것, "
                 "다른 종목 통계가 아님. 기간, 중앙값, 하위, 상위, 표본 수): " +
                 "; ".join(f"{o[0]} {P(o[1])} ({P(o[2])}~{P(o[3])}, n={o[4]})" for o in s["outlook"]))
    if s.get("target"):
        t = s["target"]
        L.append(f"애널리스트 목표가(스크리너 수집): 평균 {N(t.get('mean'))}, 최저 {N(t.get('low'))}, 최고 {N(t.get('high'))}")
    if s.get("fair"):
        L.append(f"스크리너 추정 적정가: {N(s['fair'])}")
    return "\n".join(L)


def block_fund(s, med):
    m, f = s.get("m") or {}, s.get("fund") or {}
    L = []
    if f.get("business"):
        L.append("사업 설명: " + f["business"])
    if f.get("industry") or s.get("industry") or s.get("sector"):
        L.append(f"업종: {f.get('industry') or s.get('industry') or ''} / 섹터: {s.get('sector') or '–'}")
    if m:
        L.append("스크리너 계산 지표: " + ", ".join([
            f"PER {N(m.get('per'))}배", f"PBR {N(m.get('pbr'))}배", f"3년 평균 ROE {P(m.get('roe_3y'))}", f"순이익률 {P(m.get('net_margin'))}",
            f"부채비율 {P(m.get('debt_to_equity'), 0)}", f"배당수익률 {P(m.get('yield'))}", f"배당성향 {P(m.get('payout'), 0)}",
            f"배당 미삭감 {m.get('no_cut_years')}년", f"5년 배당 증가율 {P(m.get('dps_growth_5y'))}"]))
    if med:
        L.append("같은 시장 안정 종목 중앙값: " + ", ".join([f"PER {N(med.get('per'))}배", f"PBR {N(med.get('pbr'))}배",
                                                   f"ROE {P(med.get('roe_3y'))}", f"순이익률 {P(med.get('net_margin'))}"]))
    keys = [("revenueGrowth", "매출 증가율(전년 동기)", "p"), ("earningsGrowth", "이익 증가율", "p"), ("grossMargins", "매출총이익률", "p"),
            ("operatingMargins", "영업이익률", "p"), ("profitMargins", "순이익률", "p"), ("returnOnEquity", "ROE", "p"),
            ("debtToEquity", "부채/자본(%)", "n"), ("currentRatio", "유동비율", "n"), ("freeCashflow", "잉여현금흐름", "n"),
            ("totalCash", "현금", "n"), ("totalDebt", "총부채", "n"), ("totalRevenue", "매출", "n"), ("marketCap", "시가총액", "n"),
            ("trailingPE", "PER(최근 12개월)", "n"), ("forwardPE", "예상 PER", "n"), ("priceToBook", "PBR", "n"), ("enterpriseToEbitda", "EV/EBITDA", "n"),
            ("dividendYield", "배당수익률", "p"), ("payoutRatio", "배당성향", "p"), ("targetMeanPrice", "애널리스트 평균 목표가", "n"),
            ("targetLowPrice", "목표가 최저", "n"), ("targetHighPrice", "목표가 최고", "n"), ("numberOfAnalystOpinions", "애널리스트 수", "n"),
            ("recommendationKey", "애널리스트 의견", "s"), ("heldPercentInsiders", "내부자 지분", "p"), ("heldPercentInstitutions", "기관 지분", "p"),
            ("shortPercentOfFloat", "공매도 비율", "p"), ("next_earnings", "다음 실적 발표일", "s")]
    y = [f"{lab} {P(f[k]) if t == 'p' else N(f[k])}" for k, lab, t in keys if f.get(k) is not None and f.get(k) != "none"]
    if y:
        L.append(f"야후 재무 요약(통화 {f.get('financialCurrency') or s['currency']}): " + ", ".join(y))
    if f.get("naver"):
        L.append("네이버 증권 지표: " + ", ".join(f"{k} {v}" for k, v in f["naver"].items()))
    if f.get("naver_consensus"):
        L.append("네이버 컨센서스: " + json.dumps(f["naver_consensus"], ensure_ascii=False))
    return "\n".join(L) or "재무 자료 없음"


def block_px(s, bench_name):
    x = s.get("px")
    if not x:
        return "주가 자료 없음"
    L = [f"기준일 {x['date']}, 종가 {N(x['close'])} {s['currency']}",
         f"수익률: 1개월 {P(x['ret_1m'])}, 3개월 {P(x['ret_3m'])}, 6개월 {P(x['ret_6m'])}, 1년 {P(x['ret_1y'])}",
         f"{bench_name}: 3개월 {P(x.get('bench_ret_3m'))}, 1년 {P(x.get('bench_ret_1y'))}",
         f"1년 변동성(연율) {P(x['vol_1y'], 0)}, 1년 최대 낙폭 {P(x['mdd_1y'], 0)}, 베타 {N(x.get('beta_1y'))}, 상관계수 {N(x.get('corr_1y'))}",
         f"52주 고점 대비 {P(x['from_52w_high'])}, 저점 대비 {P(x['from_52w_low'])}",
         f"이동평균 대비: 20일 {P(x['vs_ma20'])}, 50일 {P(x['vs_ma50'])}, 200일 {P(x['vs_ma200'])}, 50일선>200일선: {x.get('ma50_over_ma200')}",
         f"RSI(14) {x.get('rsi14')}, 최근 20일 거래량 / 120일 평균 {x.get('vol20_vs_vol120')}"]
    wk = x.get("weekly", [])[-26:]
    if wk:
        L.append("최근 26주 주간 종가: " + ", ".join(f"{d[5:]} {N(v)}" for d, v in wk))
    return "\n".join(L)


def block_news(s):
    if not s.get("news"):
        return "최근 뉴스 없음"
    return "\n".join(f"[뉴스{i + 1}] {n['date']} {n['source']}: {n['title']}" for i, n in enumerate(s["news"]))


def block_macro(D, s):
    L = ["주요 지표(최근값, 1주, 1개월, 3개월, 1년 변화):"]
    for m in D["macro"]:
        L.append(f"- {m['name']}: {N(m['last'])} ({P(m['chg_1w'])}, {P(m['chg_1m'])}, {P(m['chg_3m'])}, {P(m['chg_1y'])})")
    o = D["outlook"]
    L.append(f"\n{o['report']['publisher']} 「{o['report']['title']}」({o['report']['basis']}) 거시 요약:")
    L += [f"- {x}" for x in o["macro"]]
    if s.get("sector_outlook"):
        for so in s["sector_outlook"]:
            L.append(f"이 종목 분야({so['name']}) 2027 전망: {so['tone']} — {so['oneline']}")
    else:
        L.append("이 종목에 직접 대응하는 2027 분야 전망은 없음" + (f"(한국 업종: {s.get('industry')})" if s.get("industry") else "(미국 종목)"))
    return "\n".join(L)


def head(D, s):
    mk = CFG["markets"][s["market"]]
    return f"분석 대상: {s['name']} ({s['ticker']}, {mk['name']} 시장, 통화 {s['currency']})\n자료 기준: {D['date']}"


RULES = """작성 규칙:
- 아래 자료에 있는 사실·수치만 근거로 쓴다. 자료에 없는 수치·사건·실적을 만들어 내지 않는다.
- 각 근거 끝에 출처 표시를 붙인다: [재무] [주가] [뉴스n] [매크로] [전망] [스크리너]
- 자료에서 바로 나오지 않는 해석·추론은 문장 끝에 (추정)을 붙인다.
- 자료가 부족하면 부족하다고 쓴다.
- 한국어로, 짧고 분명하게 쓴다.
- 출력은 JSON 객체 하나만. 코드블록·설명 문장 없이."""

ANALYST_SCHEMA = """{"view": "긍정" | "중립" | "부정", "confidence": 1~5 정수, "headline": "한 줄 결론",
 "points": [{"text": "근거 문장", "src": "[주가]"} ... 3~5개], "watch": ["앞으로 확인할 것" 1~3개]}"""


def p_equity(D, s):
    med = D["medians"].get(s["market"], {})
    return f"""너는 투자 리서치팀의 '기업 분석가'다. 회사가 무엇을 하고, 실적이 어떻고, 가치가 어느 정도인지 판단한다.
{head(D, s)}

[재무]
{block_fund(s, med)}

[스크리너]
{block_screen(s)}

[뉴스]
{block_news(s)}

{RULES}
출력 형식:
{ANALYST_SCHEMA}"""


def p_macro(D, s):
    return f"""너는 투자 리서치팀의 '매크로 전략가'다. 금리·환율·경기·업종 흐름이 이 종목에 유리한지 불리한지 판단한다.
{head(D, s)}
업종: {(s.get('fund') or {}).get('industry') or s.get('industry') or s.get('sector') or '–'}

[매크로] [전망]
{block_macro(D, s)}

[주가] 요약
{block_px(s, CFG['markets'][s['market']]['bench_name'])}

{RULES}
출력 형식:
{ANALYST_SCHEMA}"""


def p_quant(D, s):
    return f"""너는 투자 리서치팀의 '퀀트 분석가'다. 주가가 어떻게 움직여 왔고 추세·변동성·상대 강도가 무엇을 말하는지 판단한다.
{head(D, s)}

[주가]
{block_px(s, CFG['markets'][s['market']]['bench_name'])}

[스크리너]
{block_screen(s)}

{RULES}
출력 형식:
{ANALYST_SCHEMA}"""


def rep_text(name, r):
    if not r or r.get("error"):
        return f"{name}: 보고서 없음"
    pts = "\n".join(f"  - {p.get('text')} {p.get('src', '')}" for p in r.get("points", []))
    return f"{name} (의견 {r.get('view')}, 확신 {r.get('confidence')}/5): {r.get('headline')}\n{pts}"


def p_risk(D, s, reps):
    return f"""너는 투자 리서치팀의 '리스크 분석가'다. 이 종목을 지금 사면 손실이 날 수 있는 이유와, 그것을 미리 알아챌 신호를 정리한다.
{head(D, s)}

[주가]
{block_px(s, CFG['markets'][s['market']]['bench_name'])}

[재무]
{block_fund(s, D['medians'].get(s['market'], {}))}

[뉴스]
{block_news(s)}

다른 분석가 보고서(다시 조사하지 말고 증거로 읽을 것):
{rep_text('기업 분석', reps.get('equity'))}
{rep_text('매크로', reps.get('macro'))}
{rep_text('퀀트', reps.get('quant'))}

{RULES}
출력 형식:
{{"level": "낮음" | "보통" | "높음", "headline": "한 줄 결론",
 "risks": [{{"risk": "위험 내용", "likelihood": "낮음" | "보통" | "높음", "signal": "미리 알 수 있는 신호", "src": "[주가]"}} ... 3~5개],
 "note": "포지션을 잡는다면 유의할 점 한두 문장"}}"""


def all_reports(reps):
    r = reps.get("risk") or {}
    rk = "\n".join(f"  - {x.get('risk')} (가능성 {x.get('likelihood')}, 신호: {x.get('signal')}) {x.get('src', '')}" for x in r.get("risks", []))
    return "\n\n".join([rep_text("기업 분석", reps.get("equity")), rep_text("매크로", reps.get("macro")), rep_text("퀀트", reps.get("quant")),
                        f"리스크 분석 (위험 수준 {r.get('level')}): {r.get('headline')}\n{rk}" if r and not r.get("error") else "리스크 분석: 보고서 없음"])


def p_side(D, s, reps, side):
    who = "상승론자" if side == "bull" else "하락론자"
    goal = "이 종목을 지금 사야 하는 이유" if side == "bull" else "이 종목을 지금 사면 안 되는 이유"
    other = "하락론자" if side == "bull" else "상승론자"
    return f"""너는 투자 토론의 '{who}'다. 분석팀 보고서를 근거로 {goal}를 가장 설득력 있게 주장한다. 기간은 {CFG['horizon']}이다.
{head(D, s)}

분석팀 보고서:
{all_reports(reps)}

[뉴스]
{block_news(s)}

{RULES}
- 보고서에 붙은 출처 표시를 그대로 이어 쓴다.
- {other}가 펼칠 가장 강한 반론을 예상하고, 그에 대한 반박도 쓴다.
출력 형식:
{{"thesis": "핵심 주장 한두 문장", "arguments": [{{"text": "논거", "src": "[재무]"}} ... 3~4개],
 "expected_counter": "{other}의 예상 반론", "rebuttal": "그에 대한 반박"}}"""


def side_text(name, r):
    if not r or r.get("error"):
        return f"{name}: 주장 없음"
    a = "\n".join(f"  - {x.get('text')} {x.get('src', '')}" for x in r.get("arguments", []))
    return f"{name}: {r.get('thesis')}\n{a}\n  예상 반론: {r.get('expected_counter')}\n  반박: {r.get('rebuttal')}"


def p_judge(D, s, reps):
    return f"""너는 투자 리서치팀의 '최종 판단자(포트폴리오 매니저)'다. 분석팀 보고서와 찬반 토론을 저울질해 {CFG['horizon']} 기준 투자 의견을 낸다.
{head(D, s)}

분석팀 보고서:
{all_reports(reps)}

찬반 토론:
{side_text('상승론자', reps.get('bull'))}

{side_text('하락론자', reps.get('bear'))}

의견 5단계:
- Buy(매수): 지금 사거나 늘릴 근거가 강하다
- Overweight(비중 확대): 유리하다, 조금씩 늘린다
- Hold(보유): 갖고 있다면 유지, 새로 사기엔 근거가 팽팽하다
- Underweight(비중 축소): 불리하다, 일부 줄인다
- Sell(매도): 피하거나 판다
Hold는 양쪽 근거가 정말 팽팽할 때만 쓴다. 어느 쪽이 더 강한지 분명히 판단한다.
어느 쪽 주장이 더 자료에 근거했는지로 판단하고, 근거 없는 주장은 깎아서 본다.

{RULES}
출력 형식:
{{"rating": "Buy" | "Overweight" | "Hold" | "Underweight" | "Sell", "confidence": 1~5 정수,
 "winner": "상승론" | "하락론" | "팽팽", "summary": "결론 2~3문장",
 "why": [{{"text": "판단 근거", "src": "[주가]"}} ... 3~4개],
 "key_risks": ["의견을 위협하는 위험" 2~3개],
 "change_view": "의견을 바꾸게 될 조건 한두 문장",
 "action": "실행 방법 한 문장(예: 분할 매수, 실적 발표 확인 후 등)"}}"""


# ---------------------------------------------------------------- 실행
def safe(fn, *a):
    try:
        return fn(*a)
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)[:300]}


def analyze(D, s, outdir):
    f = outdir / (re.sub(r"[^\w.-]", "_", s["ticker"]) + ".json")
    if f.exists():
        old = json.loads(f.read_text(encoding="utf-8"))
        if not (old.get("judge") or {}).get("error"):
            print("  · 이미 있음", s["name"])
            return old
    t0 = time.time()
    reps = {}
    with ThreadPoolExecutor(3) as ex:
        futs = {k: ex.submit(safe, lambda p: run_claude(p), fn(D, s)) for k, fn in (("equity", p_equity), ("macro", p_macro), ("quant", p_quant))}
        for k, fu in futs.items():
            reps[k] = fu.result()
    reps["risk"] = safe(run_claude, p_risk(D, s, reps))
    with ThreadPoolExecutor(2) as ex:
        b = ex.submit(safe, run_claude, p_side(D, s, reps, "bull"))
        r = ex.submit(safe, run_claude, p_side(D, s, reps, "bear"))
        reps["bull"], reps["bear"] = b.result(), r.result()
    j = safe(run_claude, p_judge(D, s, reps))
    if not j.get("error"):
        raw = str(j.get("rating", "")).strip()
        if raw not in RATINGS:
            # 대소문자·공백 차이만 허용. 그 밖의 값은 Hold로 바꾸지 않고 '판정 실패'로 남긴다.
            fixed = next((x for x in RATINGS if x.lower() == raw.lower().replace(" ", "")), None)
            if fixed:
                j["rating"] = fixed
            else:
                j = {"error": f"판정값을 읽지 못함: {raw[:40]!r}", "raw": {k: j.get(k) for k in ("summary", "rating")}}
        if not j.get("error"):
            j["rating_ko"] = RATING_KO[j["rating"]]
    reps["judge"] = j
    reps["ticker"] = s["ticker"]
    reps["seconds"] = round(time.time() - t0)
    f.write_text(json.dumps(reps, ensure_ascii=False, indent=1), encoding="utf-8")
    errs = [k for k, v in reps.items() if isinstance(v, dict) and v.get("error")]
    print(f"  ✓ {s['name']}: {j.get('rating', '실패')} ({reps['seconds']}초){' 실패: ' + ','.join(errs) if errs else ''}")
    return reps


def only_set():
    """--only TICKER[,TICKER] : 그 종목만 처리(내 관심 종목을 바로 분석할 때)."""
    import sys as _s
    if "--only" not in _s.argv:
        return None
    i = _s.argv.index("--only")
    raw = _s.argv[i + 1] if i + 1 < len(_s.argv) else ""
    return {t.strip() for t in raw.split(",") if t.strip()}


def main():
    D = json.loads((ROOT / "data" / "input.json").read_text(encoding="utf-8"))
    stocks = D["stocks"]
    only = only_set()
    if only is not None:
        stocks = [s for s in stocks if s["ticker"] in only or s["code"] in only]
    if "--limit" in sys.argv:
        stocks = stocks[: int(sys.argv[sys.argv.index("--limit") + 1])]
    outdir = ROOT / "data" / "reports" / D["date"]
    outdir.mkdir(parents=True, exist_ok=True)
    print(f"AI 분석팀: {len(stocks)}종목, 종목당 claude 7회")
    with ThreadPoolExecutor(CFG.get("stock_workers", 2)) as ex:
        list(ex.map(lambda s: analyze(D, s, outdir), stocks))
    names = {re.sub(r"[^\w.-]", "_", s["ticker"]) + ".json" for s in stocks}
    ok = sum(1 for f in outdir.glob("*.json") if f.name in names and not (json.loads(f.read_text(encoding="utf-8")).get("judge") or {}).get("error"))
    print(f"완료: 최종 의견 {ok}개 → {outdir}")
    if ok == 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
