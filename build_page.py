#!/usr/bin/env python3
"""把 tracker 產出的 chip_reports/*.html 包成 GitHub Pages 頁面。

做三件事：
  1. 在 <head> 注入 PWA 標籤（manifest / apple-touch-icon / theme-color）。
  2. 在 .wrap 頂端注入共用頂部導覽（籌碼總覽 ↔ 法人買賣超 ↔ 負訊號 ↔ 台/美/日股掃描），當前頁高亮。
  3. 寫成 repo 根目錄的 index.html / institutions.html / neg_signals.html，供 Pages 直接服務。

tracker 本身（chip_tracker.py / institution_tracker.py）維持與私有 repo 同步、不改，
所有 Pages 專屬（PWA、跨頁導覽）都集中在這裡加。
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CR = ROOT / "chip_reports"

PWA_HEAD = """
<link rel="manifest" href="manifest.webmanifest">
<meta name="theme-color" content="#eef1f5">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="籌碼">
<link rel="apple-touch-icon" href="icon-180.png">
<link rel="icon" type="image/png" sizes="192x192" href="icon-192.png">
<link rel="icon" href="favicon.ico">
"""

NAV_STYLE = """
<style id="topnav-style">
.topnav{display:flex;gap:6px;margin:0 2px 12px;flex-wrap:wrap}
.topnav a{font:600 13px var(--font,-apple-system,"PingFang TC",sans-serif);
  color:var(--muted,#6b7686);text-decoration:none;padding:7px 14px;border-radius:10px;
  border:1px solid var(--hair,#e4e8ee);background:var(--panel,#fff);letter-spacing:.2px;
  box-shadow:var(--shadow,0 1px 2px rgba(20,30,50,.05));transition:color .12s,background .12s}
.topnav a:hover{color:var(--ink,#1a2230)}
@media (max-width:520px){.topnav{display:grid;grid-template-columns:repeat(3,1fr)}
  .topnav a{padding:9px 4px;text-align:center;white-space:nowrap;letter-spacing:0}}
.topnav a.on{background:var(--fill,#3d7bf0);color:#fff;border-color:var(--fill,#3d7bf0)}
</style>
"""

# 負訊號看板的來源要靠本機排程更新；來源停更時在頁首標紅，恢復更新後自動消失（日期從頁面上的「產出 YYYY-MM-DD」讀）
NEG_STALE = """
<style>.neg-stale{margin:0 0 18px;padding:12px 16px;border-radius:8px;background:#FDECEC;color:#8E2A20;font-size:15px;line-height:1.6}
.kpi .l,th,.chip,.mk{font-size:12px!important}</style>
<div class="neg-stale" id="negStale" hidden></div>
<script>(function(){var m=document.body.textContent.match(/產出\\s*(\\d{4}-\\d{2}-\\d{2})/)||__ASOF__;if(!m)return;
var d=new Date(m[1]+'T00:00:00'),t=new Date(),lag=0;t.setHours(0,0,0,0);
for(var x=new Date(d);x<t;x.setDate(x.getDate()+1)){var w=x.getDay();if(w&&w<6)lag++;}
if(lag>2){var e=document.getElementById('negStale');e.hidden=false;
e.innerHTML='<b>⚠ 這頁已停更</b>：內容停在 '+m[1]+'，落後 '+lag+' 個工作日。「近 45 日」「剛觸發」等說法都是以那天為準，請不要當成最新訊號。';}})();</script>
"""

# (來源 bare html, 輸出檔, 此頁 key)
PAGES = [
    ("籌碼儀表板.html", "index.html", "chips"),
    ("法人買賣超.html", "institutions.html", "inst"),
    # 負訊號看板：來源由 Evan.agent/neg_signals/run_daily.sh（Mac launchd 平日 18:40）產出後
    # 複製到 chip_reports/ 並推上來；GHA daily 只是用同一份來源重套導覽，不會自己算。
    ("負訊號看板.html", "neg_signals.html", "neg"),
    # 台／美／日股掃描：來源在私有 repo evan-portfolio-dashboard（本機 Evan.agent）的 tw_scan/（各自 GHA 產出），
    # 由本 repo 的 sync-scans.yml 用 EVAN_AGENT_TOKEN 拉進 chip_reports/ 再重套導覽。
    # 52 週高選股池（/h52）是實戰策略、刻意不放公開站（2026-10-10 Evan 決定）。
    ("台股150掃描.html", "scan_tw.html", "scan_tw"),
    ("美股50掃描.html", "scan_us.html", "scan_us"),
    ("日股30掃描.html", "scan_jp.html", "scan_jp"),
]

TABS = [("index.html", "chips", "📊 籌碼總覽"),
        ("institutions.html", "inst", "🏦 法人買賣超"),
        ("neg_signals.html", "neg", "🚦 負訊號"),
        ("scan_tw.html", "scan_tw", "🔭 台股掃描"),
        ("scan_us.html", "scan_us", "🔭 美股掃描"),
        ("scan_jp.html", "scan_jp", "🔭 日股掃描")]
# 2026-09-12：美股財報分頁（us_earnings.html／build_us_earnings.py／Henry 素材）依 Evan 要求整組移除。


def nav_html(current):
    links = ""
    for href, key, label in TABS:
        cls = ' class="on"' if key == current else ""
        links += f'<a href="{href}"{cls}>{label}</a>'
    return f'<nav class="topnav">{links}</nav>'


def build_one(src_name, out_name, current):
    src = CR / src_name
    if not src.exists():
        print("skip（找不到來源）:", src)
        return
    html = src.read_text(encoding="utf-8")
    # Pages 專屬：ETF 分頁在 Render 指向同源 /etf（需登入）；Pages 站沒有該路由，
    # 改指本 repo 內的自含靜態頁 etf.html（免登入）。tracker 原始碼維持與私有 repo 同源。
    html = html.replace('.setAttribute("src","/etf")', '.setAttribute("src","etf.html")')
    html = html.replace('href="/etf"', 'href="etf.html"')
    # 掃描頁內建的市場切換連結指向 Render 路由，改指本站靜態頁（先換長的，避免 /scan 吃掉 /scan/us）。
    for route, page in (("/scan/us", "scan_us.html"), ("/scan/jp", "scan_jp.html"), ("/scan", "scan_tw.html")):
        html = html.replace(f'href="{route}"', f'href="{page}"')
    # 來源是給 Artifact 用的片段時（負訊號、掃描頁）缺 doctype／charset／viewport，手機會進 quirks mode 用 980px 渲染
    if not html.lstrip().lower().startswith("<!doctype"):
        head = '<!doctype html>\n<html lang="zh-Hant">\n'
        if "charset" not in html[:600]:
            head += '<meta charset="utf-8">\n'
        if 'name="viewport"' not in html[:2000]:
            head += '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
        html = head + html
    # 掃描頁的「← 主頁」指向 Render 資產儀表板，公開站沒有
    html = html.replace('<a href="/">← 主頁</a> · ', '')
    if "manifest.webmanifest" not in html and "</title>" in html:
        html = html.replace("</title>", "</title>" + PWA_HEAD, 1)
    if 'class="topnav"' not in html and '<div class="wrap">' in html:
        html = html.replace('<div class="wrap">',
                             '<div class="wrap">\n' + NAV_STYLE + nav_html(current), 1)
    if current == "neg":
        m = re.search(r"產出\s*(\d{4}-\d{2}-\d{2})", html)
        html = html.replace("<header>", NEG_STALE.replace("__ASOF__", f'[0,"{m.group(1)}"]' if m else "null") + "<header>", 1)
    (ROOT / out_name).write_text(html, encoding="utf-8")
    print("wrote", ROOT / out_name)


def main():
    for src_name, out_name, current in PAGES:
        build_one(src_name, out_name, current)


if __name__ == "__main__":
    main()
