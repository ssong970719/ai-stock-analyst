"""1단계: 분석 자료 모으기 → data/input.json

- 후보: 기존 주식 스크리너가 공개한 latest.json 에서 시장마다 '종합' 상위와 '차트 종합' 상위
- 종목 자료: 스크리너의 재무 지표·선정 이유, 야후 일봉 2년(수익률·변동성·이동평균·RSI·베타), 구글 뉴스 제목
- 매크로: 주요 지수·금리·환율·원자재, 2027 분야 전망(삼정KPMG)
- 성적표용: 지난 주들에 의견을 낸 종목의 현재가
"""
import json
import math
import os
import re
import sys
import time
import urllib.parse
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
KST = timezone(timedelta(hours=9))
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}
S = requests.Session()
S.headers.update(UA)


def get(url, **kw):
    last = None
    for wait in (0, 2, 5):
        time.sleep(wait)
        try:
            r = S.get(url, timeout=25, **kw)
            if r.status_code == 200:
                return r
            last = f"HTTP {r.status_code}"
        except Exception as e:  # noqa: BLE001
            last = str(e)
    raise RuntimeError(f"{url[:80]} 실패: {last}")


# ---------------------------------------------------------------- 후보
def load_screener():
    local = os.environ.get("SCREENER_JSON")
    if local:
        return json.loads(Path(local).read_text(encoding="utf-8"))
    return get(CFG["source"]).json()


def candidates(j, with_pool=False):
    pool = {}

    def add(p, mk, label):
        t = p["ticker"]
        c = pool.setdefault(t, {"ticker": t, "code": p["code"], "name": p["name"], "market": mk, "currency": p["currency"],
                                "price": p["price"], "sector": p.get("sector"), "picked_by": [], "screen_reasons": {},
                                "m": None, "outlook": p.get("outlook"), "target": None, "fair": None})
        if label not in c["picked_by"]:
            c["picked_by"].append(label)
            c["screen_reasons"][label] = p.get("reasons", [])
        if p.get("m"):
            c["m"] = p["m"]
        if p.get("target"):
            c["target"] = p["target"]
        ch = p.get("chart") or {}
        if isinstance(ch, dict) and isinstance(ch.get("fair"), (int, float)):
            c["fair"] = ch["fair"]
        if not c["sector"] and p.get("sector"):
            c["sector"] = p["sector"]

    chosen = []
    for mk in CFG["markets"]:
        sel = [p["ticker"] for p in j["composite"]["picks"].get(mk, [])[:CFG["pick"]["composite"]]]
        sel += [p["ticker"] for p in (j.get("chart", {}).get("composite") or {}).get("picks", {}).get(mk, [])[:CFG["pick"]["chart_composite"]]]
        for t in sel:
            if t not in chosen:
                chosen.append(t)
        for p in j["composite"]["picks"].get(mk, []):
            add(p, mk, "종합")
        for k, M in j["methods"].items():
            for p in M["picks"].get(mk, []):
                add(p, mk, M["name"])
        ch = j.get("chart", {})
        if ch.get("composite"):
            for p in ch["composite"]["picks"].get(mk, []):
                add(p, mk, ch["composite"]["name"])
        for k, M in ch.get("methods", {}).items():
            for p in M["picks"].get(mk, []):
                add(p, mk, M["name"])
    for t in chosen:
        pool[t]["source"] = ["screener"]
    out = [pool[t] for t in chosen]
    return (out, pool) if with_pool else out


def load_watchlist():
    p = ROOT / "watchlist.json"
    if not p.exists():
        return []
    try:
        wl = json.loads(p.read_text(encoding="utf-8"))
        return [w for w in wl if isinstance(w, dict) and w.get("ticker") and w.get("market") in CFG["markets"]]
    except Exception as e:  # noqa: BLE001
        print("  ! watchlist.json 읽기 실패", e, file=sys.stderr)
        return []


