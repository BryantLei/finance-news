"""
财经资讯聚合 Web 服务
运行: python3 app.py
访问: http://本机IP:5000
"""

from flask import Flask, jsonify
from datetime import datetime, timedelta
import threading
import sys
import os

# 复用 scraper.py 里的抓取函数
sys.path.insert(0, os.path.dirname(__file__))
from scraper import SOURCES

app = Flask(__name__)

# ── 缓存：避免每次刷新都重新抓取 ─────────────────────────────────
_cache: dict = {}          # {"data": [...], "updated_at": datetime}
_cache_lock = threading.Lock()
CACHE_TTL = timedelta(minutes=5)


def get_news(force: bool = False) -> dict:
    """返回缓存数据，超过 TTL 或 force=True 时重新抓取"""
    with _cache_lock:
        now = datetime.now()
        if not force and _cache.get("data") and now - _cache["updated_at"] < CACHE_TTL:
            return _cache

        results = []
        for name, fn in SOURCES:
            items = fn()
            results.append({"source": name, "items": items})

        _cache["data"] = results
        _cache["updated_at"] = now
        return _cache


# ── 路由 ──────────────────────────────────────────────────────────

@app.route("/")
def index():
    return HTML_PAGE


@app.route("/api/news")
def api_news():
    cache = get_news()
    return jsonify({
        "updated_at": cache["updated_at"].strftime("%Y-%m-%d %H:%M:%S"),
        "sources": cache["data"],
    })


@app.route("/api/refresh")
def api_refresh():
    cache = get_news(force=True)
    return jsonify({
        "updated_at": cache["updated_at"].strftime("%Y-%m-%d %H:%M:%S"),
        "sources": cache["data"],
    })


# ── 前端页面（单文件，无需额外模板）─────────────────────────────────

