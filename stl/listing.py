"""Turn raw Airbnb data (as returned by pyairbnb) into flat CSV rows.

Everything here is pure: no network calls, so it can be tested offline.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from stl.market.charlotte import nearest_area

# Column order for the CSV. Keep income-sizing fields up front.
FIELDS = [
    'listing_id',
    'url',
    'area',
    'area_km',
    'latitude',
    'longitude',
    'property_type',
    'room_type',
    'bedrooms',
    'beds',
    'bathrooms',
    'guests',
    'nightly_price',
    'cleaning_fee',
    'search_checkin',
    'search_checkout',
    'rating',
    'review_count',
    'superhost',
    'badges',
    'booked_or_blocked_30d',
    'booked_or_blocked_90d',
    'occupancy_30d',
    'occupancy_90d',
    'min_nights',
    'est_revenue_next_30d',
    'est_annual_revenue',
    'name',
    'scraped_at',
]

_RE_BEDROOMS = re.compile(r'(\d+)\s+bedrooms?\b', re.I)
_RE_STUDIO = re.compile(r'\bstudio\b', re.I)
_RE_BEDS = re.compile(r'(\d+)\s+(?:queen\s+|king\s+|double\s+|single\s+)?beds?\b', re.I)
_RE_BATHS = re.compile(r'(\d+(?:\.\d+)?)\s+(?:private\s+|shared\s+)?baths?\b', re.I)
_RE_HALF_BATH = re.compile(r'\bhalf-bath\b', re.I)
_RE_GUESTS = re.compile(r'(\d+)\s+guests?\b', re.I)
_RE_NIGHTS = re.compile(r'(\d+)\s+nights?\b', re.I)


def _to_float(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse_room_facts(text: str) -> dict:
    """Pull bedrooms, beds, baths and guests out of card text like "3 bedrooms · 4 beds · 2 baths"."""
    facts = {'bedrooms': None, 'beds': None, 'bathrooms': None, 'guests': None}
    if not text:
        return facts
    if m := _RE_BEDROOMS.search(text):
        facts['bedrooms'] = int(m.group(1))
    elif _RE_STUDIO.search(text):
        facts['bedrooms'] = 0
    # drop "N bedrooms" first so it is not read as a bed count
    beds_text = _RE_BEDROOMS.sub('', text)
    if m := _RE_BEDS.search(beds_text):
        facts['beds'] = int(m.group(1))
    if m := _RE_BATHS.search(text):
        facts['bathrooms'] = float(m.group(1))
    elif _RE_HALF_BATH.search(text):
        facts['bathrooms'] = 0.5
    if m := _RE_GUESTS.search(text):
        facts['guests'] = int(m.group(1))
    return facts


def _strings(obj) -> list[str]:
    """Every string inside a nested dict/list, in order."""
    out = []
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, dict):
        for value in obj.values():
            out.extend(_strings(value))
    elif isinstance(obj, list):
        for value in obj:
            out.extend(_strings(value))
    return out


def nightly_price(price: dict, nights: int) -> float | None:
    """Nightly rate from a pyairbnb search result's price block.

    With dates, Airbnb usually shows the stay total ("$450 for 3 nights").
    Without dates or for one night it shows a per-night price.
    """
    unit = (price or {}).get('unit') or {}
    amount = _to_float(unit.get('discount')) or _to_float(unit.get('amount'))
    if not amount:
        total = _to_float(((price or {}).get('total') or {}).get('amount'))
        return round(total / nights, 2) if total and nights else None
    qualifier = (unit.get('qualifier') or '').lower()
    if m := _RE_NIGHTS.search(qualifier):
        n = int(m.group(1))
        return round(amount / n, 2) if n > 1 else round(amount, 2)
    if 'night' in qualifier:
        return round(amount, 2)
    return round(amount / nights, 2) if nights else round(amount, 2)


def from_search_result(result: dict, checkin: str | None, checkout: str | None) -> dict:
    """Map one pyairbnb search result to a CSV row (calendar fields left empty)."""
    listing_id = str(result.get('room_id') or '')
    coords = result.get('coordinates') or {}
    lat = _to_float(coords.get('latitude'))
    lng = _to_float(coords.get('longitud', coords.get('longitude')))
    area, area_km = nearest_area(lat, lng)

    title = result.get('title') or ''
    property_type = title.split(' in ')[0].strip() if ' in ' in title else title

    card_text = ' · '.join(_strings(result.get('structuredContent')))
    facts = parse_room_facts(card_text + ' · ' + (result.get('name') or ''))

    nights = None
    if checkin and checkout:
        nights = (datetime.strptime(checkout, '%Y-%m-%d') - datetime.strptime(checkin, '%Y-%m-%d')).days

    rating = result.get('rating') or {}
    cleaning = ((result.get('fee') or {}).get('cleaning') or {}).get('amount')

    return {
        'listing_id':      listing_id,
        'url':             'https://www.airbnb.com/rooms/{}'.format(listing_id),
        'area':            area,
        'area_km':         area_km,
        'latitude':        lat,
        'longitude':       lng,
        'property_type':   property_type,
        'room_type':       None,
        'bedrooms':        facts['bedrooms'],
        'beds':            facts['beds'],
        'bathrooms':       facts['bathrooms'],
        'guests':          facts['guests'],
        'nightly_price':   nightly_price(result.get('price'), nights or 1),
        'cleaning_fee':    _to_float(cleaning),
        'search_checkin':  checkin,
        'search_checkout': checkout,
        'rating':          _to_float(rating.get('value')) or None,
        'review_count':    int(rating.get('reviewCount') or 0),
        'superhost':       None,
        'badges':          '|'.join(b for b in (result.get('badges') or []) if b),
        'name':            result.get('name') or title,
        'scraped_at':      datetime.now().isoformat(timespec='seconds'),
    }


def apply_details(row: dict, details: dict) -> dict:
    """Fill gaps in a row from pyairbnb.get_details() output (one extra request per listing)."""
    if not details:
        return row
    items = ((details.get('sub_description') or {}).get('items')) or []
    facts = parse_room_facts(' · '.join(_strings(items)))
    for key, value in facts.items():
        if value is not None:
            row[key] = value
    if details.get('room_type'):
        row['room_type'] = details['room_type']
    if details.get('person_capacity'):
        row['guests'] = details['person_capacity']
    superhost = details.get('is_super_host')
    if isinstance(superhost, bool):
        row['superhost'] = superhost
    rating = details.get('rating') or {}
    if rating.get('review_count'):
        row['review_count'] = int(rating['review_count'])
    if rating.get('guest_satisfaction'):
        row['rating'] = _to_float(rating['guest_satisfaction'])
    return row


def calendar_days(raw_calendar) -> list[dict]:
    """Flatten pyairbnb's raw calendar months into a list of day dicts."""
    days = []
    for month in raw_calendar or []:
        if isinstance(month, dict):
            days.extend(d for d in (month.get('days') or []) if isinstance(d, dict))
    return days


