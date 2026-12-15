#!/usr/bin/env python3
"""Sold price vs asking guide tracker + stretch-watch tier (added by Claude Duet 2026-12-12).

Reads every saved-collection snapshot (the weekly native Brave copy and older ones)
and the 8 Dec sold history. For each saved home that is now sold with a visible price,
it compares the sale with the last guide seen before it sold. From that it works out the
typical gap by dwelling type and flags current listings advertised ABOVE the cap that
would likely sell within it ("stretch watch"). It never changes the strict screen, caps
or any clearance gate; it only writes a report. No network, no agent contact.
"""
import json, glob, re, statistics as st, pathlib, datetime
root = pathlib.Path(__file__).resolve().parent
data = root / "data"
cfg = json.loads((root / "config.json").read_text())
CAPS = {"house": cfg["dwelling_caps_aud"].get("House", 1000000),
        "townhouse": cfg["dwelling_caps_aud"].get("Townhouse", 1000000),
        "apartment": cfg["dwelling_caps_aud"].get("Apartment", 800000)}
from buyer_rules import PREFERRED, signals
SOLD = re.compile(r"\bsold\b", re.I)
AMT = re.compile(r"\$\s*([\d,.]+)\s*([km])?", re.I)


def kind(t):
    t = (t or "").lower()
    if any(k in t for k in ("town", "villa", "duplex", "semi", "terrace")): return "townhouse"
    if "house" in t: return "house"
    if any(k in t for k in ("unit", "apart", "flat", "studio")): return "apartment"
    return None


def amounts(text):
    out = []
    for n, u in AMT.findall(text or ""):
        try: v = float(n.replace(",", ""))
        except ValueError: continue
        u = (u or "").lower()
        if u == "k": v *= 1000
        elif u == "m": v *= 1_000_000
        elif v < 10000 and "." in n: v *= 1_000_000  # "$1.1" style
        if 150000 <= v <= 5_000_000: out.append(int(v))
    return out


def snapshots():
    snaps = []
    for f in glob.glob(str(data / "rea_saved_collection_snapshot_*.json")):
        try: j = json.load(open(f))
        except Exception: continue
        snaps.append((j.get("captured_at") or pathlib.Path(f).stem[-20:], f, j.get("properties", [])))
    return sorted(snaps)


