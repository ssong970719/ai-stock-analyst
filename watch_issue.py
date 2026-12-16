"""내 관심 종목 추가·삭제 (GitHub 이슈로 요청 → watchlist.yml 이 실행).

    python watch_issue.py resolve      이슈 제목을 읽어 종목을 찾고 watchlist.json 을 고친다
    python watch_issue.py result T     분석 결과를 이슈 댓글 문구로 만든다

이슈 제목은 누구나 쓸 수 있는 입력이라 믿지 않는다: 셸에 넣지 않고 환경 변수(ISSUE_TITLE)로만 받아 여기서 검사한다.
출력: $GITHUB_OUTPUT 에 action(add|remove|stop)·ticker, comment.md 에 이슈 댓글.
"""
import json
import os
import re
import sys
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
WL = ROOT / "watchlist.json"
SITE = "https://ssong970719.github.io/ai-stock-analyst/"
KST = timezone(timedelta(hours=9))
UA = {"User-Agent": "Mozilla/5.0 (compatible; ai-stock-analyst watchlist bot)"}


def out(**kw):
    p = os.environ.get("GITHUB_OUTPUT")
    lines = "".join(f"{k}={v}\n" for k, v in kw.items())
    if p:
        with open(p, "a", encoding="utf-8") as f:
            f.write(lines)
    print(lines, end="")


def comment(text):
    (ROOT / "comment.md").write_text(text, encoding="utf-8")
    print("---- 댓글 ----\n" + text)


def stop(text):
    comment(text)
    out(action="stop", ticker="")
    sys.exit(0)


def load_wl():
    try:
        return json.loads(WL.read_text(encoding="utf-8")) if WL.exists() else []
    except Exception:  # noqa: BLE001
        return []


