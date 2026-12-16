"""3단계: 숫자로 다시 검증(스윙) → data/verify/<날짜>/<티커>.json

day-trader-skill(Jake Schincariol, MIT)의 방법을 일봉·20거래일 스윙에 맞게 다시 짰다.
원본 코드는 가져오지 않고 방법만 따랐다: 손절·목표를 먼저 정하고(trader-exit), 남은 기간을
종목 자신의 과거 봉으로 1만 번 다시 돌리고(trader-timemachine), 같은 규칙을 과거 모든 날에
다시 적용하고, 최대 손실에 맞춰 수량을 정한다(trader-budget·trader-risk).

계획
  진입   마지막 종가
  손절   ① AI 최종 판단의 '의견이 바뀔 조건'에 나온 하단 가격(이탈·하회·하단 등) 바로 아래
         ② 최근 20거래일 최저가에서 0.25 ATR 아래
         ③ 진입가 − 2 ATR(14일)
         ①·②는 손절 폭이 1~3 ATR 안일 때만 쓰고, 아니면 다음 규칙으로 넘어간다.
  목표   진입가 + 2R (R = 진입가 − 손절가). 한국 주식은 호가 단위에 맞춘다(손절 내림, 목표 올림).
  기간   20거래일. 그때까지 둘 다 안 닿으면 20일째 종가로 평가한다.

모의 실험: 최근 약 2년(500거래일) 일봉의 (시가·고가·저가·종가)/전일 종가 비율을 5일 묶음으로
  뽑아 이어 붙이는 블록 부트스트랩 10,000회(시드 고정).
  기본 판정은 '추세 제거' 결과다: 과거 평균 상승(하락) 속도를 빼서, 오른 종목이 앞으로도 오른다고
  가정하지 않는다(변동성·꼬리 모양만 남김). 과거 추세를 그대로 넣은 결과는 '참고'로 함께 남긴다. 하루 안에 손절과 목표를 모두 건드리면
  손절로 본다(보수적). 시가가 손절가 아래로 갭하락하면 시가에 나간 것으로 본다(−1R보다 나쁨).
비용: 매수·매도 수수료와 매도 거래세를 R로 바꿔 뺀다(config.json → verify.costs).
판정: 비용을 뺀 평균 R(기대값)로 정한다. +0.10R 이상이면 '유리', −0.10R 이하면 '불리', 그 사이는
  '동전 던지기'(±0.25R 넘으면 '강하게'). 추세를 뺀 모의 실험에서 기대값이 0 근처면 본전 게임이라는 뜻이라
  동전 던지기가 많이 나오는 것이 정상이다. 목표 먼저 비율과 본전 비율(2R이면 33%)은 설명으로 함께 보인다.
  과거 움직임으로 만든 모의 실험이지 예측이 아니다.
"""
import json
import math
import random
import re
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
V = CFG["verify"]
POS, NEG = ("Buy", "Overweight"), ("Underweight", "Sell")


def safe_name(t):
    return re.sub(r"[^\w.-]", "_", t)


# ---------------------------------------------------------------- 가격 단위
def kr_tick(p):
    for lim, t in ((2000, 1), (5000, 5), (20000, 10), (50000, 50), (200000, 100), (500000, 500)):
        if p < lim:
            return t
    return 1000


def round_px(p, market, up):
    if market == "KR":
        t = kr_tick(p)
        return float((math.ceil(p / t - 1e-9) if up else math.floor(p / t + 1e-9)) * t)
    c = p * 100
    return (math.ceil(c - 1e-9) if up else math.floor(c + 1e-9)) / 100.0


# ---------------------------------------------------------------- 지표
def atr_series(B, n):
    """Wilder ATR, B = [[d,o,h,l,c,v],...] → 같은 길이 리스트(앞부분 None)"""
    out = [None] * len(B)
    trs = []
    for i in range(1, len(B)):
        h, l, pc = B[i][2], B[i][3], B[i - 1][4]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
        if i == n:
            out[i] = sum(trs) / n
        elif i > n:
            out[i] = (out[i - 1] * (n - 1) + trs[-1]) / n
    return out


