"""
财经资讯聚合爬虫
支持：第一财经、华尔街见闻、新浪财经、21财经、央视财经、财联社
"""

import httpx
from bs4 import BeautifulSoup
import json
from datetime import datetime
import sys

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/123.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}


def fetch_html(url: str, timeout: int = 10) -> BeautifulSoup | None:
    try:
        resp = httpx.get(url, headers=HEADERS, timeout=timeout, follow_redirects=True)
        resp.raise_for_status()
        return BeautifulSoup(resp.text, "lxml")
    except Exception as e:
        print(f"  [ERROR] {url} → {e}", file=sys.stderr)
        return None


def fetch_json(url: str, extra_headers: dict = {}, timeout: int = 10) -> dict | None:
    try:
        resp = httpx.get(url, headers={**HEADERS, **extra_headers}, timeout=timeout)
        resp.raise_for_status()
        return resp.json()
    except Exception as e:
        print(f"  [ERROR] {url} → {e}", file=sys.stderr)
        return None


# ── 各站点解析函数 ──────────────────────────────────────────────


def scrape_yicai() -> list[dict]:
    """第一财经 yicai.com - 标题后缀含相对时间，转换为精确时间"""
    import re
    soup = fetch_html("https://www.yicai.com/news/")
    if not soup:
        return []
    now = datetime.now()
    today = now.strftime("%Y-%m-%d")
    items = []
    seen = set()
    for a in soup.find_all("a", href=True):
        href = a.get("href", "")
        title = a.get_text(strip=True)
        if "/news/" in href and href.endswith(".html") and len(title) > 8:
            if href in seen:
                continue
            seen.add(href)
            if not href.startswith("http"):
                href = "https://www.yicai.com" + href
            # 提取相对时间并换算
            pub_time = today  # 默认只有日期
            m_min = re.search(r"(\d+)分钟前$", title)
            m_hour = re.search(r"(\d+)小时前$", title)
            if m_min:
                from datetime import timedelta
                t = now - timedelta(minutes=int(m_min.group(1)))
                pub_time = t.strftime("%Y-%m-%d %H:%M")
            elif m_hour:
                from datetime import timedelta
                t = now - timedelta(hours=int(m_hour.group(1)))
                pub_time = t.strftime("%Y-%m-%d %H:%M")
            # 清理标题末尾的时间/摘要文字
            title = re.sub(r'\s*\d+分钟前$|\s*\d+小时前$|\s*本\S+$', '', title).strip()
            # 去除标题后跟着的摘要（通常是正文第一句）
            title = re.split(r'[。！？…]{1}[^。！？…]{0,5}$', title)[0].strip()
            if len(title) > 6:
                items.append({"title": title, "url": href, "pub_time": pub_time})
        if len(items) >= 15:
            break
    return items


def scrape_wallstreet() -> list[dict]:
    """华尔街见闻（A股频道文章列表 API）"""
    data = fetch_json(
        "https://api.wallstreetcn.com/apiv1/content/articles"
        "?channel=a-stock&limit=20&sort_by=created_at",
        extra_headers={"Referer": "https://wallstreetcn.com/"},
    )
    if not data:
        return []
    items = []
    for item in data.get("data", {}).get("items", [])[:15]:
        title = item.get("title", "").strip()
        uri = item.get("uri", "")
        ts = item.get("display_time", 0)
        pub_time = datetime.fromtimestamp(int(ts)).strftime("%Y-%m-%d %H:%M") if ts else ""
        if title and uri:
            items.append({"title": title, "url": uri, "pub_time": pub_time})
    return items


def scrape_cls() -> list[dict]:
    """财联社 - 抓取网页电报列表，标题前缀含精确时间 HH:MM:SS"""
    import re
    soup = fetch_html("https://www.cls.cn/telegraph")
    if not soup:
        return []
    today = datetime.now().strftime("%Y-%m-%d")
    items = []
    seen = set()
    selectors = [
        "div.telegraph-content-box",
        "div[class*='telegraph']",
        "div.content-box",
    ]
    for sel in selectors:
        nodes = soup.select(sel)
        if nodes:
            for node in nodes[:15]:
                text = node.get_text(separator=" ", strip=True)
                if len(text) > 10 and text not in seen:
                    seen.add(text)
                    # 提取开头的 HH:MM:SS 时间戳
                    m = re.match(r"^(\d{2}:\d{2}:\d{2})\s*", text)
                    if m:
                        pub_time = f"{today} {m.group(1)}"
                        title = text[m.end():].strip()
                    else:
                        pub_time = today
                        title = text
                    items.append({"title": title[:120], "url": "https://www.cls.cn/telegraph", "pub_time": pub_time})
            break

    if not items:
        for script in soup.find_all("script"):
            if script.string and "telegraph" in (script.string or ""):
                matches = re.findall(r'"content"\s*:\s*"([^"]{20,100})"', script.string)
                for m in matches[:15]:
                    items.append({"title": m, "url": "https://www.cls.cn/telegraph", "pub_time": today})
                if items:
                    break

    return items


