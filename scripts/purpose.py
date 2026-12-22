"""Compare picks by what a fund is for: data/purpose.json, read by the Compare tab.

    python3 scripts/purpose.py SITE_DATA_DIR        (e.g. _site/portfolio-lab/data)

Works only from files that already exist (the built peers/ files and pool.json, plus data/ in this
repo), and needs no packages, so page-only deploys and previews can run it too. For each fund:

  l  what it is for, in plain words ("Europe", "US mid cap")
  p  Same purpose: up to 3 funds of the same kind with the best 3-year return, whether or not they
     beat this one. They must move closely with it (95% in step, or 90% if that finds fewer than 3).
  w  Same holdings, cheaper: the lowest-fee fund that is almost identical to this one, if any
  h  what the two share ("stocks", "bonds", "holdings")
"""
import json
import re
import sys
from collections import defaultdict
from math import sqrt
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLOSE, LOOSER = 0.95, 0.90      # how closely a same-purpose fund has to move
COPY = 0.997                    # above this a fund is a near copy, not another take on the same purpose
TWIN, TWIN_TOP = 0.999, 0.85    # a cheaper twin: almost perfectly in step, and mostly the same top 10
MIN_SAVE = 0.02                 # percentage points of fee worth mentioning ($2 a year per $10k)

LABEL = {
    "Large Blend": "US large cap", "Large Growth": "US large growth", "Large Value": "US large value",
    "Mid-Cap Blend": "US mid cap", "Mid-Cap Growth": "US mid cap growth", "Mid-Cap Value": "US mid cap value",
    "Small Blend": "US small cap", "Small Growth": "US small cap growth", "Small Value": "US small cap value",
    "Foreign Large Blend": "Broad international", "Foreign Large Value": "International value",
    "Foreign Large Growth": "International growth", "Foreign Small/Mid Blend": "International small cap",
    "Foreign Small/Mid Value": "International small value", "Foreign Small/Mid Growth": "International small growth",
    "Diversified Emerging Mkts": "Emerging markets", "Europe Stock": "Europe", "Japan Stock": "Japan",
    "India Equity": "India", "Greater China Region": "China", "Pacific/Asia ex-Japan Stk": "Asia without Japan",
    "Focused Region": "Single country", "Global Large-Stock Blend": "Whole world",
    "Global Large-Stock Growth": "Global growth", "Global Large-Stock Value": "Global value",
    "Global Small/Mid Stock": "Global small cap", "Health": "Health care", "Equity Energy": "Energy",
    "Financial": "Financials", "Consumer Cyclical": "Consumer spending", "Consumer Defensive": "Consumer staples",
    "Equity Precious Metals": "Gold and silver miners", "Commodities Focused": "Commodities",
    "Commodities Broad Basket": "Broad commodities", "Miscellaneous Sector": "Themed",
    "Intermediate Core Bond": "Core US bonds", "Intermediate Core-Plus Bond": "Core-plus bonds",
    "Long Government": "Long Treasuries", "Intermediate Government": "Medium-term Treasuries",
    "Short Government": "Short Treasuries", "Corporate Bond": "Corporate bonds", "High Yield Bond": "High yield bonds",
    "Short-Term Bond": "Short-term bonds", "Ultrashort Bond": "Very short-term bonds",
    "Muni National Interm": "Medium-term munis", "Muni National Short": "Short-term munis",
    "Muni National Long": "Long-term munis", "High Yield Muni": "High yield munis",
    "Inflation-Protected Bond": "Inflation-protected bonds", "Global Bond-USD Hedged": "Global bonds",
    "Emerging Markets Bond": "Emerging market bonds", "Bank Loan": "Bank loans", "Preferred Stock": "Preferred stock",
}
# Labels that lump different jobs together: the fund's own name says which one it is.
TOPIC = [(re.compile(p, re.I), l) for p, l in (
    (r"semiconductor|\bchips?\b", "Chips"), (r"cyber", "Cybersecurity"), (r"software", "Software"),
    (r"cloud", "Cloud computing"), (r"robot|artificial intel|\bA\.?I\.?\b|generative", "AI and robotics"),
    (r"biotech", "Biotech"), (r"pharma", "Drug makers"), (r"medical (device|equip)", "Medical devices"),
    (r"defense|aerospace", "Aerospace and defense"), (r"airline|\bjets\b", "Airlines"),
    (r"transport", "Transportation"), (r"home ?(build|construct)", "Homebuilders"), (r"water\b", "Water"),
    (r"region\w* bank", "Regional banks"), (r"\bbank", "Banks"), (r"insurance", "Insurance"),
    (r"broker|capital markets", "Brokers and exchanges"), (r"uranium|nuclear", "Nuclear and uranium"),
    (r"solar", "Solar"), (r"clean (energy|tech|edge)|wind\b", "Clean energy"), (r"lithium|battery", "Batteries and lithium"),
    (r"copper", "Copper"), (r"rare earth", "Rare earths"), (r"data cent", "Data centers"),
    (r"residential|apartment", "Housing REITs"), (r"timber", "Timber"), (r"gaming|esports", "Video games"),
    (r"oil (&|and) gas (explor|e&p)|exploration (&|and) production", "Oil and gas producers"),
    (r"oil (&|and) gas equip|oil services|oilfield", "Oil services"),
    (r"\bgold\b", "Gold"), (r"\bsilver\b", "Silver"), (r"platinum", "Platinum"), (r"palladium", "Palladium"),
    (r"natural gas", "Natural gas"), (r"\boil\b|crude|\bbrent\b", "Oil"), (r"corn|wheat|soybean|agricultur", "Crops"),
    (r"south korea|\bkorea", "South Korea"), (r"united kingdom|\bU\.?K\.?\b", "United Kingdom"),
    (r"saudi", "Saudi Arabia"), (r"south africa", "South Africa"), (r"new zealand", "New Zealand"),
    (r"hong kong", "Hong Kong"), (r"latin america", "Latin America"), (r"nordic", "Nordics"),
    (r"\b(germany|dax)\b", "Germany"),
    *((rf"\b{c}\b", c) for c in ("Canada", "France", "Italy", "Spain", "Switzerland", "Sweden", "Netherlands", "Belgium",
                                "Austria", "Denmark", "Norway", "Finland", "Poland", "Greece", "Turkey", "Israel",
                                "Brazil", "Mexico", "Chile", "Peru", "Argentina", "Colombia", "Australia", "Taiwan",
                                "Singapore", "Malaysia", "Thailand", "Indonesia", "Vietnam", "Philippines", "Africa")),
    (r"swiss", "Switzerland"),
)]
TOPIC_CATS = {"Focused Region", "Technology", "Industrials", "Health", "Financial", "Natural Resources", "Equity Energy",
              "Commodities Focused", "Consumer Cyclical", "Miscellaneous Sector", "Equity Precious Metals",
              "Real Estate", "Infrastructure", "Utilities", "Global Real Estate"}