def sma(xs, n, i):
    return sum(xs[i - n + 1:i + 1]) / n if i >= n - 1 else None


# ---------------------------------------------------------------- AI 판단의 가격 수준
NUM = re.compile(r"(\$\s?)?([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(\.[0-9]+)?\s*(원|달러)?")
DOWN = re.compile(r"이탈|하회|하단|깨|붕괴|밑|아래|무너")
UP = re.compile(r"돌파|상회|상단|넘|위로|회복")


def levels(judge, market):
    txt = " ".join([judge.get("change_view") or ""] + list(judge.get("key_risks") or []))
    down, up = [], []
    for m in NUM.finditer(txt):
        dollar, unit = m.group(1), m.group(4)
        if market == "KR" and unit != "원":
            continue
        if market == "US" and not (dollar or unit == "달러"):
            continue
        v = float((m.group(2) + (m.group(3) or "")).replace(",", ""))
        ctx = txt[m.end(): m.end() + 14]
        if DOWN.search(ctx):
            down.append(v)
        elif UP.search(ctx):
            up.append(v)
    return sorted(set(down)), sorted(set(up))


# ---------------------------------------------------------------- 계획
def make_plan(B, market, judge):
    i = len(B) - 1
    entry = B[i][4]
    A = atr_series(B, V["atr_days"])
    atr = A[i]
    lo_ok, hi_ok = entry - V["stop_max_atr"] * atr, entry - V["stop_min_atr"] * atr
    down, up = levels(judge or {}, market)
    stop, rule = None, None
    for L in sorted((x for x in down if x < entry), reverse=True):
        cand = round_px(L - 0.1 * atr, market, up=False)
        if lo_ok <= cand <= hi_ok:
            stop, rule = cand, f"AI 판단의 하단 가격 {L:,.{0 if market == 'KR' else 2}f} 바로 아래"
            break
    if stop is None:
        swing = min(b[3] for b in B[i - V["swing_days"] + 1:i + 1])
        cand = round_px(swing - V["swing_buffer_atr"] * atr, market, up=False)
        if lo_ok <= cand <= hi_ok:
            stop, rule = cand, f"최근 {V['swing_days']}거래일 최저가({swing:,.{0 if market == 'KR' else 2}f})에서 {V['swing_buffer_atr']} ATR 아래"
    if stop is None:
        stop, rule = round_px(entry - V["atr_mult"] * atr, market, up=False), f"진입가 − {V['atr_mult']:g} ATR({V['atr_days']}일)"
    risk = entry - stop
    target = round_px(entry + V["target_r"] * risk, market, up=True)
    c = V["costs"][market]
    cost_frac = c["buy_commission"] + c["sell_commission"] + c["sell_tax"]
    return {"date": B[i][0], "entry": round(entry, 4), "stop": stop, "target": target, "stop_rule": rule,
            "atr": round(atr, 4), "atr_pct": round(atr / entry, 4), "risk": round(risk, 4), "risk_pct": round(risk / entry, 4),
            "r_target": round((target - entry) / risk, 3), "horizon_days": V["horizon_days"],
            "cost_frac": round(cost_frac, 5), "cost_R": round(entry * cost_frac / risk, 3), "cost_note": c["note"],
            "ai_levels": {"down": down, "up": up},
            "resistance": [x for x in up if entry < x < target]}


# ---------------------------------------------------------------- 한 번 걷기
def walk(bars_iter, entry, stop, target):
    """bars_iter: (o,h,l,c) 실제 가격. 반환 (결과, 나간 가격, 걸린 날)"""
    p, k = entry, 0
    for k, (o, h, l, c) in enumerate(bars_iter, 1):
        if o <= stop:
            return "stop", o, k
        if l <= stop:
            return "stop", stop, k
        if h >= target:
            return "target", target, k
        p = c
    return "neither", p, k


def pct(a, q):
    return a[min(len(a) - 1, int(q * len(a)))]