def add_mine(cands, pool, wl):
    """내 관심 종목을 후보에 더한다. 스크리너 후보와 겹치면 source 에 'mine' 만 붙인다."""
    by = {c["ticker"]: c for c in cands}
    for w in wl:
        t = w["ticker"]
        if t in by:
            if "mine" not in by[t]["source"]:
                by[t]["source"].append("mine")
            by[t]["added"] = w.get("added")
            continue
        base = pool.get(t)
        c = dict(base) if base else {"ticker": t, "code": w.get("code") or t.split(".")[0], "name": w.get("name") or t, "market": w["market"],
                                     "currency": "KRW" if w["market"] == "KR" else "USD", "price": None, "sector": None,
                                     "picked_by": [], "screen_reasons": {}, "m": None, "outlook": None, "target": None, "fair": None}
        c["source"] = ["mine"]
        c["added"] = w.get("added")
        cands.append(c)
        by[t] = c
    return cands


def only_set():
    """--only TICKER[,TICKER] : 그 종목만 처리(내 관심 종목을 바로 분석할 때)."""
    import sys as _s
    if "--only" not in _s.argv:
        return None
    i = _s.argv.index("--only")
    raw = _s.argv[i + 1] if i + 1 < len(_s.argv) else ""
    return {t.strip() for t in raw.split(",") if t.strip()}


# ---------------------------------------------------------------- 주가
def history(sym, rng="2y"):
    r = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?range={rng}&interval=1d&includeAdjustedClose=true")
    res = r.json()["chart"]["result"][0]
    ts = res.get("timestamp") or []
    q = res["indicators"]["quote"][0]
    adj = (res["indicators"].get("adjclose") or [{}])[0].get("adjclose") or q["close"]
    rows = []
    for i, t in enumerate(ts):
        c, a, v = q["close"][i], adj[i], q["volume"][i]
        if c is None or a is None:
            continue
        rows.append((datetime.fromtimestamp(t, KST).strftime("%Y-%m-%d"), float(c), float(a), float(v or 0), q["high"][i], q["low"][i], q["open"][i]))
    return rows


def ohlc(rows):
    """수정주가 기준 일봉 [날짜, 시가, 고가, 저가, 종가, 거래량] (배당·분할 반영 비율을 시가·고가·저가에도 적용)"""
    out = []
    for d, c, a, v, h, l, o in rows:
        if not c or h is None or l is None or o is None:
            continue
        f = a / c
        r4 = lambda x: round(x * f, 4)  # noqa: E731
        out.append([d, r4(o), r4(max(h, o, c)), r4(min(l, o, c)), round(a, 4), int(v)])
    return out


def pct(a, b):
    return None if not a or not b else round(a / b - 1, 4)


def rsi(cl, n=14):
    if len(cl) <= n:
        return None
    g = l = 0.0
    for i in range(1, n + 1):
        d = cl[i] - cl[i - 1]
        g += max(d, 0); l += max(-d, 0)
    g /= n; l /= n
    for i in range(n + 1, len(cl)):
        d = cl[i] - cl[i - 1]
        g = (g * (n - 1) + max(d, 0)) / n
        l = (l * (n - 1) + max(-d, 0)) / n
    return round(100 - 100 / (1 + g / l), 1) if l else 100.0


