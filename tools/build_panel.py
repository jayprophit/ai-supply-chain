#!/usr/bin/env python3
"""Build the single-file offline panel and the standalone public report.

Outputs:
  dist/ascm-panel.html          self-contained interactive app (demo engine embedded)
  dist/ascm-public-report.html  standalone public report
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRONT = os.path.join(ROOT, "frontend")
DIST = os.path.join(ROOT, "dist")


def read(name: str) -> str:
    with open(os.path.join(FRONT, name), "r", encoding="utf-8") as fh:
        return fh.read()


def build_panel() -> str:
    css = read("styles.css")
    parts = [
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">",
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1, viewport-fit=cover\">",
        "<meta name=\"theme-color\" content=\"#060a13\">",
        "<title>ASCM — AI Supply Chain Management System</title>",
        "<style>", css, "</style></head><body><div id=\"app\"></div>",
        "<script>window.ASCM_DEMO = true;</script>",
    ]
    for script in ("report.js", "demo-data.js", "demo-backend.js", "demo-commerce.js", "core.js", "views-main.js", "views-ops.js", "views-commerce.js", "views-contracts.js", "views-recommerce.js", "app.js"):
        parts.append("<script>\n" + read(script) + "\n</script>")
    parts.append("</body></html>")
    return "".join(parts)


def build_report() -> str:
    css = read("styles.css")
    report_js = read("report.js")
    extra_css = """
body { padding: 0; }
.rp-wrap { max-width: 880px; margin: 0 auto; padding: 22px 16px 60px; }
.rp-top { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; margin-bottom: 16px; }
.rp-top h1 { font-size: 28px; margin: 6px 0 4px; letter-spacing: -0.03em; line-height: 1.1; }
.rp-top p { margin: 0; color: var(--muted); font-size: 13.5px; }
.rp-meta { display: flex; flex-wrap: wrap; gap: 8px; margin: 14px 0 6px; }
.rp-hero { padding: 22px; border-radius: 24px; background: linear-gradient(150deg, rgba(34,211,238,.16), rgba(139,92,246,.12) 48%, rgba(15,24,41,.6) 82%), var(--surface); border: 1px solid rgba(34,211,238,.25); margin-bottom: 16px; }
.rp-hero h1 { font-size: 30px; margin: 6px 0 8px; letter-spacing: -0.035em; line-height: 1.08; }
.rp-toc { position: sticky; top: 0; z-index: 5; display: flex; gap: 6px; overflow-x: auto; padding: 10px 0; background: rgba(6,10,19,.86); backdrop-filter: blur(12px); -webkit-backdrop-filter: blur(12px); scrollbar-width: none; margin-bottom: 4px; }
.rp-toc::-webkit-scrollbar { display: none; }
.rp-toc a { flex: none; font-size: 11px; padding: 5px 10px; border-radius: 99px; border: 1px solid var(--line); color: var(--muted); background: rgba(255,255,255,.03); }
.rp-section { margin-top: 16px; padding: 20px 18px; }
.rp-section h2 { margin-top: 0; font-size: 19px; }
.rp-foot { margin-top: 22px; text-align: center; color: var(--faint); font-size: 11px; }
@media print {
  body { background: #fff !important; color: #111; }
  .rp-toc, .print-btn { display: none !important; }
  .card, .rp-hero { box-shadow: none !important; border-color: #ccc !important; background: #fff !important; }
  .report-body { color: #222; } .report-body h2, .report-body h3, .report-body strong { color: #000; }
  .report-callout { background: #f2f6fa; color: #222; }
  .pill { border-color: #bbb; color: #333 !important; background: #eee !important; }
  code { background: #eee !important; color: #111 !important; }
}
"""
    return (
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
        "<title>AI Supply Chain Management System — Public Report</title>"
        "<meta name=\"description\" content=\"Public report: AI Supply Chain Management System — explainable procurement, reverse auctions, inventory replenishment, logistics, robotics and digital twin, built for the Genesis platform.\">"
        "<style>" + css + extra_css + "</style></head><body><div class=\"rp-wrap\" id=\"report\"></div>"
        "<script>" + report_js + "</script>"
        "<script>\n(function(){var R=window.ASCM_REPORT;var el=document.getElementById('report');"
        "var toc=R.sections.map(function(s){return '<a href=\"#rp-'+s.id+'\">'+s.title+'</a>';}).join('');"
        "var secs=R.sections.map(function(s){return '<section class=\"card rp-section\" id=\"rp-'+s.id+'\"><h2>'+s.title+'</h2>'+s.html+'</section>';}).join('');"
        "el.innerHTML='<div class=\"rp-top\"><div><div class=\"eyebrow\">Public report · '+R.published+'</div><h1>'+R.title+'</h1><p>'+R.subtitle+'</p></div><button class=\"btn sm ghost print-btn\" onclick=\"window.print()\">Print / PDF</button></div>'"
        "+'<div class=\"rp-hero\"><div class=\"eyebrow violet\">AI Supply Chain Management System · v'+R.version+'</div><h1>'+R.title+'</h1><p style=\"color:#b6c4dd;font-size:14px;max-width:62ch;margin:0\">'+R.subtitle+'</p>"
        "+'<div class=\"row wrap gap-6\" style=\"margin-top:14px\"><span class=\"pill ok\"><i></i>Full-stack build</span><span class=\"pill cyan\"><i></i>206 tests passing</span><span class=\"pill violet\"><i></i>86 REST endpoints</span><span class=\"pill\"><i></i>Zero third-party dependencies</span></div></div>'"
        "+'<nav class=\"rp-toc\">'+toc+'</nav><div class=\"report-body\">'+secs+'</div>'"
        "+'<div class=\"rp-foot\">Generated "+datetime.now(timezone.utc).strftime("%d %b %Y")+" · '+R.title+' v'+R.version+' · Public-facing summary — not legal advice.</div>';"
        "})();\n</script></body></html>"
    )


def main():
    os.makedirs(DIST, exist_ok=True)
    panel = build_panel()
    report = build_report()
    panel_path = os.path.join(DIST, "ascm-panel.html")
    report_path = os.path.join(DIST, "ascm-public-report.html")
    with open(panel_path, "w", encoding="utf-8") as fh:
        fh.write(panel)
    with open(report_path, "w", encoding="utf-8") as fh:
        fh.write(report)
    meta = {
        "built_at": datetime.now(timezone.utc).isoformat(),
        "panel_bytes": len(panel.encode("utf-8")),
        "report_bytes": len(report.encode("utf-8")),
        "panel_path": panel_path,
        "report_path": report_path,
    }
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