def simulate(B, plan, detrend=True):
    """detrend=True(기본): 하루 평균 로그수익률만큼 모든 비율을 나눠 평균 추세를 0으로 만든 뒤 다시 뽑는다."""
    lb = B[-(V["lookback_days"] + 1):]
    pool = [(lb[i][1] / lb[i - 1][4], lb[i][2] / lb[i - 1][4], lb[i][3] / lb[i - 1][4], lb[i][4] / lb[i - 1][4]) for i in range(1, len(lb))]
    drift_raw = math.expm1(statistics.mean(math.log(x[3]) for x in pool) * 252)
    if detrend:
        g = math.exp(statistics.mean(math.log(x[3]) for x in pool))
        pool = [(o / g, h / g, l / g, c / g) for o, h, l, c in pool]
    H, blk = V["horizon_days"], V["block"]
    rng = random.Random(V["seed"])
    e, s, t, risk = plan["entry"], plan["stop"], plan["target"], plan["entry"] - plan["stop"]
    outs, finals, Rs, days = [], [], [], []
    paths = []
    for n in range(V["replays"]):
        rat = []
        while len(rat) < H:
            j = rng.randrange(0, len(pool) - blk + 1)
            rat.extend(pool[j:j + blk])
        rat = rat[:H]
        p, bars, path = e, [], [e]
        for o, h, l, c in rat:
            bars.append((p * o, p * h, p * l, p * c))
            p = p * c
            path.append(p)
        oc, px, k = walk(bars, e, s, t)
        outs.append(oc); finals.append(path[-1]); days.append(k)
        Rs.append((px - e) / risk)
        if n < 2000:
            paths.append(path)
    cnt = {x: outs.count(x) for x in ("target", "stop", "neither")}
    N = V["replays"]
    srt = sorted(finals)
    bands = []
    for d in range(H + 1):
        col = sorted(pp[d] for pp in paths)
        bands.append([round(pct(col, q), 4) for q in (0.05, 0.25, 0.5, 0.75, 0.95)])
    hit = [k for o, k in zip(outs, days) if o != "neither"]
    return {"replays": N, "seed": V["seed"], "block": V["block"], "pool_days": len(pool), "drift_ann": round(drift_raw, 4),
            "detrended": detrend, "kind": "추세 제거(기본)" if detrend else "과거 추세 포함(참고)",
            "p_target": round(cnt["target"] / N, 4), "p_stop": round(cnt["stop"] / N, 4), "p_neither": round(cnt["neither"] / N, 4),
            "p_green": round(sum(1 for o, R in zip(outs, Rs) if R > 0) / N, 4),
            "avg_R": round(statistics.mean(Rs), 3), "avg_R_net": round(statistics.mean(Rs) - plan["cost_R"], 3),
            "median_final": round(pct(srt, 0.5), 4), "p5_final": round(pct(srt, 0.05), 4), "p95_final": round(pct(srt, 0.95), 4),
            "avg_days_to_hit": round(statistics.mean(hit), 1) if hit else None, "bands": bands}


