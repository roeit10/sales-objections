#!/usr/bin/env python3
"""Build the one-page "next to the phone" sheet from sheet.json + the ranking numbers.

The numbers (in how many conversations) are taken from ranking.json, never from sheet.json,
so the sheet cannot show a count the code did not produce.

Usage: python3 build_sheet.py <work>/sheet.json <work>/ranking.json [context/sales-theme.json] <out.html>
"""
import html, json, sys
from pathlib import Path

args = sys.argv[1:]
sheet = json.loads(Path(args[0]).read_text(encoding="utf-8"))
rank = json.loads(Path(args[1]).read_text(encoding="utf-8"))
theme = json.loads(Path(args[2]).read_text(encoding="utf-8")) if len(args) == 4 and Path(args[2]).exists() else {}
out = Path(args[-1])
tpl = (Path(__file__).parent.parent / "templates" / "sheet-template.html").read_text(encoding="utf-8")

counts = {r["category"]: r["conversations"] for r in rank["ranking"]}
n = rank["n_conversations"]
e = html.escape
cards = []
for it in sheet["items"]:
    c = counts.get(it["category"])
    if c is None:
        sys.exit(f"❌ הקטגוריה '{it['category']}' לא קיימת ב-ranking.json")
    pct = round(100 * c / n)
    cards.append(f"""
  <div class="card">
    <div class="head"><span class="cat">{e(it['category'])}</span><span class="count">{c} מתוך {n} שיחות</span></div>
    <div class="bar"><i style="width:{pct}%"></i></div>
    <div class="said">הם אומרים: <q>{e(it['quote'])}</q></div>
    <div class="steps">
      <div><b>1. מכירים</b> {e(it['acknowledge'])}</div>
      <div><b>2. שואלים</b> {e(it['ask'])}</div>
      <div><b>3. עונים</b> {e(it['answer'])}</div>
      <div><b>4. בודקים</b> {e(it.get('check', 'זה עונה על מה שהטריד אותך?'))}</div>
    </div>
  </div>""")

repl = {
    "{{BRAND}}": e(theme.get("brand", sheet.get("brand", ""))),
    "{{TITLE}}": e(sheet.get("title", "דף התנגדויות - ליד הטלפון")),
    "{{SUB}}": e(f"{n} שיחות · {sheet.get('period', '')}"),
    "{{CARDS}}": "\n".join(cards),
    "{{EARLY}}": e(sheet.get("early", "")),
    "{{PRIMARY}}": theme.get("primary", "#3F5B3A"),
    "{{PRIMARY_INK}}": theme.get("primary_ink", "#FFFFFF"),
    "{{PAPER}}": theme.get("paper", "#F3EFE6"),
    "{{INK}}": theme.get("ink", "#1E1E1C"),
    "{{FONT}}": theme.get("font", "'Assistant', 'Arial', sans-serif"),
    "{{FONT_QUERY}}": theme.get("font_query", "Assistant:wght@400;600;700;800"),
}
for k, v in repl.items():
    tpl = tpl.replace(k, v)
out.write_text(tpl, encoding="utf-8")
print(f"נכתב: {out} · {len(cards)} התנגדויות")