def save_wl(wl):
    WL.write_text(json.dumps(wl, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def naver(q):
    r = requests.get("https://ac.stock.naver.com/ac", params={"q": q, "target": "stock"}, headers=UA, timeout=15)
    res = []
    for it in r.json().get("items", []):
        code, mk = str(it.get("code", "")), it.get("typeName", "")
        if it.get("nationCode") != "KOR" or not re.fullmatch(r"\d{6}", code) or mk not in ("코스피", "코스닥"):
            continue
        res.append({"ticker": code + (".KS" if mk == "코스피" else ".KQ"), "code": code, "name": it["name"], "market": "KR", "exch": mk})
    return res


def yahoo(q):
    r = requests.get("https://query1.finance.yahoo.com/v1/finance/search", params={"q": q, "quotesCount": 10, "newsCount": 0},
                     headers=UA, timeout=15)
    res = []
    for it in r.json().get("quotes", []):
        sym = it.get("symbol", "")
        if it.get("quoteType") != "EQUITY" or not re.fullmatch(r"[A-Z][A-Z0-9-]{0,6}", sym):   # 미국 상장(접미사 없는 기호)만
            continue
        if it.get("exchange") not in ("NMS", "NYQ", "NGM", "NCM", "ASE", "PCX", "BTS", "NAS", "NYS"):
            continue
        res.append({"ticker": sym, "code": sym, "name": it.get("longname") or it.get("shortname") or sym, "market": "US",
                    "exch": it.get("exchDisp", "")})
    return res


def norm(x):
    return re.sub(r"[\s.,()]", "", x).lower()


def find(q):
    """→ (확정 종목 dict | None, 후보 목록)"""
    q = re.sub(r"\.(KS|KQ)$", "", q, flags=re.I)
    if re.fullmatch(r"\d{6}", q):
        hits = [h for h in naver(q) if h["code"] == q]
        return (hits[0] if hits else None), hits
    if re.search(r"[가-힣]", q):
        hits = naver(q)
        exact = [h for h in hits if norm(h["name"]) == norm(q)]
        if len(exact) == 1:
            return exact[0], hits
        return (hits[0] if len(hits) == 1 else None), hits
    us = yahoo(q)
    exact = [h for h in us if h["ticker"] == q.upper()]
    if exact:
        return exact[0], us
    kr = [h for h in naver(q) if norm(h["name"]) == norm(q)]   # 예: NAVER, LG
    if len(kr) == 1:
        return kr[0], kr
    exact = [h for h in us if norm(h["name"]) == norm(q)]
    if len(exact) == 1:
        return exact[0], us
    return (us[0] if len(us) == 1 else None), us + kr


def cand_text(hits):
    return "\n".join(f"- {h['name']} ({h['exch']}) → 제목을 `추가: {h['code'] if h['market'] == 'KR' else h['ticker']}` 로" for h in hits[:8])


def resolve():
    title = unicodedata.normalize("NFC", os.environ.get("ISSUE_TITLE", "")).strip()
    actor, owner = os.environ.get("ISSUE_AUTHOR", ""), os.environ.get("REPO_OWNER", "")
    m = re.fullmatch(r"(추가|삭제)\s*[:：]\s*(.{1,40})", title)
    if not m:
        stop("제목 형식이 맞지 않아 반영하지 않았습니다. `추가: 삼성전자` 또는 `삭제: 005930.KS` 처럼 써 주세요.")
    if not actor or actor.lower() != owner.lower():
        stop("저장소 주인만 관심 종목을 바꿀 수 있어, 이 요청은 반영하지 않았습니다.")
    act, q = m.group(1), m.group(2).strip()
    if not re.fullmatch(r"[0-9A-Za-z가-힣&.\- ]{1,40}", q):
        stop(f"종목 이름에 쓸 수 없는 글자가 있어 반영하지 않았습니다: `{q[:40]}`")
    wl = load_wl()
    if act == "삭제":
        hit = [w for w in wl if norm(q) in (norm(w["ticker"]), norm(w.get("code", "")), norm(w.get("name", "")))]
        if not hit:
            stop(f"관심 종목 목록에 `{q}` 가 없습니다. 지금 목록: " + (", ".join(f"{w['name']}({w['ticker']})" for w in wl) or "비어 있음"))
        t = hit[0]["ticker"]
        save_wl([w for w in wl if w["ticker"] != t])
        comment(f"**{hit[0]['name']} ({t})** 를 관심 종목에서 뺐습니다. 페이지에 곧 반영됩니다.\n\n{SITE}mine.html")
        out(action="remove", ticker=t)
        return
    try:
        one, hits = find(q)
    except Exception as e:  # noqa: BLE001
        stop(f"종목 검색 중 오류가 나서 반영하지 않았습니다. 잠시 뒤 다시 시도해 주세요. ({type(e).__name__})")
    if not one:
        if not hits:
            stop(f"`{q}` 에 맞는 한국(코스피·코스닥) 또는 미국 상장 주식을 찾지 못했습니다. 종목코드(예: 005930)나 미국 티커(예: AAPL)로 다시 써 주세요.")
        stop(f"`{q}` 로 여러 종목이 검색되어 반영하지 않았습니다. 아래에서 골라 새 이슈를 열어 주세요.\n\n{cand_text(hits)}")
    now = datetime.now(KST).strftime("%Y-%m-%d")
    wl = [w for w in wl if w["ticker"] != one["ticker"]] + [{"ticker": one["ticker"], "code": one["code"], "name": one["name"],
                                                            "market": one["market"], "added": now}]
    save_wl(wl)
    comment(f"**{one['name']} ({one['ticker']})** 를 관심 종목에 추가했습니다. 분석 결과를 곧 이 댓글로 알려 드립니다.")
    out(action="add", ticker=one["ticker"])


def result(t):
    files = sorted((ROOT / "archive").glob("*.json"))
    s = None
    if files:
        s = next((x for x in json.loads(files[-1].read_text(encoding="utf-8"))["stocks"] if x["ticker"] == t), None)
    if not s:
        comment(f"`{t}` 는 관심 종목에 추가했지만 이번 분석 결과를 만들지 못했습니다. 다음 주 월요일 정기 분석 때 다시 시도합니다.")
        return
    j = s["reports"]["judge"]
    v = (s.get("verify") or {}).get("verdict", "–")
    summ = re.sub(r"[\[\]]", "", j.get("summary", ""))[:300]
    comment(f"**{s['name']} ({t})** 분석을 마쳤습니다.\n\n"
            f"- AI 의견: **{j.get('rating')}** (확신 {j.get('confidence')}/5)\n"
            f"- 숫자 검증(20거래일 모의 실험): **{v}**\n"
            f"- 요약: {summ}\n\n"
            f"자세히 보기: {SITE}report.html?t={t}\n내 관심 종목: {SITE}mine.html\n\n"
            "참고용 AI 분석이며 투자 권유가 아닙니다.")


if __name__ == "__main__":
    if sys.argv[1:2] == ["resolve"]:
        resolve()
    elif sys.argv[1:2] == ["result"] and len(sys.argv) > 2:
        result(sys.argv[2])
    else:
        sys.exit(__doc__)