NOT_LARGE = re.compile(r"mid[- ]?cap|small[- ]?cap|\bmidcap|\bsmallcap|small[- ]mid", re.I)
NOT_MID = re.compile(r"large[- ]?cap|mega[- ]?cap|S&P 500\b|\bsmall[- ]?cap(?!.*mid)", re.I)
NOT_SMALL = re.compile(r"large[- ]?cap|mega[- ]?cap|mid[- ]?cap(?!.*small)|midcap|S&P 500\b", re.I)
SKIP_CATS = re.compile(r"^(Defined Outcome|Derivative Income|Trading|Target|Muni Target|Tactical|Equity Hedged|Long-Short|"
                       r"Event Driven|Macro Trading|Multistrategy|Systematic Trend|Multi-Asset|Nontraditional|Single Currency|"
                       r"Equity Market Neutral|Relative Value)")
BONDS = re.compile(r"Bond|Government|Muni|Bank Loan|Money Market")


def topic(name, cat):
    if cat in TOPIC_CATS:
        for rx, label in TOPIC:
            if rx.search(name):
                return label
    return None


def misfit(name, cat):
    """The fund's name says it is a different size than its category does."""
    rx = NOT_LARGE if cat.startswith("Large ") else NOT_MID if cat.startswith("Mid-Cap") else \
        NOT_SMALL if cat.startswith("Small ") else None
    return bool(rx and rx.search(name))