def stats(rows, bench=None):
    if len(rows) < 60:
        return None
    a = [r[2] for r in rows]
    c = [r[1] for r in rows]
    v = [r[3] for r in rows]
    last = a[-1]
    y = a[-252:]
    rets = [y[i] / y[i - 1] - 1 for i in range(1, len(y))]
    mu = sum(rets) / len(rets)
    vol = math.sqrt(sum((x - mu) ** 2 for x in rets) / (len(rets) - 1)) * math.sqrt(252)
    peak, mdd = y[0], 0.0
    for x in y:
        peak = max(peak, x); mdd = min(mdd, x / peak - 1)
    ma = lambda n: sum(a[-n:]) / n if len(a) >= n else None  # noqa: E731
    hi, lo = max(y), min(y)
    out = {
        "date": rows[-1][0], "close": round(c[-1], 4),
        "ret_1m": pct(last, a[-22] if len(a) > 22 else None), "ret_3m": pct(last, a[-64] if len(a) > 64 else None),
        "ret_6m": pct(last, a[-127] if len(a) > 127 else None), "ret_1y": pct(last, a[-253] if len(a) > 253 else a[0]),
        "vol_1y": round(vol, 4), "mdd_1y": round(mdd, 4),
        "from_52w_high": pct(last, hi), "from_52w_low": pct(last, lo),
        "vs_ma20": pct(last, ma(20)), "vs_ma50": pct(last, ma(50)), "vs_ma200": pct(last, ma(200)),
        "ma50_over_ma200": (ma(50) > ma(200)) if ma(200) else None,
        "rsi14": rsi(a[-120:]),
        "vol20_vs_vol120": round((sum(v[-20:]) / 20) / (sum(v[-120:]) / 120), 2) if len(v) >= 120 and sum(v[-120:]) else None,
    }
    if bench:
        bm = {r[0]: r[2] for r in bench}
        pairs = [(r[0], r[2]) for r in rows[-253:] if r[0] in bm]
        if len(pairs) > 120:
            sr = [pairs[i][1] / pairs[i - 1][1] - 1 for i in range(1, len(pairs))]
            br = [bm[pairs[i][0]] / bm[pairs[i - 1][0]] - 1 for i in range(1, len(pairs))]
            ms, mb = sum(sr) / len(sr), sum(br) / len(br)
            cov = sum((x - ms) * (y_ - mb) for x, y_ in zip(sr, br)) / (len(sr) - 1)
            var = sum((y_ - mb) ** 2 for y_ in br) / (len(br) - 1)
            out["beta_1y"] = round(cov / var, 2) if var else None
            corr_d = math.sqrt(var * sum((x - ms) ** 2 for x in sr) / (len(sr) - 1))
            out["corr_1y"] = round(cov / corr_d, 2) if corr_d else None
        bl = [r[2] for r in bench]
        out["bench_ret_3m"] = pct(bl[-1], bl[-64]) if len(bl) > 64 else None
        out["bench_ret_1y"] = pct(bl[-1], bl[-253]) if len(bl) > 253 else None
    # 주간 종가(그림용)
    wk, seen = [], set()
    for r in rows:
        k = datetime.strptime(r[0], "%Y-%m-%d").isocalendar()[:2]
        if k in seen:
            wk[-1] = [r[0], round(r[1], 4)]
        else:
            seen.add(k); wk.append([r[0], round(r[1], 4)])
    out["weekly"] = wk[-104:]
    return out


# ---------------------------------------------------------------- 재무 요약
CRUMB = {}


def crumb():
    if "v" not in CRUMB:
        try:
            S.get("https://fc.yahoo.com", timeout=20)
        except Exception:  # noqa: BLE001
            pass
        CRUMB["v"] = S.get("https://query1.finance.yahoo.com/v1/test/getcrumb", timeout=20).text.strip()
    return CRUMB["v"]


def raw(d, k):
    v = (d or {}).get(k)
    return v.get("raw") if isinstance(v, dict) else v