# ---------------------------------------------------------------- 과거 다시 돌리기
def history(B, plan):
    H = V["horizon_days"]
    A = atr_series(B, V["atr_days"])
    C = [b[4] for b in B]
    i_now = len(B) - 1
    state = lambda i: (C[i] > sma(C, 50, i), sma(C, 50, i) > sma(C, 200, i)) if i >= 199 else None  # noqa: E731
    now_state = state(i_now)
    res = {"all": [], "similar": []}
    start = max(V["atr_days"], V["swing_days"]) + 1
    for i in range(start, len(B) - H):
        if A[i] is None:
            continue
        e = C[i]
        lo_ok, hi_ok = e - V["stop_max_atr"] * A[i], e - V["stop_min_atr"] * A[i]
        sw = min(b[3] for b in B[i - V["swing_days"] + 1:i + 1]) - V["swing_buffer_atr"] * A[i]
        s = sw if lo_ok <= sw <= hi_ok else e - V["atr_mult"] * A[i]
        s = round_px(s, "KR" if plan["market"] == "KR" else "US", up=False)
        risk = e - s
        if risk <= 0:
            continue
        t = round_px(e + V["target_r"] * risk, "KR" if plan["market"] == "KR" else "US", up=True)
        oc, px, k = walk([(b[1], b[2], b[3], b[4]) for b in B[i + 1:i + 1 + H]], e, s, t)
        R = (px - e) / risk - e * plan["cost_frac"] / risk
        row = (oc, R)
        res["all"].append(row)
        if now_state is not None and state(i) == now_state:
            res["similar"].append(row)

    def summ(rows):
        if not rows:
            return None
        tg, st = sum(1 for o, _ in rows if o == "target"), sum(1 for o, _ in rows if o == "stop")
        return {"n": len(rows), "target": tg, "stop": st, "neither": len(rows) - tg - st,
                "target_share": round(tg / (tg + st), 3) if tg + st else None,
                "avg_R_net": round(statistics.mean(R for _, R in rows), 3)}
    lab = None
    if now_state is not None:
        lab = ("주가가 50일선 " + ("위" if now_state[0] else "아래") + ", 50일선이 200일선 " + ("위" if now_state[1] else "아래"))
    return {"all": summ(res["all"]), "similar": summ(res["similar"]), "similar_rule": lab,
            "note": "과거 날마다 같은 규칙으로 들어갔다고 보고 센 것. 기간이 서로 겹쳐 독립된 표본은 아니다."}


# ---------------------------------------------------------------- 판정·수량
def verdict(mc, plan, hist):
    pt, ps = mc["p_target"], mc["p_stop"]
    even = 1 / (1 + plan["r_target"])
    share = pt / (pt + ps) if pt + ps else None
    gap = (share - even) if share is not None else 0.0
    e, strong = V.get("verdict_edge_r", 0.10), V.get("verdict_edge_strong_r", 0.25)
    avg = mc["avg_R_net"]
    if avg >= e:
        v, lvl = "유리", ("강하게" if avg >= strong else "약간")
    elif avg <= -e:
        v, lvl = "불리", ("강하게" if avg <= -strong else "약간")
    else:
        v, lvl = "동전 던지기", None
    line = (f"[20거래일 시나리오 · 예측 아님] 20거래일 안에 목표가 먼저 {pt*100:.1f}%, 손절가 먼저 {ps*100:.1f}%, 둘 다 안 닿음 {mc['p_neither']*100:.1f}%. "
            f"{plan['r_target']:g}R 목표라 닿은 경우 중 {even*100:.0f}% 이상이 목표 먼저여야 본전인데 "
            + (f"{share*100:.0f}%였다." if share is not None else "어느 쪽에도 닿지 않았다.")
            + f" 비용을 뺀 평균 {avg:+.2f}R.")
    notes = []
    if mc["p_neither"] > 0.4:
        notes.append(f"모의 실험의 {mc['p_neither']*100:.0f}%가 20일 안에 손절·목표 어디에도 닿지 않아, 20일째 가격이 결과를 정한다.")
    if mc.get("detrended") and abs(mc.get("drift_ann", 0)) > 0.15:
        notes.append(f"지난 2년 평균 추세(연 {mc['drift_ann']*100:+.0f}%)는 빼고 계산했다. 추세가 그대로 이어진다고 보면 '참고' 값처럼 달라진다.")
    sim = (hist or {}).get("similar") or (hist or {}).get("all")
    if sim and sim.get("avg_R_net") is not None:
        if v == "유리" and sim["avg_R_net"] < 0:
            notes.append(f"다만 과거 비슷한 날 같은 규칙의 평균은 {sim['avg_R_net']:+.2f}R로 반대였다.")
        if v == "불리" and sim["avg_R_net"] > 0:
            notes.append(f"다만 과거 비슷한 날 같은 규칙의 평균은 {sim['avg_R_net']:+.2f}R로 반대였다.")
    if plan["resistance"]:
        notes.append("AI 판단이 말한 상단 가격 " + ", ".join(f"{x:,g}" for x in plan["resistance"]) + "이 목표가보다 아래에 있어 그 부근에서 막힐 수 있다.")
    return {"verdict": v, "strength": lvl, "share": None if share is None else round(share, 4), "break_even": round(even, 4),
            "gap": round(gap, 4), "line": line, "notes": notes}


