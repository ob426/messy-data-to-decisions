"""Generate a self-contained static decision dashboard (dashboard/index.html).

No external libraries, fonts or CDNs: plain HTML, CSS and inline SVG, so the
file opens anywhere, offline. Light and dark mode follow the operating system,
with a toggle that overrides it.
"""
from __future__ import annotations

import math
from html import escape

import pandas as pd

from . import config
from .figures import cohort_matrix


def gbp(x: float, dp: int = 0) -> str:
    return f"£{x:,.{dp}f}"


def e(x) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "&ndash;"
    return escape(str(x))


# ---------------------------------------------------------------- pieces
def kpi(label: str, value: str, sub: str, lineage: str) -> str:
    return f"""
      <article class="kpi">
        <h3>{label}</h3>
        <p class="kpi-value">{value}</p>
        <p class="kpi-sub">{sub}</p>
        <p class="lineage"><span class="lin-tag">Lineage</span> {lineage}</p>
      </article>"""


def heatmap_svg(cohort: pd.DataFrame) -> str:
    m = cohort_matrix(cohort)
    sizes = cohort.drop_duplicates("cohort").set_index("cohort")["cohort_size"]
    cw, ch, left, top = 40, 20, 112, 26
    w, h = left + cw * m.shape[1] + 4, top + ch * len(m) + 34
    parts = [f'<svg viewBox="0 0 {w} {h}" width="100%" role="img" aria-labelledby="hm-title hm-desc" class="chart heatmap">',
             '<title id="hm-title">Cohort retention heatmap</title>',
             '<desc id="hm-desc">Rows are first-lesson months, columns are months since the first lesson, '
             'and each cell shows the percentage of the cohort still taking lessons. '
             'The same numbers are available in the table below the chart.</desc>']
    for j, col in enumerate(m.columns):
        parts.append(f'<text x="{left + j * cw + cw / 2}" y="{top - 9}" class="ax" text-anchor="middle">{col}</text>')
    for i, (cohort_label, row) in enumerate(m.iterrows()):
        y = top + i * ch
        parts.append(f'<text x="{left - 8}" y="{y + ch / 2 + 4}" class="ax" text-anchor="end">'
                     f'{cohort_label} <tspan class="muted">n={sizes[cohort_label]}</tspan></text>')
        for j, v in enumerate(row):
            if pd.isna(v):
                continue
            b = min(9, int(v // 10))
            x = left + j * cw
            parts.append(
                f'<g class="cell"><title>{cohort_label}, month {m.columns[j]}: {v:.0f}% still active '
                f'(cohort of {sizes[cohort_label]})</title>'
                f'<rect x="{x + 1}" y="{y + 1}" width="{cw - 2}" height="{ch - 2}" rx="3" class="b{b}"/>'
                f'<text x="{x + cw / 2}" y="{y + ch / 2 + 4}" text-anchor="middle" class="v t{b}">{v:.0f}</text></g>')
    parts.append(f'<text x="{left + cw * m.shape[1] / 2}" y="{h - 6}" class="ax" text-anchor="middle">'
                 'Months since first lesson</text>')
    parts.append("</svg>")
    table_rows = "".join(
        f"<tr><th scope='row'>{c}</th>" + "".join(f"<td>{'' if pd.isna(v) else f'{v:.0f}'}</td>" for v in r) + "</tr>"
        for c, r in m.iterrows())
    table = ("<details><summary>Show the heatmap as a table</summary><div class='scroll'><table class='compact'>"
             "<caption>Retention (%) by cohort and month since first lesson</caption><thead><tr><th scope='col'>Cohort</th>"
             + "".join(f"<th scope='col'>{c}</th>" for c in m.columns) + f"</tr></thead><tbody>{table_rows}</tbody></table></div></details>")
    return "".join(parts) + table


def ticket_bars_svg(q3: pd.DataFrame) -> str:
    d = q3[q3["lens"] == "first_ticket_speed"].reset_index(drop=True)
    left, top, bw, gap, width = 168, 30, 14, 20, 560
    plot_w = width - left - 50
    h = top + len(d) * (2 * bw + gap) + 30
    parts = [f'<svg viewBox="0 0 {width} {h}" width="100%" role="img" aria-labelledby="tb-title tb-desc" class="chart">',
             '<title id="tb-title">What happens after a customer\'s first ticket</title>',
             '<desc id="tb-desc">For each group of first-ticket resolution speed, two bars: the percentage '
             'who booked again within 30 days, and the percentage still active today.</desc>']
    for k in range(0, 101, 25):
        x = left + plot_w * k / 100
        parts.append(f'<line x1="{x}" x2="{x}" y1="{top - 6}" y2="{h - 26}" class="grid"/>'
                     f'<text x="{x}" y="{h - 10}" class="ax" text-anchor="middle">{k}%</text>')
    for i, r in d.iterrows():
        y = top + i * (2 * bw + gap)
        parts.append(f'<text x="{left - 10}" y="{y + bw + 4}" class="lbl" text-anchor="end">{e(r.customer_group)}</text>'
                     f'<text x="{left - 10}" y="{y + bw + 17}" class="ax muted" text-anchor="end">n={r.customers}</text>')
        for k, (col, cls, name) in enumerate([("rebooked_within_30d_pct", "s1", "booked again within 30 days"),
                                              ("still_active_pct", "s2", "still active today")]):
            v = float(r[col])
            yy = y + k * (bw + 2)
            wv = max(2, plot_w * v / 100)
            parts.append(f'<g><title>{e(r.customer_group)}: {v:.1f}% {name}</title>'
                         f'<rect x="{left}" y="{yy}" width="{wv}" height="{bw}" rx="3" class="{cls}"/>'
                         f'<text x="{left + wv + 6}" y="{yy + bw - 3}" class="v-out">{v:.0f}%</text></g>')
    parts.append("</svg>")
    legend = ('<p class="legend"><span class="sw s1"></span>Booked again within 30 days of first ticket'
              '<span class="sw s2"></span>Still active today</p>')
    return legend + "".join(parts)


def chip(kind: str, text: str) -> str:
    icon = {"good": "&#10003;", "warn": "!", "bad": "&#215;", "info": "i"}[kind]
    return f'<span class="chip {kind}"><span aria-hidden="true">{icon}</span> {text}</span>'


def churn_table(q2: pd.DataFrame, n: int = 10) -> str:
    rows = []
    for r in q2.head(n).itertuples():
        flags = chip("bad", "open ticket") if r.open_tickets > 0 else chip("warn", "lapsed")
        rows.append(f"<tr><td class='num'>{r.contact_priority}</td><th scope='row'>{e(r.full_name)}"
                    f"<span class='sub'>{e(r.customer_id)} &middot; {e(r.phone)}</span></th>"
                    f"<td class='num'>{gbp(r.lifetime_value_gbp)}</td><td>{e(r.last_lesson)}</td>"
                    f"<td>{flags}</td><td class='reason'>{e(r.reason)}</td></tr>")
    return ("<div class='scroll'><table><caption class='sr-only'>Customers to contact this week, in priority order</caption>"
            "<thead><tr><th scope='col'>#</th><th scope='col'>Customer</th><th scope='col' class='num'>Lifetime value</th>"
            "<th scope='col'>Last lesson</th><th scope='col'>Flag</th><th scope='col'>Why they are flagged</th></tr></thead>"
            f"<tbody>{''.join(rows)}</tbody></table></div>")


def issues_table(q5: pd.DataFrame) -> str:
    rows = "".join(
        f"<tr><td class='num'>{r.issue_rank}</td><th scope='row'>{e(r.category.replace('_', ' '))}</th>"
        f"<td class='num'>{r.open_tickets}</td><td class='num'>{r.high_priority}</td>"
        f"<td class='num'>{r.avg_age_days}</td><td class='num'>{gbp(r.value_of_affected_customers_gbp)}</td>"
        f"<td>{e(r.oldest_open_ticket)}</td></tr>" for r in q5.itertuples())
    return ("<div class='scroll'><table><caption class='sr-only'>Open support tickets by category</caption><thead><tr>"
            "<th scope='col'>#</th><th scope='col'>Category</th><th scope='col' class='num'>Open</th>"
            "<th scope='col' class='num'>High priority</th><th scope='col' class='num'>Avg age (days)</th>"
            "<th scope='col' class='num'>Value of affected customers</th><th scope='col'>Oldest open ticket</th>"
            f"</tr></thead><tbody>{rows}</tbody></table></div>")


DQ_LABELS = {
    "missing_id": "Missing ID", "duplicate_id": "Duplicate ID", "no_customer_key": "No customer key",
    "date_not_iso": "Non-ISO date", "amount_missing": "Amount missing", "amount_not_numeric": "Amount not numeric",
    "status_not_canonical": "Free-text status", "exact_duplicate_rows": "Exact duplicate rows",
    "email_missing": "E-mail missing", "email_not_canonical": "E-mail not canonical", "phone_missing": "Phone missing",
    "phone_not_canonical": "Phone not canonical", "postcode_not_canonical": "Postcode not canonical",
    "consent_not_boolean": "Consent not yes/no", "category_not_canonical": "Free-text category",
    "priority_missing": "Priority missing",
}
SOURCE_FILES = {"crm": "crm_customers.csv", "bookings": "bookings_export.csv", "tickets": "support_tickets.csv"}
SOURCE_TABLES = {"crm": "customer", "bookings": "booking", "tickets": "ticket"}


def dq_table(dq: pd.DataFrame) -> str:
    out = []
    for src in ["crm", "bookings", "tickets"]:
        d = dq[dq["source"] == src]
        rows = []
        for r in d.itertuples():
            if r.before == 0 and r.after == 0:
                status = chip("good", "clean")
            elif r.after == 0:
                status = chip("good", "fixed")
            elif r.after < r.before:
                status = chip("warn", "reduced")
            else:
                status = chip("info", "made explicit")
            rows.append(f"<tr><th scope='row'>{DQ_LABELS.get(r.check, r.check)}</th>"
                        f"<td class='num'>{r.before:,}</td><td class='num'>{r.after:,}</td><td>{status}</td></tr>")
        out.append(
            f"<div class='dq-block'><h3>{SOURCE_FILES[src]} <span class='muted'>&rarr; {SOURCE_TABLES[src]}</span></h3>"
            f"<p class='muted small'>{int(d['rows_before'].iloc[0]):,} raw rows &rarr; {int(d['rows_after'].iloc[0]):,} modelled</p>"
            "<table class='compact'><thead><tr><th scope='col'>Rule</th><th scope='col' class='num'>Before</th>"
            f"<th scope='col' class='num'>After</th><th scope='col'>Status</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>")
    return "".join(out)


CSS = """
:root{color-scheme:light;--bg:#f6f7f9;--surface:#ffffff;--surface-2:#f0f2f5;--border:#e3e6eb;--text:#191919;--text-2:#5c5f66;
--accent:#1757ac;--s1:#257de0;--s2:#f47230;--good-bg:#e7f6ea;--good-fg:#0b6b1d;--warn-bg:#fff3d6;--warn-fg:#7a5200;
--bad-bg:#fde8e8;--bad-fg:#a42324;--info-bg:#e8f0fc;--info-fg:#1757ac;--grid:#e6e6e6;
--b0:#f4f8fd;--b1:#e1eefc;--b2:#cce3fd;--b3:#9dc8f7;--b4:#6aabf1;--b5:#338ced;--b6:#2370cd;--b7:#1b64be;--b8:#1757ac;--b9:#0e3d7e;
--t-lo:#191919;--t-hi:#ffffff}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])){color-scheme:dark;--bg:#111214;--surface:#1a1b1e;--surface-2:#232529;
--border:#2e3136;--text:#efefef;--text-2:#a3a7ae;--accent:#84b9f3;--s1:#338ced;--s2:#e76624;--good-bg:#12321a;--good-fg:#7ad98a;
--warn-bg:#3a2e0d;--warn-fg:#f5c860;--bad-bg:#3d1717;--bad-fg:#f39a9a;--info-bg:#15263d;--info-fg:#9dc8f7;--grid:#2e3136;
--b0:#1c2430;--b1:#1b2c44;--b2:#1a3658;--b3:#17447a;--b4:#1757ac;--b5:#1b64be;--b6:#2370cd;--b7:#338ced;--b8:#6aabf1;--b9:#9dc8f7;
--t-lo:#efefef;--t-hi:#0d1117}}
:root[data-theme="dark"]{color-scheme:dark;--bg:#111214;--surface:#1a1b1e;--surface-2:#232529;--border:#2e3136;--text:#efefef;
--text-2:#a3a7ae;--accent:#84b9f3;--s1:#338ced;--s2:#e76624;--good-bg:#12321a;--good-fg:#7ad98a;--warn-bg:#3a2e0d;--warn-fg:#f5c860;
--bad-bg:#3d1717;--bad-fg:#f39a9a;--info-bg:#15263d;--info-fg:#9dc8f7;--grid:#2e3136;
--b0:#1c2430;--b1:#1b2c44;--b2:#1a3658;--b3:#17447a;--b4:#1757ac;--b5:#1b64be;--b6:#2370cd;--b7:#338ced;--b8:#6aabf1;--b9:#9dc8f7;
--t-lo:#efefef;--t-hi:#0d1117}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif}
a{color:var(--accent)}
.skip{position:absolute;left:-999px}.skip:focus{left:12px;top:12px;background:var(--surface);padding:8px 12px;border-radius:8px;z-index:9}
:focus-visible{outline:3px solid var(--s1);outline-offset:2px}
header{background:var(--surface);border-bottom:1px solid var(--border)}
.wrap{max-width:1240px;margin:0 auto;padding:0 24px}
.top{display:flex;align-items:center;justify-content:space-between;gap:16px;padding:20px 0}
.eyebrow{margin:0;font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:var(--text-2)}
h1{margin:2px 0 0;font-size:24px;letter-spacing:-.01em}
h2{font-size:17px;margin:0 0 4px}
h3{font-size:13px;margin:0;color:var(--text-2);font-weight:600}
.banner{background:var(--warn-bg);color:var(--warn-fg);padding:8px 0;font-size:13px}
button.theme{background:var(--surface-2);color:var(--text);border:1px solid var(--border);border-radius:999px;padding:7px 14px;font:inherit;font-size:13px;cursor:pointer}
main{padding:24px 0 48px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:14px;margin-bottom:18px}
.kpi,.card{background:var(--surface);border:1px solid var(--border);border-radius:14px;padding:16px 18px}
.kpi-value{font-size:30px;font-weight:700;margin:6px 0 0;letter-spacing:-.02em;font-variant-numeric:tabular-nums}
.kpi-sub{margin:2px 0 10px;color:var(--text-2);font-size:13px}
.lineage{margin:0;padding-top:8px;border-top:1px dashed var(--border);font-size:11.5px;color:var(--text-2)}
.lin-tag{display:inline-block;font-size:10px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:var(--accent);margin-right:4px}
.grid2{display:grid;grid-template-columns:1.25fr 1fr;gap:18px;margin-bottom:18px;align-items:start}
@media (max-width:980px){.grid2{grid-template-columns:1fr}}
.card>p.lede{margin:0 0 12px;color:var(--text-2);font-size:13.5px}
.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:13.5px;font-variant-numeric:tabular-nums}
th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--border);vertical-align:top}
thead th{font-size:11.5px;text-transform:uppercase;letter-spacing:.05em;color:var(--text-2);font-weight:600;background:var(--surface-2)}
tbody th{font-weight:600}
.num{text-align:right}
.sub{display:block;font-weight:400;color:var(--text-2);font-size:12px}
td.reason{color:var(--text-2);min-width:260px}
table.compact th,table.compact td{padding:5px 8px;font-size:12.5px}
.chip{display:inline-flex;align-items:center;gap:4px;border-radius:999px;padding:1px 9px;font-size:12px;font-weight:600;white-space:nowrap}
.chip.good{background:var(--good-bg);color:var(--good-fg)}.chip.warn{background:var(--warn-bg);color:var(--warn-fg)}
.chip.bad{background:var(--bad-bg);color:var(--bad-fg)}.chip.info{background:var(--info-bg);color:var(--info-fg)}
svg.chart text{font-family:inherit}
svg .ax{font-size:11px;fill:var(--text-2)}svg .lbl{font-size:12.5px;fill:var(--text)}svg .muted{fill:var(--text-2);opacity:.8}
svg .v{font-size:10.5px;font-variant-numeric:tabular-nums}svg .v-out{font-size:11.5px;fill:var(--text)}
svg .grid{stroke:var(--grid);stroke-width:1}
svg .s1{fill:var(--s1)}svg .s2{fill:var(--s2)}
svg .cell:hover rect{stroke:var(--text);stroke-width:1.5}
""" + "".join(f"svg .b{i}{{fill:var(--b{i})}}" for i in range(10)) + "".join(
    f"svg .t{i}{{fill:var(--t-{'hi' if i >= 6 else 'lo'})}}" for i in range(10)) + """
.legend{display:flex;flex-wrap:wrap;align-items:center;gap:6px 14px;font-size:12.5px;color:var(--text-2);margin:0 0 6px}
.sw{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:-8px}.sw.s1{background:var(--s1)}.sw.s2{background:var(--s2)}
.muted{color:var(--text-2)}.small{font-size:12.5px;margin:2px 0 8px}
.dq-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:18px}
.er{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:8px 0 4px}
.er div{background:var(--surface-2);border-radius:10px;padding:10px 12px}.er b{display:block;font-size:20px}
.er span{font-size:12px;color:var(--text-2)}
details{margin-top:10px;font-size:13px}summary{cursor:pointer;color:var(--accent)}
.sr-only{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
dl.lin{display:grid;grid-template-columns:max-content 1fr;gap:6px 16px;font-size:13px;margin:0}dl.lin dt{font-weight:600}dl.lin dd{margin:0;color:var(--text-2)}
footer{color:var(--text-2);font-size:12.5px;padding:0 0 32px}
code{font-size:12px;background:var(--surface-2);padding:1px 5px;border-radius:5px}
@media print{button.theme{display:none}}
"""

JS = """
(function(){var b=document.getElementById('theme');var r=document.documentElement;
if(location.hash==='#dark'||location.hash==='#light'){r.dataset.theme=location.hash.slice(1);}
function cur(){return r.dataset.theme||(matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light');}
function label(){b.textContent=cur()==='dark'?'Switch to light mode':'Switch to dark mode';b.setAttribute('aria-pressed',cur()==='dark');}
b.addEventListener('click',function(){r.dataset.theme=cur()==='dark'?'light':'dark';label();});label();})();
"""


def build(summary: dict, dq: pd.DataFrame, answers: dict, metrics: dict) -> str:
    q2, q3, q4, q5 = (answers["02_churn_risk"], answers["03_tickets_vs_repeat_bookings"],
                      answers["04_cohort_retention"], answers["05_top_unresolved_issues"])
    s = summary
    rb = metrics["review_band"]
    fast = q3[(q3.lens == "first_ticket_speed") & (q3.customer_group == "closed within 7 days")].iloc[0]
    many = q3[(q3.lens == "ticket_volume") & (q3.customer_group == "2+ tickets")].iloc[0]
    none = q3[(q3.lens == "ticket_volume") & (q3.customer_group == "0 tickets")].iloc[0]
    slow = q3[(q3.lens == "first_ticket_speed") & (q3.customer_group == "closed after 30+ days")].iloc[0]

    kpis = "".join([
        kpi("Customers", f"{s['customers']:,}",
            f"from {metrics['records']['crm_rows_raw']:,} CRM rows; {s['review']} possible duplicates await review",
            "crm_customers.csv &rarr; entity resolution &rarr; <code>customer</code>"),
        kpi("Active customers", f"{s['active_customers']:,}",
            f"lesson in the last {config.CHURN_DAYS} days or booked ahead",
            "bookings_export.csv &rarr; <code>booking</code> (completed or scheduled)"),
        kpi("Revenue, last 12 months", gbp(s["revenue_last_12m_gbp"]),
            f"top 10% of customers bring {s['top_decile_revenue_share_pct']:.0f}% of lifetime revenue",
            "bookings_export.csv &rarr; <code>booking</code> (completed) &middot; Q1"),
        kpi("At risk of churning", f"{s['at_risk_customers']}",
            f"{gbp(s['at_risk_value_gbp'])} lifetime value; {s['at_risk_with_open_tickets']} with an open ticket",
            "<code>booking</code> + <code>ticket</code> &middot; Q2 (churn_risk.sql)"),
        kpi("Open support tickets", f"{s['open_tickets']}",
            f"{int(q5['older_than_30_days'].sum())} open for more than 30 days",
            "support_tickets.csv &rarr; <code>ticket</code> &middot; Q5"),
    ])

    er = metrics["at_auto_threshold"]
    link = metrics["linkage"]["bookings"]
    html = f"""<!doctype html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>Riverside Swim School &middot; Decision dashboard (synthetic data)</title>
<style>{CSS}</style>
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<div class="banner"><div class="wrap"><strong>Synthetic data.</strong> Riverside Swim School is fictional; every person and number here was generated for this project.</div></div>
<header><div class="wrap top">
  <div><p class="eyebrow">Messy data to decisions &middot; as of {e(s['as_of'])}</p>
  <h1>Riverside Swim School: weekly decision dashboard</h1></div>
  <button id="theme" class="theme" type="button" aria-pressed="false">Switch theme</button>
</div></header>
<main id="main" class="wrap">

<section aria-labelledby="kpi-h"><h2 id="kpi-h" class="sr-only">Headline numbers</h2>
  <div class="kpis">{kpis}</div>
</section>

<section class="card" aria-labelledby="churn-h" style="margin-bottom:18px">
  <h2 id="churn-h">Contact this week</h2>
  <p class="lede">The {min(10, len(q2))} highest-priority of {len(q2)} customers who have lapsed for {config.CHURN_DAYS}&ndash;{config.LOST_DAYS - 1} days with nothing booked.
  Customers with an unresolved ticket come first (there is something concrete to fix), then by lifetime value.</p>
  {churn_table(q2)}
  <p class="lineage"><span class="lin-tag">Lineage</span> <code>sql/queries/02_churn_risk.sql</code> over <code>booking</code> (bookings_export.csv) and <code>ticket</code> (support_tickets.csv), joined on the resolved <code>customer_id</code>. Full list: <code>results/02_churn_risk.csv</code>.</p>
</section>

<div class="grid2">
  <section class="card" aria-labelledby="coh-h">
    <h2 id="coh-h">Retention by first-lesson month</h2>
    <p class="lede">Share of each starting cohort still taking lessons N months later. Hover a cell for details; cohorts under 5 customers are hidden.</p>
    {heatmap_svg(q4)}
    <p class="lineage"><span class="lin-tag">Lineage</span> <code>04_cohort_retention.sql</code> over <code>booking</code> (completed and no-show lessons) from bookings_export.csv.</p>
  </section>
  <section class="card" aria-labelledby="tk-h">
    <h2 id="tk-h">Slow ticket handling goes with lost customers</h2>
    <p class="lede">When the first ticket was closed within a week, {fast.rebooked_within_30d_pct:.0f}% booked again within 30 days and {fast.still_active_pct:.0f}% are still active.
    When it took over 30 days: {slow.rebooked_within_30d_pct:.0f}% and {slow.still_active_pct:.0f}%. (This is an association in synthetic data, not proof of cause.)</p>
    {ticket_bars_svg(q3)}
    <p class="small muted">Why not just count tickets? Customers with 2+ tickets average {many.avg_lessons_completed:.0f} lessons against {none.avg_lessons_completed:.0f} for those with none: loyal customers simply have more chances to raise one. Looking at what happens <em>after</em> a ticket avoids that trap.</p>
    <p class="lineage"><span class="lin-tag">Lineage</span> <code>03_tickets_vs_repeat_bookings.sql</code>: <code>ticket</code> (support_tickets.csv) linked to <code>booking</code> (bookings_export.csv) through entity resolution.</p>
  </section>
</div>

  <section class="card" aria-labelledby="is-h" style="margin-bottom:18px">
    <h2 id="is-h">Top unresolved issues</h2>
    <p class="lede">Open tickets by category, ranked by volume. Value is the lifetime spend of the customers waiting on each category: a rough measure of what is at stake.</p>
    {issues_table(q5)}
    <p class="lineage"><span class="lin-tag">Lineage</span> <code>05_top_unresolved_issues.sql</code> over <code>ticket</code>; customer value from <code>booking</code>.</p>
  </section>

<section class="card" aria-labelledby="dq-h" style="margin-bottom:18px">
  <h2 id="dq-h">Data-quality status</h2>
  <p class="lede">The same rules run against each raw export (before) and the warehouse table it feeds (after).
  {s['quarantine']} rows that could not be trusted are held in a <code>quarantine</code> table with a reason, including
  {s['unattributed_bookings']} bookings that match no customer ({gbp(s['unattributed_gbp'], 2)} of completed-lesson revenue).
  &ldquo;Made explicit&rdquo; means an unreadable value (for example an amount of &ldquo;TBC&rdquo;) is now an honest null.</p>
  <div class="er" role="list">
    <div role="listitem"><b>{er['precision']:.2f}</b><span>match precision (pairwise)</span></div>
    <div role="listitem"><b>{er['recall']:.2f}</b><span>match recall (pairwise)</span></div>
    <div role="listitem"><b>{er['f1']:.2f}</b><span>pairwise F1, automatic merges only</span></div>
    <div role="listitem"><b>{s['review']}</b><span>pairs waiting for human review ({rb['share_true_in_band'] * 100:.0f}% are true matches)</span></div>
    <div role="listitem"><b>{link['accuracy'] * 100:.1f}%</b><span>bookings linked to the right customer</span></div>
  </div>
  <p class="lineage"><span class="lin-tag">Lineage</span> Matching metrics are scored against a hidden ground-truth file that the pipeline itself never reads (<code>results/er_metrics.json</code>).</p>
  <div class="dq-grid" style="margin-top:14px">{dq_table(dq)}</div>
</section>

<section class="card" aria-labelledby="lin-h" style="margin-bottom:18px">
  <h2 id="lin-h">Where every number comes from</h2>
  <dl class="lin">
    <dt>CRM</dt><dd><code>data/raw/crm_customers.csv</code> &rarr; cleaned &rarr; entity resolution &rarr; <code>customer</code> (one row per real person) and <code>source_record</code> (every CRM row and the customer it became).</dd>
    <dt>Bookings</dt><dd><code>data/raw/bookings_export.csv</code> &rarr; cleaned &rarr; linked by e-mail, then phone, then name &rarr; <code>booking</code>; unmatched rows &rarr; <code>quarantine</code>.</dd>
    <dt>Tickets</dt><dd><code>data/raw/support_tickets.csv</code> &rarr; cleaned &rarr; linked the same way &rarr; <code>ticket</code>; unmatched rows &rarr; <code>quarantine</code>.</dd>
    <dt>Queries</dt><dd><code>sql/queries/01&ndash;05</code>, run by <code>scripts/run_pipeline.py</code>; outputs in <code>results/</code>. Analysis date fixed at {e(s['as_of'])} so every run is reproducible.</dd>
  </dl>
</section>
</main>
<footer class="wrap">Generated by <code>src/dashboard.py</code>. A single static file: no external scripts, fonts or trackers.</footer>
<script>{JS}</script>
</body>
</html>
"""
    config.DASHBOARD_DIR.mkdir(parents=True, exist_ok=True)
    (config.DASHBOARD_DIR / "index.html").write_text(html, encoding="utf-8")
    return html
