#!/usr/bin/env python3
"""Check every quote against the conversation and count - so the numbers come from code, not from the model.

Input:  calls.json (prep_calls.py) + findings.json (written by Claude, schema in references/findings.md)
Output: ranking.json + ranking.md in the same folder as findings.json, and a report to the terminal.

Rules:
- a quote must appear word for word (ignoring punctuation and spaces) in the line it points to,
  or in another line of the same conversation (then the line is corrected and reported).
- objection / question / pain quotes must be the CLIENT's words; reply quotes must be the SELLER's.
- counting = number of different conversations, never number of mentions.
- 3+ conversations = pattern. 1-2 = watchlist. (With fewer than 8 conversations: 2+ = pattern.)

Exit code 1 if any quote was rejected - fix findings.json and run again.

Usage: python3 verify_count.py <work>/calls.json <work>/findings.json [--previous <old ranking.json>]
"""
import argparse, json, re, sys
from collections import defaultdict
from pathlib import Path

CATEGORIES = ["אמון", "מחיר", "תזמון", "סמכות", "חלופה", "מסתדר ככה", "אחר"]
KINDS = {"objection", "question", "pain"}
AFTER = {"moved_forward", "stalled", "unknown"}
PUNCT = re.compile(r"[\"'״׳`“”‘’.,!?;:()\[\]\-–—…]")


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", PUNCT.sub(" ", s)).strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("calls"); ap.add_argument("findings"); ap.add_argument("--previous")
    a = ap.parse_args()
    convs = {c["id"]: c for c in json.loads(Path(a.calls).read_text(encoding="utf-8"))}
    data = json.loads(Path(a.findings).read_text(encoding="utf-8"))
    items = data.get("items", [])
    outdir = Path(a.findings).parent
    n_conv = len(convs)
    min_pattern = 3 if n_conv >= 8 else 2

    def locate(conv, line_id, quote, role):
        q = norm(quote)
        if len(q.split()) < 3:
            return None, "ציטוט קצר מ-3 מילים"
        lines = conv["lines"]
        byid = {l["id"]: l for l in lines}
        l = byid.get(line_id)
        if l and q in norm(l["text"]):
            return l, None if l["role"] == role else f"השורה של ה{'מוכר' if l['role']=='seller' else 'לקוח'}, לא של ה{'מוכר' if role=='seller' else 'לקוח'}"
        for l2 in lines:
            if q in norm(l2["text"]) and l2["role"] == role:
                return l2, f"תוקן: השורה הנכונה {l2['id']}"
        return None, "לא נמצא בשיחה מילה במילה"

    rejected, fixed, ok = [], [], []
    for it in items:
        conv = convs.get(it.get("conv"))
        tag = f"{it.get('conv')} {it.get('line')}"
        if not conv:
            rejected.append((tag, it.get("quote", ""), "אין שיחה כזאת")); continue
        if it.get("kind") not in KINDS:
            rejected.append((tag, it.get("quote", ""), f"kind לא חוקי: {it.get('kind')}")); continue
        if it["kind"] == "objection" and it.get("category") not in CATEGORIES:
            rejected.append((tag, it.get("quote", ""), f"קטגוריה לא מהרשימה: {it.get('category')}")); continue
        if it.get("real_category") and it["real_category"] not in CATEGORIES:
            rejected.append((tag, it.get("quote", ""), f"real_category לא מהרשימה: {it['real_category']}")); continue
        l, msg = locate(conv, it.get("line"), it.get("quote", ""), "client")
        if l is None or (msg and not msg.startswith("תוקן")):
            rejected.append((tag, it.get("quote", ""), msg)); continue
        if msg:
            fixed.append((tag, msg)); it["line"] = l["id"]
        it["t"] = l["t"]; it["who"] = l["who"]
        if it.get("reply_quote"):
            r, rmsg = locate(conv, it.get("reply_line"), it["reply_quote"], "seller")
            if r is None or (rmsg and not rmsg.startswith("תוקן")):
                rejected.append((f"{it['conv']} {it.get('reply_line')} (תשובת המוכר)", it["reply_quote"], rmsg)); continue
            if rmsg:
                fixed.append((f"{it['conv']} תשובה", rmsg)); it["reply_line"] = r["id"]
        if it.get("after", "unknown") not in AFTER:
            it["after"] = "unknown"
        if it.get("context_ok") is False:
            continue  # failed the context check - not counted
        ok.append(it)

    # ---- counting (distinct conversations) ----
    obj = defaultdict(set); real = defaultdict(lambda: defaultdict(set))
    qs = defaultdict(set); pains = defaultdict(set)
    worked = defaultdict(list); failed = defaultdict(list); quotes = defaultdict(list)
    for it in ok:
        if it["kind"] == "objection":
            c = it["category"]; obj[c].add(it["conv"])
            quotes[c].append({k: it.get(k) for k in ("conv", "line", "t", "who", "quote", "real_category")})
            if it.get("real_category") and it["real_category"] != c:
                real[c][it["real_category"]].add(it["conv"])
            if it.get("reply_quote"):
                rec = {"conv": it["conv"], "line": it.get("reply_line"), "reply": it["reply_quote"], "objection": it["quote"]}
                (worked if it["after"] == "moved_forward" else failed if it["after"] == "stalled" else defaultdict(list))[c].append(rec)
        elif it["kind"] == "question":
            qs[it.get("topic") or it["quote"]].add(it["conv"])
        else:
            pains[it.get("topic") or it["quote"]].add(it["conv"])

    ranking = []
    for c in sorted(obj, key=lambda k: (-len(obj[k]), CATEGORIES.index(k))):
        n = len(obj[c])
        ranking.append({"category": c, "conversations": n, "conv_ids": sorted(obj[c]),
                        "status": "pattern" if n >= min_pattern else "watchlist",
                        "real_reason": {k: len(v) for k, v in real[c].items()},
                        "worked": worked[c], "stalled": failed[c], "quotes": quotes[c]})
    outcomes = defaultdict(int)
    for c in data.get("conversations", []):
        outcomes[c.get("outcome", "open")] += 1
    prev = {}
    if a.previous and Path(a.previous).exists():
        prev = {r["category"]: r["conversations"] for r in json.loads(Path(a.previous).read_text(encoding="utf-8"))["ranking"]}
    result = {"n_conversations": n_conv, "n_calls": sum(1 for c in convs.values() if c["source"] == "call"),
              "n_whatsapp": sum(1 for c in convs.values() if c["source"] == "whatsapp"),
              "min_pattern": min_pattern, "outcomes": dict(outcomes), "ranking": ranking,
              "questions": sorted(({"topic": k, "conversations": len(v)} for k, v in qs.items()), key=lambda x: -x["conversations"]),
              "pains": sorted(({"topic": k, "conversations": len(v)} for k, v in pains.items()), key=lambda x: -x["conversations"]),
              "previous": prev}
    (outdir / "ranking.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")

    md = [f"# דירוג התנגדויות - {n_conv} שיחות ({result['n_calls']} שיחות, {result['n_whatsapp']} צ'אטים)", "",
          "| # | התנגדות | בכמה שיחות | מצב | הסיבה האמיתית (סוף המשפט) | תשובות שקידמו / נתקעו |", "|---|---|---|---|---|---|"]
    for i, r in enumerate(ranking, 1):
        rr = ", ".join(f"{k}: {v}" for k, v in r["real_reason"].items()) or "-"
        ch = ""
        if r["category"] in prev:
            d = r["conversations"] - prev[r["category"]]
            ch = f" ({'+' if d > 0 else ''}{d} מהפעם הקודמת)" if d else " (ללא שינוי)"
        md.append(f"| {i} | {r['category']} | {r['conversations']} מתוך {n_conv}{ch} | "
                  f"{'דפוס' if r['status']=='pattern' else 'למעקב'} | {rr} | {len(r['worked'])} / {len(r['stalled'])} |")
    md += ["", "## שאלות שחוזרות (לא התנגדויות)"] + [f"- {q['topic']} - {q['conversations']} שיחות" for q in result["questions"]]
    (outdir / "ranking.md").write_text("\n".join(md) + "\n", encoding="utf-8")

    print(f"נבדקו {len(items)} ממצאים: {len(ok)} תקינים · {len(fixed)} שורות תוקנו · {len(rejected)} נדחו")
    for t, m in fixed:
        print(f"  ↻ {t}: {m}")
    for t, q, m in rejected:
        print(f"  ❌ {t}: \"{q[:60]}\" - {m}")
    print("\n" + "\n".join(md[:3 + len(ranking)]))
    print(f"\nנכתב: {outdir / 'ranking.json'} · {outdir / 'ranking.md'}")
    sys.exit(1 if rejected else 0)


if __name__ == "__main__":
    main()
