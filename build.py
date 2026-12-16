"""3단계: 웹페이지 만들기 → public/

- data/input.json + data/reports/<날짜>/*.json → archive/<날짜>.json (주마다 보관, 저장소에 커밋)
- public/data/latest.json : 이번 주 (지난주 의견 대비 변화 포함)
- public/data/archive/<날짜>.json : 지난 주들
- public/data/history.json : 주 목록 + 성적표(의견을 낸 뒤 실제 수익률 vs 기준지수)
"""
import json
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
ARCH = ROOT / "archive"
PUB = ROOT / "public"
RATINGS = ["Buy", "Overweight", "Hold", "Underweight", "Sell"]


def load(p):
    return json.loads(p.read_text(encoding="utf-8"))


def make_week():
    D = load(ROOT / "data" / "input.json")
    rdir = ROOT / "data" / "reports" / D["date"]
    vdir = ROOT / "data" / "verify" / D["date"]
    odir = ROOT / "data" / "ohlc"
    if odir.exists():
        shutil.rmtree(odir)
    odir.mkdir(parents=True)
    stocks = []
    for s in D["stocks"]:
        f = rdir / (re.sub(r"[^\w.-]", "_", s["ticker"]) + ".json")
        if not f.exists():
            continue
        r = load(f)
        if (r.get("judge") or {}).get("error") or not (r.get("judge") or {}).get("rating"):
            continue
        r.pop("ticker", None)
        s = dict(s)
        s["reports"] = r
        name = re.sub(r"[^\w.-]", "_", s["ticker"])
        ohlc = s.pop("ohlc", None)
        if ohlc:
            (odir / f"{name}.json").write_text(json.dumps(ohlc[-400:], separators=(",", ":")), encoding="utf-8")
        vf = vdir / f"{name}.json"
        if vf.exists():
            v = load(vf)
            if not v.get("error"):
                s["verify"] = v
        stocks.append(s)
    if not stocks:
        return None
    W = {k: D[k] for k in ("generated", "date", "week", "screener_updated", "macro", "outlook", "bench")}
    W["horizon"] = CFG["horizon"]
    W["screener_site"] = CFG["screener_site"]
    W["bench_close"] = {mk: (b or {}).get("close") for mk, b in D["bench"].items()}
    W["bench_name"] = {mk: mc["bench_name"] for mk, mc in CFG["markets"].items()}
    W["stocks"] = stocks
    ARCH.mkdir(exist_ok=True)
    (ARCH / f"{D['date']}.json").write_text(json.dumps(W, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return D


def main():
    D = None
    if "--no-new" not in sys.argv:
        D = make_week()
        if D is None:
            print("이번 주 보고서 없음 — 지난 자료로만 만든다")
    files = sorted(ARCH.glob("*.json")) if ARCH.exists() else []
    if not files:
        print("보관된 주가 없음 — 첫 분석 전 안내 페이지만 만든다")
        if PUB.exists():
            shutil.rmtree(PUB)
        (PUB / "data").mkdir(parents=True)
        for f in (ROOT / "site").glob("*"):
            if f.is_file():
                shutil.copy(f, PUB / f.name)
        (PUB / "data" / "history.json").write_text(json.dumps({"weeks": [], "track": [], "track_summary": {}}), encoding="utf-8")
        (PUB / ".nojekyll").write_text("")
        return
    weeks = [load(f) for f in files]
    track_px = load(ROOT / "data" / "input.json").get("track", {}) if (ROOT / "data" / "input.json").exists() else {}

    # 지난주 대비 변화
    for i, W in enumerate(weeks):
        prev = {}
        for P in weeks[:i]:
            for s in P["stocks"]:
                prev[s["ticker"]] = {"date": P["date"], "rating": s["reports"]["judge"]["rating"]}
        last_date = weeks[i - 1]["date"] if i else None
        for s in W["stocks"]:
            p = prev.get(s["ticker"])
            s["prev"] = p
            s["is_new"] = not p or p["date"] != last_date

    # 성적표
    track = []
    cur = weeks[-1]["date"]
    for W in weeks[-CFG["track_weeks"]:]:
        if W["date"] == cur:
            continue
        for s in W["stocks"]:
            now = track_px.get(s["ticker"])
            then = (s.get("px") or {}).get("close") or s.get("price")
            if not now or not then:
                continue
            bsym = CFG["markets"][s["market"]]["bench"]
            bthen, bnow = W.get("bench_close", {}).get(s["market"]), (track_px.get(bsym) or {}).get("close")
            ret = now["close"] / then - 1
            bret = (bnow / bthen - 1) if bthen and bnow else None
            track.append({"date": W["date"], "ticker": s["ticker"], "name": s["name"], "market": s["market"],
                          "rating": s["reports"]["judge"]["rating"], "then": then, "now": now["close"], "now_date": now["date"],
                          "ret": round(ret, 4), "bench_ret": None if bret is None else round(bret, 4),
                          "excess": None if bret is None else round(ret - bret, 4)})
    summ = {}
    for r in RATINGS:
        xs = [t for t in track if t["rating"] == r and t["excess"] is not None]
        if xs:
            good = sum(1 for t in xs if (t["excess"] > 0) == (r in ("Buy", "Overweight")) ) if r != "Hold" else None
            summ[r] = {"n": len(xs), "avg_ret": round(sum(t["ret"] for t in xs) / len(xs), 4),
                       "avg_excess": round(sum(t["excess"] for t in xs) / len(xs), 4), "hit": good}
    hist = {"weeks": [{"date": W["date"], "week": W["week"], "n": len(W["stocks"]),
                       "dist": {r: sum(1 for s in W["stocks"] if s["reports"]["judge"]["rating"] == r) for r in RATINGS}} for W in weeks],
            "track": track, "track_summary": summ, "built": datetime.now().strftime("%Y-%m-%d %H:%M")}

    if PUB.exists():
        shutil.rmtree(PUB)
    (PUB / "data" / "archive").mkdir(parents=True)
    for f in (ROOT / "site").glob("*"):
        if f.is_file():
            shutil.copy(f, PUB / f.name)
    for W in weeks:
        (PUB / "data" / "archive" / f"{W['date']}.json").write_text(json.dumps(W, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    if (ROOT / "data" / "ohlc").exists():
        shutil.copytree(ROOT / "data" / "ohlc", PUB / "data" / "ohlc")
    (PUB / "data" / "latest.json").write_text(json.dumps(weeks[-1], ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (PUB / "data" / "history.json").write_text(json.dumps(hist, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (PUB / ".nojekyll").write_text("")
    print(f"→ public/ : {len(weeks)}주, 이번 주 {len(weeks[-1]['stocks'])}종목, 성적표 {len(track)}건")


if __name__ == "__main__":
    main()
