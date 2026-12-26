#!/usr/bin/env python3
"""Build a read-only static visual preview from the untouched upstream templates."""
from pathlib import Path
import shutil
from jinja2 import Environment, FileSystemLoader, select_autoescape

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "preview-dist"
TEMPLATES = ROOT / "templates"
STATIC = ROOT / "static"

def url_for(endpoint, **kwargs):
    if endpoint == "static":
        return "/static/" + kwargs["filename"]
    routes = {
        "index": "/", "executive_page": "/executive",
        "workspace_page": "/workspace", "manager_page": "/manager",
        "analytics_page": "/analytics", "exit_report_page": "/exit-report",
        "funding_page": "/funding", "diagnostics_page": "/diagnostics",
    }
    return routes.get(endpoint, "#")

env = Environment(
    loader=FileSystemLoader(TEMPLATES),
    autoescape=select_autoescape(["html", "xml"]),
)
env.globals["url_for"] = url_for
template = env.get_template("index.html")
markets = [{
    "key": "preview",
    "label": "DEMO MARKET DATA",
    "symbols": [
        {"slug": "BTC-USDT", "symbol": "BTC/USDT"},
        {"slug": "ETH-USDT", "symbol": "ETH/USDT"},
        {"slug": "SOL-USDT", "symbol": "SOL/USDT"},
    ],
}]
html = template.render(
    markets=markets,
    refresh_seconds=15,
    sidebar_default_pinned=True,
)
html = html.replace(
    '<script src="/static/dashboard.js"></script>',
    '<script src="/static/preview.js"></script>\\n  <script src="/static/dashboard.js"></script>',
)
# Explicitly distinguish this visual-only deployment from a live trading terminal.
html = html.replace(
    '<div class="ticker" id="ticker"',
    '<div style="position:sticky;top:40px;z-index:39;padding:7px 16px;text-align:center;'
    'background:#29251b;color:#e5c779;border-bottom:1px solid #62522a;'
    'font:11px ui-monospace,monospace;letter-spacing:.08em">'
    'VISUAL PREVIEW · SIMULATED DATA · NO EXCHANGE CONNECTION · TRADING DISABLED</div>\n'
    '<div class="ticker" id="ticker"',
)
if OUT.exists():
    shutil.rmtree(OUT)
(OUT / "static").mkdir(parents=True)
(OUT / "index.html").write_text(html, encoding="utf-8")
for name in ("style.css", "dashboard.js", "sidebar.js"):
    shutil.copy2(STATIC / name, OUT / "static" / name)
(OUT / "static" / "preview.js").write_text("""// Preview-only market feed. All values below are illustrative.
(() => {
  const demo = [
    {market:'preview',slug:'BTC-USDT',symbol:'BTC/USDT',status:'ok',price:67240.50,change_pct:1.24,regime_label:'TREND UP',regime_color:'#4FAE7A',has_position:false},
    {market:'preview',slug:'ETH-USDT',symbol:'ETH/USDT',status:'ok',price:3521.80,change_pct:0.68,regime_label:'NEUTRAL',regime_color:'#8B8F98',has_position:false},
    {market:'preview',slug:'SOL-USDT',symbol:'SOL/USDT',status:'ok',price:184.32,change_pct:-0.42,regime_label:'RANGE',regime_color:'#8B8F98',has_position:false}
  ];
  const originalFetch = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const url = typeof input === 'string' ? input : input.url;
    if (url === '/api/ticker') return new Response(JSON.stringify({items:demo}), {headers:{'content-type':'application/json'}});
    if (url === '/api/positions_summary') return new Response(JSON.stringify({items:[]}), {headers:{'content-type':'application/json'}});
    return originalFetch(input, init);
  };
})();
""", encoding="utf-8")
(OUT / "_headers").write_text("/*\n  X-Robots-Tag: noindex, nofollow, noarchive\n  Cache-Control: no-store\n", encoding="utf-8")
print("Built visual preview:", OUT)
