#!/usr/bin/env python3
"""HISCO 최신뉴스 수집기.
news/keywords.json 의 검색어로 Google 뉴스 RSS를 조회해 기사 '제목·출처·링크·날짜'만 news/news.json 에 저장합니다.
표준 라이브러리만 사용합니다. 매일 GitHub Actions(.github/workflows/news.yml)가 실행합니다."""
import json, hashlib, os, re, sys, time, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = os.path.join(ROOT, "news", "keywords.json")
OUT = os.path.join(ROOT, "news", "news.json")
REGIONS = {"kr": "hl=ko&gl=KR&ceid=KR:ko", "en": "hl=en-US&gl=US&ceid=US:en"}
TEST_DIR = os.environ.get("NEWS_TEST_DIR")  # 시험용: 이 폴더의 kr.xml / en.xml 을 대신 읽음


def fetch(query, region, recent):
    if TEST_DIR:
        with open(os.path.join(TEST_DIR, region + ".xml"), "rb") as f:
            return f.read()
    q = urllib.parse.quote(f"{query} when:{recent}")
    url = f"https://news.google.com/rss/search?q={q}&{REGIONS[region]}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (HISCO news collector)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def parse(xml_bytes):
    out = []
    for it in ET.fromstring(xml_bytes).iter("item"):
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        src = (it.findtext("source") or "").strip()
        if src and title.endswith(" - " + src):
            title = title[: -len(" - " + src)].strip()
        try:
            dt = parsedate_to_datetime(it.findtext("pubDate") or "").astimezone(timezone.utc)
        except Exception:
            dt = datetime.now(timezone.utc)
        if title and link.startswith("https://"):
            out.append({"title": title[:200], "link": link, "source": src[:60], "date": dt.strftime("%Y-%m-%dT%H:%M:%SZ")})
    return out


def main():
    cfg = json.load(open(CFG, encoding="utf-8"))
    keep = timedelta(days=int(cfg.get("keep_days", 14)))
    cap = int(cfg.get("max_per_group", 20))
    recent = str(cfg.get("recent", "2d"))
    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    old = {}
    if os.path.exists(OUT):
        try:
            for a in json.load(open(OUT, encoding="utf-8")).get("items", []):
                old[a["id"]] = a
        except Exception:
            old = {}
    items, ok, fail = dict(old), 0, 0
    for cat in cfg["categories"]:
        for region in ("kr", "en"):
            for query in cat.get(region, []):
                try:
                    found = parse(fetch(query, region, recent))
                    ok += 1
                except Exception as e:  # 검색어 하나가 실패해도 나머지는 계속
                    fail += 1
                    print(f"[실패] {cat['id']}/{region}/{query}: {e}", file=sys.stderr)
                    continue
                for a in found:
                    key = re.sub(r"\W+", "", a["title"].lower())
                    aid = hashlib.sha1((cat["id"] + region + key).encode("utf-8")).hexdigest()[:12]
                    if aid in items:
                        continue
                    a.update({"id": aid, "cat": cat["id"], "region": region, "first": stamp})
                    items[aid] = a
                if not TEST_DIR:
                    time.sleep(1)
    if ok == 0:
        print("모든 검색이 실패해 기존 news.json 을 그대로 둡니다.", file=sys.stderr)
        sys.exit(1)
    fresh = [a for a in items.values() if now - datetime.strptime(a["date"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc) <= keep]
    fresh.sort(key=lambda a: a["date"], reverse=True)
    out, count = [], {}
    for a in fresh:
        g = (a["cat"], a["region"])
        if count.get(g, 0) < cap:
            out.append(a)
            count[g] = count.get(g, 0) + 1
    added = sum(1 for a in out if a["first"] == stamp)
    data = {"updated": stamp, "categories": [{"id": c["id"], "name": c["name"]} for c in cfg["categories"]], "items": out}
    json.dump(data, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"수집 완료: 검색 {ok}건 성공, {fail}건 실패, 기사 {len(out)}건 (신규 {added}건)")


if __name__ == "__main__":
    main()