def main():
    snaps = snapshots()
    hist = {}  # address -> list of (when, text, type, status)
    for when, f, props in snaps:
        for p in props:
            a = (p.get("address") or "").strip()
            if not a: continue
            txt = " ".join(x for x in (p.get("displayed_price_text"), p.get("listing_status_text")) if x)
            hist.setdefault(a, []).append((when, txt, p.get("property_type"), p.get("full_card_text") or ""))
    latest_when = snaps[-1][0] if snaps else None
    latest = {p["address"]: p for p in (snaps[-1][2] if snaps else []) if p.get("address")}

    pairs = {}
    # 1) from snapshots: guide before sale vs visible sold price
    for a, obs in hist.items():
        last = obs[-1]
        card = last[3]
        sold_now = SOLD.search(card.split(a)[0][-200:] if a in card else card[:300]) or SOLD.search(last[1])
        if not sold_now: continue
        sp = amounts(last[1])
        if len(sp) != 1: continue
        guide = None
        for when, txt, t, c in reversed(obs[:-1]):
            g = amounts(txt)
            if g and g[0] != sp[0]:
                guide = (when, txt, min(g), max(g)); break
        if guide:
            pairs[a] = {"address": a, "type": kind(last[2]), "sale": sp[0], "guide_text": guide[1],
                        "guide_low": guide[2], "guide_high": guide[3], "guide_seen": guide[0],
                        "source": "saved-list snapshots"}
    # 2) 8 Dec sold history (REA cards + archived guides)
    try:
        h = json.load(open(data / "rea_sold_price_history_20261208.json"))
        for p in h.get("properties", []):
            s, lo = p.get("sold_price_aud"), p.get("advertised_guide_low_aud")
            hi = p.get("advertised_guide_high_aud") or lo
            if s and lo and p["address"] not in pairs:
                pairs[p["address"]] = {"address": p["address"], "type": kind(p.get("property_type")), "sale": s,
                                       "guide_text": p.get("advertised_guide_text"), "guide_low": lo, "guide_high": hi,
                                       "sale_date": p.get("sale_date"), "source": "rea_sold_price_history_20261208"}
    except FileNotFoundError:
        pass
    for r in pairs.values():
        r["pct_vs_guide_high"] = round((r["sale"] - r["guide_high"]) / r["guide_high"] * 100, 1)
        r["pct_vs_guide_low"] = round((r["sale"] - r["guide_low"]) / r["guide_low"] * 100, 1)

    stats = {}
    for t in ("house", "townhouse", "apartment"):
        v = sorted(r["pct_vs_guide_high"] for r in pairs.values() if r["type"] == t)
        if not v: continue
        q = lambda f: v[min(len(v) - 1, int(f * len(v)))]
        stats[t] = {"n": len(v), "median_pct_vs_guide_high": st.median(v), "p25": q(0.25), "p10": q(0.10),
                    "share_sold_below_guide_low": round(sum(r["pct_vs_guide_low"] < 0 for r in pairs.values() if r["type"] == t) / len(v), 2)}

    allv = sorted(r["pct_vs_guide_high"] for r in pairs.values() if r["type"])
    pooled = {"median_pct_vs_guide_high": st.median(allv), "p25": allv[len(allv) // 4], "p10": allv[len(allv) // 10], "min": allv[0]}
    use = {t: (dict(s, min=pooled["min"]) if s["n"] >= 15 else dict(pooled, n=s["n"], pooled=True)) for t, s in stats.items()}
    watch = []
    for a, p in latest.items():
        t = kind(p.get("property_type"))
        txt = " ".join(x for x in (p.get("displayed_price_text"), p.get("listing_status_text")) if x)
        if not t or SOLD.search(txt) or t not in use: continue
        g = amounts(txt)
        if not g: continue
        lo, hi = min(g), max(g)
        cap = CAPS[t]
        flags = [k for k in ("reduced", "must be sold", "must sell", "under offer", "under contract") if k in (p.get("full_card_text") or "").lower()]
        u = use[t]
        if t not in ('house','townhouse') or lo>cap or signals(txt,p.get('full_card_text')):continue
        estimate = int(hi * (1 + u['median_pct_vs_guide_high'] / 100))
        if any(f in flags for f in ('under offer','under contract')):tier='Under offer or contract'
        elif re.search(r'\bauction\b',txt+' '+(p.get('full_card_text') or ''),re.I):tier='Auction · guide only'
        elif hi<=PREFERRED:tier='Preferred range'
        elif hi<=cap:tier='Within maximum'
        else:tier='Range extends beyond maximum'
        if estimate>cap or tier in ('Under offer or contract','Auction · guide only'):estimate=None
        watch.append(dict(address=a,type=t,advertised=txt,guide_low=lo,guide_high=hi,cap=cap,
                          expected_sale_at_median_gap=estimate,within_preferred_budget=hi<=PREFERRED,
                          tier=tier,signals=flags))
    order={k:i for i,k in enumerate(['Preferred range','Within maximum','Auction · guide only','Range extends beyond maximum','Under offer or contract'])}
    watch.sort(key=lambda w: (order[w["tier"]], w["guide_high"]))

    out = {"generated": datetime.datetime.now().astimezone().isoformat(), "latest_snapshot": latest_when, "caps": CAPS,
           "rule": "Saved list only. Prefer $800,000 and never exceed $1,000,000. Historical median sale gaps are indicative only. Unpriced entries excluded. Check current availability before acting.",
           "pooled": pooled,
           "stats_by_type": stats, "sold_vs_guide": sorted(pairs.values(), key=lambda r: r["pct_vs_guide_high"]), "watch": watch}
    (data / "sold_vs_asking_latest.json").write_text(json.dumps(out, indent=1))
    lines = [f"# Sold vs asking + stretch watch ({out['generated'][:10]})", "", out["rule"], "", "## Gap by type (sale vs guide top)"]
    for t, s in stats.items():
        lines.append(f"- {t}: n={s['n']}, median {s['median_pct_vs_guide_high']}%, p25 {s['p25']}%, p10 {s['p10']}%, sold below guide low {int(s['share_sold_below_guide_low']*100)}%")
    for tier in order:
        rows = [w for w in watch if w["tier"] == tier]
        lines += ["", f"## {tier} ({len(rows)})"]
        lines += [f"- {w['address']} ({w['type']}): {w['advertised']} · {('median gap estimate $'+format(w['expected_sale_at_median_gap'],',')) if w['expected_sale_at_median_gap'] is not None else 'no estimate'} · cap ${w['cap']:,}{' ['+', '.join(w['signals'])+']' if w['signals'] else ''}" for w in rows]
    (root / "reports").mkdir(exist_ok=True)
    (root / "reports" / "stretch_watch_latest.md").write_text("\n".join(lines) + "\n")
    print("SOLD_VS_ASKING", len(pairs), "pairs;", {t: s["median_pct_vs_guide_high"] for t, s in stats.items()},
          "; watch", {k: sum(w["tier"] == k for w in watch) for k in order})


if __name__ == "__main__":
    main()
