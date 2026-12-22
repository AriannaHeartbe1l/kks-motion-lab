"""Small text and self-contained HTML reports, with no external resources."""

from html import escape
from .validation import dump


def text_report(report):
    if report["schema"] not in ("kks-scan-1", "kks-comparison-1"):
        return dump(report).rstrip()
    comparison = "regressed" in report
    peak = report["peakFrame"]
    lines = [f"{report['clip']} | {report['outfit']} | {report['pair']} | {report['stage']}",
             f"{report['affected']} / {report['samples']} samples with crossings",
             "No crossings observed" if peak is None else
             f"Peak: {report['peakPairs']} pair(s) at frame {peak}"]
    if report.get("incomplete"):
        lines.append("Incomplete: degenerate triangles skipped. See --json.")
    if comparison:
        lines.append("Improved frames: " + (", ".join(map(str, report["improved"])) or "none"))
        lines.append("Regressed frames: " + (", ".join(map(str, report["regressed"])) or "none"))
    lines.append("   Frame    Before    After    Delta" if comparison else "   Frame    Pairs")
    for row in report["frames"]:
        if comparison:
            lines.append(f"{row['frame']:8} {row['before']:9} {row['pairs']:8} {row['delta']:+8}")
        else:
            lines.append(f"{row['frame']:8} {row['pairs']:8}")
    return "\n".join(lines)


CSS = """
:root{color-scheme:light;--ink:#132c36;--muted:#4a626d;--green:#096757;--red:#ad3621}
*{box-sizing:border-box}body{margin:0;color:var(--ink);background:#f4f7f6;
font:16px/1.55 system-ui,sans-serif}main{max-width:960px;padding:40px 20px;margin:auto}
header{border-top:4px solid var(--green);padding-top:16px}header b{letter-spacing:.13em;
font-size:.76rem;color:var(--green)}h1{font-size:clamp(1.7rem,5vw,2.8rem);line-height:1.1;
margin:20px 0 8px;overflow-wrap:anywhere}p{color:var(--muted);overflow-wrap:anywhere}
section{background:white;box-shadow:0 1px 4px #132c3614;padding:18px;margin:22px 0;
border-radius:12px;overflow:auto}table{border-collapse:collapse;width:100%;white-space:nowrap;
font-variant-numeric:tabular-nums}td,th{border-bottom:1px solid #dce7e5;text-align:right;padding:10px}
th{font-size:.85rem;color:var(--muted)}td:first-child,th:first-child{text-align:left}
.pos{color:var(--red);font-weight:650}.neg{color:var(--green);font-weight:650}
meter{width:105px;margin-right:10px;accent-color:var(--green)}small{color:var(--muted)}
footer{border-top:1px solid #c8d6d4;padding-top:18px;font-size:.9rem;color:var(--muted)}
"""


def html_report(report):
    is_compare = "regressed" in report
    peak = report["peakFrame"]
    title = escape(report["clip"]) + " · " + escape(report["pair"])
    details = " / ".join(escape(report[k]) for k in ("outfit", "stage"))
    headline = f"{report['affected']} of {report['samples']} sampled frames with crossings"
    if peak is not None:
        headline += f" · Peak of {report['peakPairs']} at frame {peak}"
    columns = ["Frame", "Before", "After", "Δ", "Change"] if is_compare else [
        "Frame", "Pairs", "Body faces", "Garment faces", "Skipped"]
    limit = max(1, report["peakPairs"], *(row.get("before", 0) for row in report["frames"]))
    rows = []
    for row in report["frames"]:
        n = row["pairs"]
        bar = f'<meter min="0" max="{limit}" value="{n}"></meter>{n}'
        if is_compare:
            delta = row["delta"]
            style, status = (("pos", "Increased") if delta > 0 else
                             ("neg", "Decreased") if delta < 0 else ("", "Unchanged"))
            cells = [row["frame"], row["before"], bar, f"{delta:+}",
                     f'<span class="{style}">{status}</span>']
        else:
            cells = [row["frame"], bar, row["bodyFaces"], row["garmentFaces"],
                     sum(row["skippedDegenerate"].values())]
        pairs = ", ".join(f"{i}/{j}" for i, j in row["examples"]) or "—"
        rows.append("<tr>" + "".join(f"<td>{v}</td>" for v in cells + [pairs]) + "</tr>")
    headers = "".join(f'<th scope="col">{h}</th>' for h in columns + ["Example face IDs"])
    alert = ""
    if report.get("incomplete"):
        alert = '<p class="pos">Incomplete coverage. Degenerate triangles were skipped.</p>'
    if is_compare and report["regressed"]:
        alert = '<p class="pos">Check frames ' + ", ".join(map(str, report["regressed"])) + ".</p>"
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>{title} | KKS Motion Lab</title><style>{CSS}</style></head>
<body><main><header><b>KKS MOTION LAB &nbsp; / &nbsp; MESH REVIEW</b>
<h1>{title}</h1><p>{details} / {report['fps']} fps</p></header>
<section><strong>{headline}</strong>{alert}
<table><thead><tr>{headers}</tr></thead><tbody>{''.join(rows)}</tbody></table></section>
<footer>Original frame numbers. Face IDs are zero-based body/garment pairs.
Only proper crossings at the listed samples count. Check neighboring frames and
return to rest in the main game before accepting a revision.</footer></main></body></html>
"""