def occupancy(raw_calendar, today: date | None = None) -> dict:
    """Share of the next 30 and 90 nights that are unavailable.

    Airbnb does not say whether an unavailable night is booked or blocked by the
    host, so this is "booked or blocked". A calendar that is fully closed for 90
    days is usually an inactive listing, not a fully booked one: occupancy is left
    empty in that case.
    """
    today = today or date.today()
    unavailable = {}
    min_nights = []
    for day in calendar_days(raw_calendar):
        try:
            day_date = datetime.strptime(day['calendarDate'], '%Y-%m-%d').date()
        except (KeyError, TypeError, ValueError):
            continue
        if day_date < today:
            continue
        unavailable[day_date] = not bool(day.get('available'))
        if day.get('minNights'):
            min_nights.append(int(day['minNights']))

    def window(n):
        dates = [today + timedelta(days=i) for i in range(n)]
        known = [unavailable[d] for d in dates if d in unavailable]
        return sum(known) if len(known) == n else None

    blocked_30, blocked_90 = window(30), window(90)
    inactive = blocked_90 == 90
    result = {
        'booked_or_blocked_30d': blocked_30,
        'booked_or_blocked_90d': blocked_90,
        'occupancy_30d': None if inactive or blocked_30 is None else round(blocked_30 / 30, 3),
        'occupancy_90d': None if inactive or blocked_90 is None else round(blocked_90 / 90, 3),
        'min_nights': max(set(min_nights), key=min_nights.count) if min_nights else None,
    }
    return result


def add_revenue_estimate(row: dict) -> dict:
    """Rough income: nightly price x nights booked or blocked. An upper bound, since some blocks are not bookings."""
    price = row.get('nightly_price')
    occ_90 = row.get('occupancy_90d')
    blocked_30 = row.get('booked_or_blocked_30d')
    if price and row.get('occupancy_30d') is not None and blocked_30 is not None:
        row['est_revenue_next_30d'] = round(price * blocked_30)
    if price and occ_90 is not None:
        row['est_annual_revenue'] = round(price * occ_90 * 365)
    return row

