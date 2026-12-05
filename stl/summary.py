"""Comp summary from a scraped CSV: what similar Charlotte listings earn."""
from __future__ import annotations

import csv
from collections import defaultdict
from statistics import median


def _num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _med(values):
    values = [v for v in values if v is not None]
    return round(median(values), 2) if values else None


def load(path: str) -> list[dict]:
    with open(path, encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))


def summarize(rows: list[dict], bedrooms: int | None = None, area: str | None = None, by_area: bool = True) -> list[dict]:
    """Median nightly price, occupancy and revenue per (area, bedrooms) group."""
    groups = defaultdict(list)
    for row in rows:
        beds = _num(row.get('bedrooms'))
        if bedrooms is not None and beds != bedrooms:
            continue
        if area and (row.get('area') or '').lower() != area.lower():
            continue
        key = (row.get('area') if by_area else 'All', int(beds) if beds is not None else None)
        groups[key].append(row)

    out = []
    for (grp_area, beds), grp in groups.items():
        occ = [_num(r.get('occupancy_90d')) for r in grp]
        out.append({
            'area': grp_area,
            'bedrooms': beds,
            'listings': len(grp),
            'with_calendar': sum(o is not None for o in occ),
            'median_nightly': _med(_num(r.get('nightly_price')) for r in grp),
            'median_occupancy_90d': _med(occ),
            'median_est_annual_revenue': _med(_num(r.get('est_annual_revenue')) for r in grp),
            'median_reviews': _med(_num(r.get('review_count')) for r in grp),
        })
    out.sort(key=lambda r: (r['area'] or '', r['bedrooms'] if r['bedrooms'] is not None else -1))
    return out


def print_table(summary: list[dict]) -> None:
    cols = ['area', 'bedrooms', 'listings', 'with_calendar', 'median_nightly',
            'median_occupancy_90d', 'median_est_annual_revenue', 'median_reviews']
    heads = ['Area', 'BR', 'Listings', 'w/ cal', 'Nightly', 'Occ 90d', 'Est. annual', 'Reviews']
    widths = [max(len(h), *(len(str(r[c])) for r in summary)) if summary else len(h) for h, c in zip(heads, cols)]
    print('  '.join(h.ljust(w) for h, w in zip(heads, widths)))
    for r in summary:
        print('  '.join(str(r[c] if r[c] is not None else '-').ljust(w) for c, w in zip(cols, widths)))
