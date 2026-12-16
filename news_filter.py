"""뉴스 제목이 정말 이 회사 이야기인지 거르기.

'원풍'을 검색하면 '원풍물산' 기사도 걸린다. 이름 바로 뒤에 한글이 더 붙어 다른 회사 이름이 되는 경우를 뺀다.
이름 뒤에 오는 글자가 조사(은·는·이·가·을·를·의·에·와·과·도·로·만 등)거나 한글이 아니면 이 회사로 본다.
"""
import re

HANGUL = re.compile(r"[가-힣]")
# 이름 바로 뒤에 붙어도 같은 회사로 보는 글자(조사·접미)
OK_NEXT = set("은는이가을를의에와과도로만측서께,.·…'\"”’)]>!?")
OK_NEXT_WORDS = ("주가", "주식", "株", "社", "그룹은", "우선주")
GENERIC = {"first", "community", "bank", "banc", "bancorp", "financial", "national", "american", "united", "northeast", "west", "coast",
           "river", "city", "source", "global", "international", "capital", "southern", "northern", "eastern", "western", "general"}


def _kr_match(name, title):
    name = name.strip()
    if not name:
        return True
    i = title.find(name)
    while i >= 0:
        prev = title[i - 1] if i > 0 else ""
        nxt = title[i + len(name): i + len(name) + 2]
        prev_ok = not prev or not HANGUL.match(prev)
        nxt_ok = (not nxt) or (not HANGUL.match(nxt[0])) or nxt[0] in OK_NEXT or nxt.startswith(OK_NEXT_WORDS)
        if prev_ok and nxt_ok:
            return True
        i = title.find(name, i + 1)
    return False


def _us_match(name, ticker, title):
    t = title.lower()
    if ticker and re.search(rf"(?<![A-Za-z]){re.escape(ticker)}(?![A-Za-z])", title):
        return True
    words = [w for w in re.findall(r"[A-Za-z0-9&']+", name) if len(w) > 2][:2]
    if not words:
        return False
    if all(re.search(rf"\b{re.escape(w.lower())}\b", t) for w in words):
        return True
    # 첫 단어가 흔한 말이 아니고 충분히 길면(예: Gencor, SharkNinja) 그 단어만으로도 인정
    w0 = words[0].lower()
    return len(w0) >= 5 and w0 not in GENERIC and bool(re.search(rf"\b{re.escape(w0)}\b", t))


def relevant(stock, title):
    if stock.get("market") == "KR":
        return _kr_match(stock.get("name", ""), title)
    from_name = stock.get("clean_name") or stock.get("name", "")
    return _us_match(from_name, stock.get("code") or stock.get("ticker"), title)


def filter_news(stock, items):
    keep = [n for n in items or [] if relevant(stock, n.get("title", ""))]
    return keep