def fundamentals(c):
    out = {}
    try:
        r = get(f"https://query2.finance.yahoo.com/v10/finance/quoteSummary/{urllib.parse.quote(c['ticker'])}",
                params={"modules": "financialData,defaultKeyStatistics,summaryDetail,assetProfile,calendarEvents", "crumb": crumb()})
        q = r.json()["quoteSummary"]["result"][0]
        fd, ks, sd, ap = q.get("financialData", {}), q.get("defaultKeyStatistics", {}), q.get("summaryDetail", {}), q.get("assetProfile", {})
        keys = {"revenueGrowth": fd, "earningsGrowth": fd, "grossMargins": fd, "operatingMargins": fd, "profitMargins": fd,
                "returnOnEquity": fd, "returnOnAssets": fd, "debtToEquity": fd, "currentRatio": fd, "freeCashflow": fd, "totalCash": fd, "totalDebt": fd,
                "totalRevenue": fd, "targetMeanPrice": fd, "targetHighPrice": fd, "targetLowPrice": fd, "numberOfAnalystOpinions": fd, "recommendationKey": fd,
                "trailingPE": sd, "forwardPE": sd, "priceToBook": ks, "enterpriseToEbitda": ks, "pegRatio": ks, "marketCap": sd,
                "dividendYield": sd, "payoutRatio": sd, "heldPercentInsiders": ks, "heldPercentInstitutions": ks, "shortPercentOfFloat": ks}
        out = {k: raw(d, k) for k, d in keys.items() if raw(d, k) is not None}
        if fd.get("financialCurrency"):
            out["financialCurrency"] = fd["financialCurrency"]
        out["industry"] = ap.get("industry")
        out["business"] = (ap.get("longBusinessSummary") or "")[:700]
        ed = (q.get("calendarEvents", {}).get("earnings") or {}).get("earningsDate") or []
        if ed:
            out["next_earnings"] = datetime.fromtimestamp(raw({"x": ed[0]}, "x"), KST).strftime("%Y-%m-%d")
    except Exception as e:  # noqa: BLE001
        print("  ! 재무 요약 실패", c["ticker"], e, file=sys.stderr)
    if c["market"] == "KR":
        try:
            j = get(f"https://m.stock.naver.com/api/stock/{c['code']}/integration").json()
            if not out.get("business") and j.get("description"):
                out["business"] = re.sub(r"\s+", " ", str(j["description"]))[:700]
            out["naver"] = {x["key"]: x["value"] for x in j.get("totalInfos", []) if x.get("key") not in ("전일", "시가", "고가", "저가", "거래량", "대금")}
            ci = j.get("consensusInfo") or {}
            if ci:
                out["naver_consensus"] = {k: ci.get(k) for k in ("priceTargetMean", "recommMean", "createDate") if ci.get(k)}
        except Exception as e:  # noqa: BLE001
            print("  ! 네이버 지표 실패", c["code"], e, file=sys.stderr)
    return out


# ---------------------------------------------------------------- 뉴스
def clean_name(n):
    n = re.sub(r"\b(Common Stock|Ordinary Shares|Class [A-C]|Inc\.?|Corp\.?|Corporation|Holdings?|plc|N\.V\.|Ltd\.?|Co\.?|Company|Group)\b", "", n, flags=re.I)
    return re.sub(r"[\s,.]+$", "", re.sub(r"\s+", " ", n)).strip(" ,.") or n


def news(c):
    days = CFG["news_days"]
    if c["market"] == "KR":
        q, loc = f'"{c["name"]}" when:{days}d', "hl=ko&gl=KR&ceid=KR:ko"
    else:
        q, loc = f'"{clean_name(c["name"])}" stock when:{days}d', "hl=en-US&gl=US&ceid=US:en"
    try:
        r = get(f"https://news.google.com/rss/search?q={urllib.parse.quote(q)}&{loc}")
        root = ET.fromstring(r.content)
    except Exception as e:  # noqa: BLE001
        print("  ! 뉴스 실패", c["name"], e, file=sys.stderr)
        return []
    out, seen = [], set()
    for it in root.iter("item"):
        t = (it.findtext("title") or "").strip()
        src = (it.findtext("source") or "").strip()
        if src and t.endswith(" - " + src):
            t = t[: -len(src) - 3]
        key = re.sub(r"\W", "", t)[:40]
        if not t or key in seen:
            continue
        seen.add(key)
        try:
            d = parsedate_to_datetime(it.findtext("pubDate")).astimezone(KST).strftime("%Y-%m-%d")
        except Exception:  # noqa: BLE001
            d = ""
        out.append({"title": t, "source": src, "date": d, "link": it.findtext("link")})
    out.sort(key=lambda x: x["date"], reverse=True)
    from news_filter import filter_news   # '원풍' 검색에 걸린 '원풍물산' 기사 같은 다른 회사 기사 빼기
    kept = filter_news({**c, "clean_name": clean_name(c["name"])}, out)
    if len(kept) < len(out):
        print(f"  · 뉴스 {c['name']}: 다른 회사로 보이는 {len(out) - len(kept)}건 뺌")
    return kept[: CFG["news_max"]]


# ---------------------------------------------------------------- 분야 전망
def outlook_for(c, OUT, KRI):
    if c["market"] == "KR":
        ind = KRI.get(c["code"])
        hit = [s for s in OUT["sectors"] if ind and ind in s["kr"]]
        return ind, hit
    return None, []