def unit(w):
    """Returns between the shared dates, scaled so a dot product is the correlation."""
    r = [b / a - 1 for a, b in zip(w, w[1:])] if w and all(w) else []
    if len(r) < 100:
        return None
    m = sum(r) / len(r)
    r = [x - m for x in r]
    n = sqrt(sum(x * x for x in r))
    return [x / n for x in r] if n else None


def overlap(a, b):
    """Share of the top 10 two funds have in common; None when either has no list (gold, some bond funds)."""
    a, b = ({x[0]: x[2] for x in h.get("top") or [] if x[0] and x[2]} for h in (a, b))
    if len(a) < 3 or len(b) < 3:
        return None
    return sum(min(w, b[k]) for k, w in a.items() if k in b) / min(sum(a.values()), sum(b.values()))


def build(data):
    info = json.loads((ROOT / "data/fund_info.json").read_text())
    ci, ei = info["fields"].index("cat"), info["fields"].index("er")
    names = dict(e[:2] for e in json.loads((ROOT / "data/universe.json").read_text())["etfs"])
    hold = json.loads((ROOT / "data/holdings.json").read_text())
    pool = set(json.loads((data / "pool.json").read_text())["t"])
    funds, kinds = {}, defaultdict(list)
    for f in sorted((data / "peers").glob("*.json")):
        s = json.loads(f.read_text())["self"]
        t = s["t"]
        row = info["f"].get(t)
        cat = row and row[ci]
        u = unit(s.get("w"))
        if not cat or SKIP_CATS.search(cat) or u is None:
            continue
        nm = names.get(t, "")
        er = s.get("er") if s.get("er") is not None else row[ei]
        funds[t] = {"u": u, "r3": s["r3"], "er": er, "cat": cat, "top": topic(nm, cat), "bad": misfit(nm, cat), "nm": nm}
        kinds[cat].append(t)

    corr = lambda a, b: sum(x * y for x, y in zip(funds[a]["u"], funds[b]["u"]))
    out = {}
    for cat, ts in kinds.items():
        cands = [t for t in ts if t in pool]
        for t in ts:
            f = funds[t]
            c = {o: corr(t, o) for o in cands if o != t and len(funds[o]["u"]) == len(f["u"])}
            fits = [o for o in c if funds[o]["top"] == f["top"] and not funds[o]["bad"] and c[o] < COPY]
            fits.sort(key=lambda o: -funds[o]["r3"])
            picks = []
            for floor in (CLOSE, LOOSER):
                for o in fits:
                    if len(picks) < 3 and o not in picks and c[o] >= floor and all(corr(o, p) < COPY for p in picks):
                        picks.append(o)
            picks.sort(key=lambda o: -funds[o]["r3"])
            twins = []
            for o in c:
                if c[o] < TWIN or f["er"] is None or funds[o]["er"] is None or f["er"] - funds[o]["er"] < MIN_SAVE - 1e-9:
                    continue
                same = overlap(hold.get(t, {}), hold.get(o, {}))
                if same >= TWIN_TOP if same is not None else funds[o]["top"] == f["top"] is not None:
                    twins.append(o)
            d = {}
            if picks:
                d["p"] = [[o, round(c[o], 3)] for o in picks]
            if twins:
                w = min(twins, key=lambda o: (round(funds[o]["er"], 3), -c[o]))
                d["w"] = [w, round(c[w], 3)]
                d["h"] = "bonds" if BONDS.search(cat) else "holdings" if cat.startswith("Commod") else "stocks"
            if d:
                out[t] = dict(l=f["top"] or LABEL.get(cat, cat), **d)
    return out, len(funds)


def main(data_dir):
    data = Path(data_dir)
    out, n = build(data)
    (data / "purpose.json").write_text(json.dumps({"f": out}, separators=(",", ":"), ensure_ascii=False))
    full = sum(len(d.get("p", [])) == 3 for d in out.values())
    some = sum(bool(d.get("p")) for d in out.values())
    print(f"Purpose: {n} ETFs; {some} with same-purpose picks ({full} with 3), {sum('w' in d for d in out.values())} with a cheaper twin")


if __name__ == "__main__":
    main(sys.argv[1])