def scrape_sina() -> list[dict]:
    """新浪财经 - 使用滚动新闻 JSON API，按时间戳排序的真实最新内容"""
    data = fetch_json(
        "https://feed.mix.sina.com.cn/api/roll/get"
        "?pageid=153&lid=2509&num=20&versionNumber=1.2.8&page=1",
        extra_headers={"Referer": "https://finance.sina.com.cn/"},
    )
    if not data:
        return []
    items = []
    for item in data.get("result", {}).get("data", [])[:15]:
        title = item.get("title", "").strip()
        url = item.get("url", "").strip()
        ctime = item.get("ctime", 0)
        pub_time = datetime.fromtimestamp(int(ctime)).strftime("%Y-%m-%d %H:%M") if ctime else ""
        if title and url:
            items.append({"title": title, "url": url, "pub_time": pub_time})
    return items


def scrape_21jingji() -> list[dict]:
    """21财经 - 只取今天文章，从相对时间换算精确时间"""
    import re
    soup = fetch_html("https://www.21jingji.com/")
    if not soup:
        return []
    now = datetime.now()
    today_str = now.strftime("%Y%m%d")
    today_disp = now.strftime("%Y-%m-%d")
    items = []
    seen = set()
    for a in soup.select("a[href*='/article/']"):
        raw_title = a.get_text(strip=True)
        href = a.get("href", "")
        if not href.startswith("http"):
            href = "https://www.21jingji.com" + href
        if today_str not in href or len(raw_title) < 8 or href in seen:
            continue
        seen.add(href)
        # 换算相对时间
        pub_time = today_disp
        m_min = re.search(r"(\d+)分钟前", raw_title)
        m_hour = re.search(r"(\d+)小时前", raw_title)
        if m_min:
            from datetime import timedelta
            t = now - timedelta(minutes=int(m_min.group(1)))
            pub_time = t.strftime("%Y-%m-%d %H:%M")
        elif m_hour:
            from datetime import timedelta
            t = now - timedelta(hours=int(m_hour.group(1)))
            pub_time = t.strftime("%Y-%m-%d %H:%M")
        # 清理标题
        title = re.sub(r'^(焦点|视频|快讯|头条)\s*', '', raw_title)
        title = re.sub(r'\s*(公司|宏观|视频|\d+分钟前|\d+小时前)$', '', title).strip()
        if len(title) > 6:
            items.append({"title": title, "url": href, "pub_time": pub_time})
        if len(items) >= 15:
            break
    return items


def scrape_cctv() -> list[dict]:
    """央视财经 - 合并多个子频道页面，只保留近两天的文章，从 URL 提取日期"""
    from datetime import timedelta
    import re
    today = datetime.now().strftime("%Y/%m/%d")
    yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y/%m/%d")
    valid_dates = {today, yesterday}

    pages = [
        "https://finance.cctv.com/",
        "https://finance.cctv.com/news/index.shtml",
        "https://finance.cctv.com/stock/index.shtml",
        "https://finance.cctv.com/money/index.shtml",
    ]
    seen = set()
    items = []
    for url in pages:
        soup = fetch_html(url)
        if not soup:
            continue
        for a in soup.find_all("a", href=True):
            href = a.get("href", "")
            title = a.get_text(strip=True)
            m = re.search(r"cctv\.com/(\d{4}/\d{2}/\d{2})/", href)
            if not m:
                continue
            link_date = m.group(1)
            if link_date not in valid_dates:
                continue
            if len(title) > 6 and href not in seen:
                seen.add(href)
                pub_time = link_date.replace("/", "-")  # 只有日期精度
                items.append({"title": title, "url": href, "pub_time": pub_time})
        if len(items) >= 15:
            break

    return items[:15]


# ── 主流程 ─────────────────────────────────────────────────────

SOURCES = [
    ("第一财经",   scrape_yicai),
    ("华尔街见闻", scrape_wallstreet),
    ("财联社",     scrape_cls),
    ("新浪财经",   scrape_sina),
    ("21财经",     scrape_21jingji),
    ("央视财经",   scrape_cctv),
]


def main():
    print(f"\n{'='*62}")
    print(f"  财经资讯聚合  [{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}]")
    print(f"{'='*62}\n")

    all_results = {}
    for name, fn in SOURCES:
        print(f"▶ 正在抓取：{name} ...", end=" ", flush=True)
        results = fn()
        all_results[name] = results
        status = f"✓ {len(results)} 条" if results else "✗ 0 条"
        print(status)

    print()
    for name, items in all_results.items():
        print(f"\n{'─'*62}")
        print(f"  【{name}】共 {len(items)} 条")
        print(f"{'─'*62}")
        if not items:
            print("  (无数据，可能被反爬或页面结构已变化)")
            continue
        for i, item in enumerate(items, 1):
            pub_time = item.get("pub_time", "")
            print(f"  {i:2}. {pub_time}")
            print(f"      {item['title']}")
            if item.get("url"):
                print(f"      {item['url']}")

    # 保存 JSON
    import os
    output_dir = os.path.expanduser("~/workspace/news_scraper/output")
    os.makedirs(output_dir, exist_ok=True)
    output_file = os.path.join(output_dir, f"news_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(all_results, f, ensure_ascii=False, indent=2)
    print(f"\n✓ 结果已保存至：{output_file}\n")


if __name__ == "__main__":
    main()