def main():
    j = load_screener()
    cands, pool = candidates(j, with_pool=True)
    wl = load_watchlist()
    cands = add_mine(cands, pool, wl)
    only = only_set()
    if only is not None:
        cands = [c for c in cands if c["ticker"] in only or c["code"] in only]
        if not cands:
            sys.exit(f"--only {sorted(only)} 에 해당하는 종목이 스크리너 후보·watchlist.json 에 없습니다.")
    print("후보", len(cands), "종목:", ", ".join(c["name"] for c in cands), f"(내 관심 종목 {len(wl)}개 포함)")
    OUT = json.loads((ROOT / "outlook_2027.json").read_text(encoding="utf-8"))
    kip = ROOT / "data" / "kr_industry.json"
    KRI = json.loads(kip.read_text(encoding="utf-8"))["codes"] if kip.exists() else {}

    bench = {}
    for mk, mc in CFG["markets"].items():
        try:
            bench[mk] = history(mc["bench"])
        except Exception as e:  # noqa: BLE001
            print("  ! 기준지수 실패", mc["bench"], e, file=sys.stderr)
            bench[mk] = None

    def one(c):
        try:
            rows = history(c["ticker"])
            c["px"] = stats(rows, bench.get(c["market"]))
            c["ohlc"] = ohlc(rows)
            if c.get("price") is None and c["px"]:
                c["price"] = c["px"]["close"]
        except Exception as e:  # noqa: BLE001
            print("  ! 주가 실패", c["ticker"], e, file=sys.stderr)
            c["px"] = None
        c["news"] = news(c)
        c["fund"] = fundamentals(c)
        c["industry"], c["sector_outlook"] = outlook_for(c, OUT, KRI)
        return c

    with ThreadPoolExecutor(4) as ex:
        cands = list(ex.map(one, cands))

    macro = []
    for sym, name in CFG["macro"]:
        try:
            rows = history(sym, "1y")
            a = [r[1] for r in rows]
            macro.append({"sym": sym, "name": name, "date": rows[-1][0], "last": round(a[-1], 4),
                          "chg_1w": pct(a[-1], a[-6]), "chg_1m": pct(a[-1], a[-22]), "chg_3m": pct(a[-1], a[-64]), "chg_1y": pct(a[-1], a[0])})
        except Exception as e:  # noqa: BLE001
            print("  ! 매크로 실패", sym, e, file=sys.stderr)

    # 성적표: 지난 의견 종목들의 현재가
    track = {}
    arch = sorted((ROOT / "archive").glob("*.json"))[-CFG["track_weeks"]:] if (ROOT / "archive").exists() else []
    syms = set()
    for f in arch:
        for s in json.loads(f.read_text(encoding="utf-8")).get("stocks", []):
            syms.add(s["ticker"])
    syms |= {mc["bench"] for mc in CFG["markets"].values()}
    for sym in sorted(syms):
        try:
            rows = history(sym, "1mo")
            track[sym] = {"date": rows[-1][0], "close": round(rows[-1][1], 4)}
        except Exception as e:  # noqa: BLE001
            print("  ! 성적표 가격 실패", sym, e, file=sys.stderr)

    now = datetime.now(KST)
    iso = now.isocalendar()
    data = {"generated": now.strftime("%Y-%m-%dT%H:%M+09:00"), "date": now.strftime("%Y-%m-%d"),
            "week": f"{iso[0]}년 {iso[1]}주차", "screener_updated": j.get("updated"),
            "medians": {mk: j["markets"][mk].get("medians", {}) for mk in CFG["markets"]},
            "macro": macro, "outlook": {"report": OUT["report"], "macro": OUT["macro"]},
            "bench": {mk: (stats(b) if b else None) for mk, b in bench.items()},
            "track": track, "stocks": cands, "only": sorted(c["ticker"] for c in cands) if only is not None else None}
    for b in data["bench"].values():
        if b:
            b.pop("weekly", None)
    (ROOT / "data").mkdir(exist_ok=True)
    (ROOT / "data" / "input.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print("→ data/input.json", len(cands), "종목, 매크로", len(macro), "개, 성적표 가격", len(track), "개")


if __name__ == "__main__":
    main()
