#!/usr/bin/env python3
"""Read every conversation in the given folders and turn them into one numbered file.

Handles Timeless transcripts ("שם (278.03): טקסט"), [MM:SS] transcripts, plain "שם: טקסט",
and WhatsApp chat exports (Android "15/12/2026, 10:23 - שם: טקסט" and iOS "[15.12.2026, 10:23:45] שם: טקסט").

Every line gets an ID (C03-L12). The quotes in the report are checked against these lines by
verify_count.py - so the IDs come from here, not from reading.

Usage:
  python3 prep_calls.py --seller "נועה" --out <work-dir> calls/ [whatsapp/ ...]
  --seller can hold several names, comma separated ("נועה,Host").
Writes <work-dir>/calls.json + <work-dir>/calls.txt and prints a coverage report.
"""
import argparse, json, re, sys
from pathlib import Path

INVIS = re.compile(r"[‎‏‪-‮⁦-⁩﻿]")
TIMELESS = re.compile(r"^(?P<who>[^()\n]{1,40}?)\s*\((?P<sec>\d+(?:\.\d+)?)\)\s*:\s*(?P<text>.*)$")
MMSS = re.compile(r"^\[(?P<a>\d{1,2}):(?P<b>\d{2})(?::(?P<c>\d{2}))?\]\s*(?P<who>[^:\n]{1,40}?)\s*:\s*(?P<text>.*)$")
WA_ANDROID = re.compile(r"^(?P<d>\d{1,2})[./](?P<m>\d{1,2})[./](?P<y>\d{2,4}),?\s+(?P<hm>\d{1,2}:\d{2})\s*-\s*(?P<who>[^:\n]{1,50}?)\s*:\s*(?P<text>.*)$")
WA_IOS = re.compile(r"^\[(?P<d>\d{1,2})[./](?P<m>\d{1,2})[./](?P<y>\d{2,4}),?\s+(?P<hm>\d{1,2}:\d{2})(?::\d{2})?\]\s*(?P<who>[^:\n]{1,50}?)\s*:\s*(?P<text>.*)$")
PLAIN = re.compile(r"^(?P<who>[^:\n\[\]()]{1,30}?)\s*:\s*(?P<text>.+)$")
DATE_IN_NAME = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
SKIP_WA = ("<Media omitted>", "<המדיה הושמטה>", "Messages and calls are end-to-end encrypted",
           "ההודעות והשיחות מוצפנות")


def parse(path: Path):
    raw = INVIS.sub("", path.read_text(encoding="utf-8", errors="replace"))
    lines, header, fmt = [], [], None
    for ln in raw.splitlines():
        s = ln.strip()
        if not s:
            continue
        m = None
        for name, rx in (("whatsapp", WA_ANDROID), ("whatsapp", WA_IOS), ("timeless", TIMELESS), ("mmss", MMSS)):
            m = rx.match(s)
            if m:
                fmt = fmt or name
                break
        if m:
            g = m.groupdict()
            if "sec" in g and g.get("sec"):
                sec = int(float(g["sec"]))
                t = f"{sec // 60:02d}:{sec % 60:02d}"
            elif g.get("a") is not None:
                t = f"{int(g['a']):02d}:{g['b']}" if not g.get("c") else f"{g['a']}:{g['b']}:{g['c']}"
            else:
                t = f"{int(g['d']):02d}/{int(g['m']):02d} {g['hm']}"
            text = g["text"].strip()
            if any(k in text for k in SKIP_WA) or not text:
                continue
            lines.append({"who": g["who"].strip(), "t": t, "text": text})
            continue
        if not lines:
            pm = PLAIN.match(s)
            if pm and fmt in (None, "plain") and not s.startswith(("תמלול", "(")):
                fmt = "plain"
                lines.append({"who": pm["who"].strip(), "t": "", "text": pm["text"].strip()})
            else:
                header.append(s)
        elif fmt == "plain" and PLAIN.match(s):
            pm = PLAIN.match(s)
            lines.append({"who": pm["who"].strip(), "t": "", "text": pm["text"].strip()})
        else:
            lines[-1]["text"] += " " + s  # continuation of a multi-line message
    return fmt, header, lines


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seller", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("folders", nargs="+")
    a = ap.parse_args()
    sellers = [x.strip() for x in a.seller.split(",") if x.strip()]
    files = []
    for f in a.folders:
        p = Path(f)
        files += sorted(p.glob("*.txt")) if p.is_dir() else [p]
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    convs, problems = [], []
    for i, fp in enumerate(files, 1):
        fmt, header, lines = parse(fp)
        cid = f"C{i:02d}"
        for n, l in enumerate(lines, 1):
            l["id"] = f"{cid}-L{n}"
            l["role"] = "seller" if any(s in l["who"] for s in sellers) else "client"
        clients = sorted({l["who"] for l in lines if l["role"] == "client"})
        dm = DATE_IN_NAME.search(fp.name)
        conv = {"id": cid, "file": str(fp), "source": "whatsapp" if fmt == "whatsapp" else "call",
                "format": fmt or "unknown", "date": "-".join(dm.groups()) if dm else "",
                "title": (header[0] if header else fp.stem), "clients": clients, "lines": lines}
        if not lines:
            problems.append(f"{fp.name}: לא זוהה פורמט, 0 שורות")
        elif not any(l["role"] == "seller" for l in lines):
            problems.append(f"{fp.name}: אף שורה של המוכר ({a.seller}) - לבדוק את השם בתמלול")
        elif not clients:
            problems.append(f"{fp.name}: אין שורות של הלקוח")
        convs.append(conv)
    (out / "calls.json").write_text(json.dumps(convs, ensure_ascii=False, indent=1), encoding="utf-8")
    with open(out / "calls.txt", "w", encoding="utf-8") as w:
        for c in convs:
            kind = "וואטסאפ" if c["source"] == "whatsapp" else "שיחה"
            w.write(f"\n=== {c['id']} | {c['date']} | {c['title']} | {kind} | לקוח: {', '.join(c['clients'])}\n")
            for l in c["lines"]:
                tag = "מוכר" if l["role"] == "seller" else "לקוח"
                w.write(f"{l['id']} [{l['t']}] {l['who']} ({tag}): {l['text']}\n")
    calls = sum(1 for c in convs if c["source"] == "call")
    wa = len(convs) - calls
    print(f"כיסוי: {len(files)} קבצים · {len(convs) - len(problems)} נקראו תקין · {calls} שיחות · {wa} צ'אטים · "
          f"{sum(len(c['lines']) for c in convs)} שורות")
    for p in problems:
        print("⚠️ " + p)
    print(f"נכתב: {out / 'calls.json'} · {out / 'calls.txt'}")


if __name__ == "__main__":
    main()