def agree(rating, v):
    if rating in POS:
        return {"유리": "AI 의견(긍정)과 숫자 검증이 같은 방향입니다.",
                "동전 던지기": "AI는 긍정이지만, 과거 움직임으로 보면 손익 확률이 팽팽합니다.",
                "불리": "AI는 긍정이지만 숫자 검증은 불리합니다. 근거를 다시 확인하세요."}[v]
    if rating in NEG:
        return {"유리": "AI는 부정이지만 과거 움직임 기준으로는 매수가 유리하게 나옵니다. 의견이 엇갈립니다.",
                "동전 던지기": "AI는 부정이고, 숫자 검증은 팽팽합니다.",
                "불리": "AI 의견(부정)과 숫자 검증이 같은 방향입니다."}[v]
    return {"유리": "AI는 보유(중립)지만 숫자 검증은 매수 쪽이 유리하게 나옵니다.",
            "동전 던지기": "AI 보유 의견과 숫자 검증 모두 팽팽합니다.",
            "불리": "AI는 보유지만 숫자 검증으로는 새로 사기 불리합니다."}.get(v, "")


def sizing(plan, market, fx):
    rate = 1.0 if market == "KR" else (fx or 1400.0)
    acct, max_loss = V["account_krw"], V["account_krw"] * V["max_loss_pct"]
    per_share = (plan["risk"] + plan["entry"] * plan["cost_frac"]) * rate
    by_loss = math.floor(max_loss / per_share) if per_share > 0 else 0
    by_cap = math.floor(acct * V["max_position_pct"] / (plan["entry"] * rate))
    q = max(0, min(by_loss, by_cap))
    return {"account_krw": acct, "max_loss_krw": round(max_loss), "fx": None if market == "KR" else rate,
            "shares": q, "amount_krw": round(q * plan["entry"] * rate), "loss_at_stop_krw": round(q * per_share),
            "limited_by": "최대 손실" if by_loss <= by_cap else f"한 종목 비중 {V['max_position_pct']*100:.0f}%",
            "note": "손절 폭이 커서 1주도 살 수 없음" if q == 0 else ""}


# ---------------------------------------------------------------- 실행
def verify_stock(s, judge, fx):
    B = s.get("ohlc") or []
    if len(B) < 260:
        return {"error": f"일봉이 부족함({len(B)}일)"}
    plan = make_plan(B, s["market"], judge)
    plan["market"] = s["market"]
    mc = simulate(B, plan, detrend=True)
    mc_trend = simulate(B, plan, detrend=False)
    mc_trend.pop("bands", None)
    hist = history(B, plan)
    vd = verdict(mc, plan, hist)
    vt = verdict(mc_trend, plan, None)
    rating = (judge or {}).get("rating")
    return {"plan": plan, "mc": mc, "history": hist, **vd, "agree": agree(rating, vd["verdict"]) if rating else "",
            "trend_ref": {"mc": mc_trend, "verdict": vt["verdict"], "strength": vt["strength"],
                          "line": "참고: 지난 2년 추세가 그대로 이어진다고 보면 " + vt["verdict"] + (f"({vt['strength']})" if vt["strength"] else "")
                          + f" · 목표 먼저 {mc_trend['p_target']*100:.0f}% / 손절 먼저 {mc_trend['p_stop']*100:.0f}% · 평균 {mc_trend['avg_R_net']:+.2f}R"},
            "scenario_label": "20거래일 매수 시나리오(과거 움직임으로 만든 모의 실험, 예측 아님)",
            "rating": rating, "size": sizing(plan, s["market"], fx),
            "method": "day-trader-skill(MIT) 방법을 일봉 20거래일 스윙에 맞게 옮김. 매수만 검증."}


