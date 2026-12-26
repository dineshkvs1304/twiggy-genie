"""Build a portable dashboard from one completed evaluation and its follow-ups."""
from collections import Counter
from html import escape
import json
import os

from check_catalogue_gaps import audit
from evaluate_genie import OUT, STORES, DISHES


def render(cases, report, decisions, recovery):
    metrics = report["summary"]
    counts = Counter(decisions)
    rows = []
    by_id = {entry["id"]: entry for entry in recovery}
    for case, observed, decision in zip(cases, report["cases"], decisions, strict=True):
        gap = audit(case)
        followup = by_id.get(case["id"], {})
        rows.append(dict(id=case["id"], city=case["profile"]["city"], request=case["text"],
                         result=observed["outcome"], decision=decision,
                         eligible=gap["eligible_rows"] if gap else None,
                         follow_up=followup.get("follow_up", ""),
                         availability=followup.get("availability", {})))
    catalogue = dict(restaurants=len(STORES), dishes=len(DISHES),
                     cities=len({s["city"] for s in STORES.values()}),
                     closed=sum(not s["is_open"] for s in STORES.values()),
                     distinct_requests=len({c["text"] for c in cases}))
    revision = os.environ.get("GITHUB_SHA", "local")[:10]
    source = "Hosted" if OUT.name == "hosted.json" else "Simulator"
    bundle = dict(revision=revision, source=source, catalogue=catalogue,
                  original=metrics, decisions=dict(counts), cases=rows)
    OUT.with_name("quality.json").write_text(json.dumps(bundle, indent=2) + "\n", encoding="utf-8")

    total = len(rows)
    passed = metrics["passed"]
    reviewed = total - counts["failure"]
    cards = [("Original passes", f"{passed}/{total}"), ("Decision checks", f"{reviewed}/{total}"),
             ("Violation cases", metrics["violation_cases"]), ("Verified follow-ups", len(recovery))]
    tiles = "".join(f"<section>{name}<strong>{value}</strong></section>" for name, value in cards)
    table = []
    for row in rows:
        cells = [row[k] for k in ("id", "city", "request", "result", "decision", "eligible", "follow_up")]
        info = row["availability"]
        if info:
            reasons = [code.lower().replace("_", " ") for code in info["reasons"]]
            if "BUDGET_LIMIT" in info["reasons"]:
                cost = info["minimum_total"] or info["alternative_minimum"]
                label = "matching" if info["minimum_total"] else "alternative"
                reasons.append(f"minimum {label} cost ₹{cost} against ₹{info['available']} available")
            cells[-1] = ". ".join([", ".join(reasons).capitalize(), cells[-1]])
        table.append('<tr data-kind="' + escape(row["decision"]) + '">' +
                     "".join(f"<td>{escape(str(cell)) if cell is not None else '—'}</td>" for cell in cells) + "</tr>")
    options = "".join(f"<option>{escape(label)}</option>" for label in sorted(counts))
    estimate = metrics.get("estimated_model_cost_usd")
    cost = f"${estimate:.6f}" if estimate is not None else "unknown"
    html = f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Twiggy | Evaluation report</title>
<style>
body{{font:16px/1.5 system-ui;color:#172e2b;background:#faf9f5;margin:4vw auto;padding:0 4vw;max-width:1200px}}
h1{{letter-spacing:-.04em;font-size:clamp(28px,4vw,48px);line-height:1.1;margin:.4em 0}}
header{{color:#a1330d;font-weight:700}}article{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}}
section{{padding:18px;background:#143e38;color:white;border-radius:14px}}strong{{display:block;font-size:32px}}
div{{overflow:auto;margin:1em 0}}table{{border-collapse:collapse;background:white;width:100%;font-size:14px}}
th,td{{text-align:left;padding:12px;border-bottom:1px solid #dde2da;vertical-align:top}}th{{background:#e8eee9}}
tr[data-kind="failure"]{{background:#ffe1d8}}select{{font:inherit;padding:6px;border-radius:6px}}
</style><header>TWIGGY / {source} · {escape(revision)}</header><h1>Ordering decisions</h1>
<p>{catalogue['restaurants']} restaurants · {catalogue['closed']} closed · {catalogue['dishes']:,} dishes ·
{catalogue['cities']} cities · {catalogue['distinct_requests']} distinct prompts across {total} tasks</p>
<article>{tiles}</article>
<p>Decision checks include appropriate refusals and verified recovery. A follow-up never changes the original score.
These are project checks. The organisers’ hidden tests are separate.</p>
<p>Mean {metrics['mean_tool_calls']} tools per task · Mean {metrics['mean_ms']} ms · P95 {metrics['p95_ms']} ms · Estimated model cost {cost}</p>
<label>Show <select onchange="for(const r of document.querySelectorAll('tbody tr')) r.hidden=!!this.value &amp;&amp; r.dataset.kind!==this.value">
<option value="">All decisions</option>{options}</select></label>
<div><table><thead><tr><th>ID</th><th>City</th><th>Request</th><th>Original</th><th>Decision</th>
<th>Eligible matches*</th><th>Follow-up</th></tr></thead><tbody>{''.join(table)}</tbody></table></div>
<p>* Counts are shown for named restaurants, biryani and dessert requests. A dash means no count was calculated.</p></html>"""
    OUT.with_name("quality.html").write_text(html, encoding="utf-8")
    if path := os.getenv("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as summary:
            print("\n### Catalogue gaps\n\nCase | City | Request | Eligible matches | Original result\n---|---|---|---:|---", file=summary)
            for row in rows:
                if row["result"] != "pass":
                    print(" | ".join(str(row[k]) for k in ("id", "city", "request", "eligible", "result")), file=summary)