HTML_PAGE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
<title>财经资讯聚合</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }

  body {
    font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Helvetica Neue", sans-serif;
    background: #f2f2f7;
    color: #1c1c1e;
    padding-bottom: 40px;
  }

  /* 顶部 Header */
  .header {
    background: #fff;
    position: sticky;
    top: 0;
    z-index: 100;
    padding: 14px 16px 0;
    border-bottom: 1px solid #e5e5ea;
    box-shadow: 0 1px 4px rgba(0,0,0,.06);
  }
  .header-top {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 12px;
  }
  .header h1 { font-size: 20px; font-weight: 700; }
  .updated { font-size: 12px; color: #8e8e93; margin-top: 2px; }

  .refresh-btn {
    background: #007aff;
    color: #fff;
    border: none;
    border-radius: 20px;
    padding: 7px 16px;
    font-size: 14px;
    cursor: pointer;
    display: flex;
    align-items: center;
    gap: 5px;
    transition: opacity .2s;
  }
  .refresh-btn:disabled { opacity: .5; cursor: default; }

  /* Tab 导航 */
  .tabs {
    display: flex;
    gap: 0;
    overflow-x: auto;
    scrollbar-width: none;
    padding-bottom: 0;
  }
  .tabs::-webkit-scrollbar { display: none; }
  .tab {
    flex-shrink: 0;
    padding: 8px 14px;
    font-size: 14px;
    color: #8e8e93;
    cursor: pointer;
    border-bottom: 2px solid transparent;
    white-space: nowrap;
    transition: color .2s, border-color .2s;
  }
  .tab.active { color: #007aff; border-bottom-color: #007aff; font-weight: 600; }

  /* 内容区 */
  .content { padding: 12px 16px; }
  .panel { display: none; }
  .panel.active { display: block; }

  /* 新闻卡片 */
  .news-item {
    background: #fff;
    border-radius: 12px;
    padding: 13px 15px;
    margin-bottom: 10px;
    box-shadow: 0 1px 3px rgba(0,0,0,.06);
    text-decoration: none;
    display: block;
    color: inherit;
    transition: opacity .15s;
    -webkit-tap-highlight-color: transparent;
  }
  .news-item:active { opacity: .7; }

  .news-time {
    font-size: 11px;
    color: #8e8e93;
    margin-bottom: 5px;
    letter-spacing: .3px;
  }
  .news-title {
    font-size: 15px;
    line-height: 1.5;
    font-weight: 500;
    color: #1c1c1e;
  }

  /* 加载中 */
  .loading {
    text-align: center;
    padding: 60px 20px;
    color: #8e8e93;
    font-size: 15px;
  }
  .spinner {
    width: 30px; height: 30px;
    border: 3px solid #e5e5ea;
    border-top-color: #007aff;
    border-radius: 50%;
    animation: spin .8s linear infinite;
    margin: 0 auto 14px;
  }
  @keyframes spin { to { transform: rotate(360deg); } }

  /* 空状态 */
  .empty {
    text-align: center;
    padding: 40px 20px;
    color: #8e8e93;
    font-size: 14px;
  }
</style>
</head>
<body>

<div class="header">
  <div class="header-top">
    <div>
      <h1>财经资讯</h1>
      <div class="updated" id="updated">加载中...</div>
    </div>
    <button class="refresh-btn" id="refreshBtn" onclick="refresh()">
      <span id="refreshIcon">↻</span> 刷新
    </button>
  </div>
  <div class="tabs" id="tabs"></div>
</div>

<div class="content" id="content">
  <div class="loading">
    <div class="spinner"></div>
    正在抓取最新资讯...
  </div>
</div>

<script>
let currentTab = 0;

async function loadNews(url) {
  const content = document.getElementById('content');
  const tabs = document.getElementById('tabs');
  const updated = document.getElementById('updated');

  try {
    const res = await fetch(url);
    const data = await res.json();

    updated.textContent = '更新于 ' + data.updated_at;

    // 渲染 tabs
    tabs.innerHTML = data.sources.map((s, i) =>
      `<div class="tab ${i === currentTab ? 'active' : ''}" onclick="switchTab(${i})">${s.source}</div>`
    ).join('');

    // 渲染内容面板
    content.innerHTML = data.sources.map((s, i) => {
      const items = s.items.map(item => {
        const timeHtml = item.pub_time
          ? `<div class="news-time">${item.pub_time}</div>` : '';
        const url = item.url || '#';
        return `<a class="news-item" href="${url}" target="_blank">
          ${timeHtml}
          <div class="news-title">${item.title}</div>
        </a>`;
      }).join('') || '<div class="empty">暂无数据</div>';

      return `<div class="panel ${i === currentTab ? 'active' : ''}" id="panel-${i}">${items}</div>`;
    }).join('');

  } catch (e) {
    content.innerHTML = `<div class="empty">加载失败，请重试<br><small>${e.message}</small></div>`;
  }
}

function switchTab(idx) {
  currentTab = idx;
  document.querySelectorAll('.tab').forEach((t, i) =>
    t.classList.toggle('active', i === idx));
  document.querySelectorAll('.panel').forEach((p, i) =>
    p.classList.toggle('active', i === idx));
  // 滚动 tab 到可见区域
  document.querySelectorAll('.tab')[idx]?.scrollIntoView({ inline: 'center', behavior: 'smooth' });
}

async function refresh() {
  const btn = document.getElementById('refreshBtn');
  const icon = document.getElementById('refreshIcon');
  btn.disabled = true;
  icon.style.animation = 'spin .8s linear infinite';
  icon.style.display = 'inline-block';
  await loadNews('/api/refresh');
  btn.disabled = false;
  icon.style.animation = '';
}

// 首次加载
loadNews('/api/news');
</script>
</body>
</html>
"""


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    is_railway = os.environ.get("RAILWAY_ENVIRONMENT") is not None

    if not is_railway:
        import socket
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            local_ip = s.getsockname()[0]
            s.close()
        except Exception:
            local_ip = "127.0.0.1"
        print(f"\n{'='*50}")
        print(f"  财经资讯 Web 服务已启动")
        print(f"{'='*50}")
        print(f"  本机访问:  http://127.0.0.1:{port}")
        print(f"  手机访问:  http://{local_ip}:{port}")
        print(f"  （手机需与电脑在同一 Wi-Fi 下）")
        print(f"{'='*50}\n")

    app.run(host="0.0.0.0", port=port, debug=False)