def only_set():
    """--only TICKER[,TICKER] : 그 종목만 처리(내 관심 종목을 바로 분석할 때)."""
    import sys as _s
    if "--only" not in _s.argv:
        return None
    i = _s.argv.index("--only")
    raw = _s.argv[i + 1] if i + 1 < len(_s.argv) else ""
    return {t.strip() for t in raw.split(",") if t.strip()}


def from_archive():
    """--from-archive : AI를 다시 돌리지 않고, 가장 최근 주 보관 파일(archive/)의 종목을 data/ohlc 일봉으로 다시 검증해
    그 보관 파일의 verify 값만 바꾼다(검증 방식이 바뀌었을 때 이번 주 결과에 바로 적용)."""
    files = sorted((ROOT / "archive").glob("*.json"))
    if not files:
        print("보관 파일 없음"); return
    f = files[-1]
    W = json.loads(f.read_text(encoding="utf-8"))
    fx = next((m["last"] for m in W.get("macro", []) if m["sym"] == "KRW=X"), None)
    from collections import Counter
    before, after = Counter(), Counter()
    for s in W["stocks"]:
        before[(s.get("verify") or {}).get("verdict", "없음")] += 1
        if s.get("failed"):
            s.pop("verify", None); after["판정 실패"] += 1; continue
        of = ROOT / "data" / "ohlc" / (safe_name(s["ticker"]) + ".json")
        if not of.exists():
            after["일봉 없음"] += 1; continue
        judge = ((s.get("reports") or {}).get("judge")) or {}
        try:
            r = verify_stock({**s, "ohlc": json.loads(of.read_text(encoding="utf-8"))}, judge, fx)
        except Exception as e:  # noqa: BLE001
            r = {"error": str(e)}
        if r.get("error"):
            s.pop("verify", None); after["검증 실패"] += 1
        else:
            s["verify"] = r; after[r["verdict"]] += 1
        print(f"  {s['name'][:18]:18} {(r.get('verdict') or r.get('error'))} {(r.get('strength') or '')}  | {(r.get('trend_ref') or {}).get('verdict', '')}")
    f.write_text(json.dumps(W, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"→ {f.name} 다시 검증. 이전 {dict(before)} → 지금 {dict(after)}")


def main():
    if "--from-archive" in sys.argv:
        return from_archive()
    D = json.loads((ROOT / "data" / "input.json").read_text(encoding="utf-8"))
    stocks = D["stocks"]
    only = only_set()
    if only is not None:
        stocks = [s for s in stocks if s["ticker"] in only or s["code"] in only]
    if "--limit" in sys.argv:
        stocks = stocks[: int(sys.argv[sys.argv.index("--limit") + 1])]
    fx = next((m["last"] for m in D.get("macro", []) if m["sym"] == "KRW=X"), None)
    rdir = ROOT / "data" / "reports" / D["date"]
    out = ROOT / "data" / "verify" / D["date"]
    out.mkdir(parents=True, exist_ok=True)
    for s in stocks:
        rf = rdir / (safe_name(s["ticker"]) + ".json")
        judge = (json.loads(rf.read_text(encoding="utf-8")).get("judge") if rf.exists() else None) or {}
        if judge.get("error"):
            judge = {}
        try:
            r = verify_stock(s, judge, fx)
        except Exception as e:  # noqa: BLE001
            r = {"error": str(e)}
        (out / (safe_name(s["ticker"]) + ".json")).write_text(json.dumps(r, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(f"  {s['name'][:18]:18} {r.get('verdict', r.get('error'))} {(r.get('strength') or '')} "
              f"목표 {r.get('mc', {}).get('p_target', 0)*100:.1f}% 손절 {r.get('mc', {}).get('p_stop', 0)*100:.1f}% "
              f"평균 {r.get('mc', {}).get('avg_R_net', 0):+.2f}R  ({(r.get('plan') or {}).get('stop_rule', '')})")
    print("→", out)


if __name__ == "__main__":
    main()
