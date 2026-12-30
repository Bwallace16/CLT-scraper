"""Charlotte, NC market presets.

Search areas are bounding boxes (north-east and south-west corners). Airbnb's
search is map based, so a box is what actually drives the results.

Areas are approximate centre points for well-known Charlotte neighborhoods and
Mecklenburg towns. Each listing is tagged with the nearest one (within
AREA_RADIUS_KM). This is a rough label for grouping comps, not an official
neighborhood boundary.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import asin, cos, radians, sin, sqrt


@dataclass(frozen=True)
class BoundingBox:
    ne_lat: float
    ne_lng: float
    sw_lat: float
    sw_lng: float

    def contains(self, lat: float, lng: float) -> bool:
        return self.sw_lat <= lat <= self.ne_lat and self.sw_lng <= lng <= self.ne_lng


# City of Charlotte, roughly the I-485 loop plus a little margin.
CHARLOTTE = BoundingBox(ne_lat=35.395, ne_lng=-80.650, sw_lat=35.010, sw_lng=-81.010)

# All of Mecklenburg County: adds Huntersville, Cornelius, Davidson, Matthews,
# Mint Hill and Pineville.
MECKLENBURG = BoundingBox(ne_lat=35.515, ne_lng=-80.550, sw_lat=35.000, sw_lng=-81.060)

MARKETS = {
    'charlotte':   CHARLOTTE,
    'mecklenburg': MECKLENBURG,
}

DEFAULT_MARKET = 'charlotte'

AREA_RADIUS_KM = 4.0

# name: (lat, lng). Approximate centre points.
AREAS = {
    'Uptown':                (35.2271, -80.8431),
    'South End':             (35.2120, -80.8590),
    'Wilmore':               (35.2100, -80.8680),
    'Dilworth':              (35.2070, -80.8480),
    'Elizabeth':             (35.2160, -80.8200),
    'Plaza Midwood':         (35.2230, -80.8050),
    'NoDa':                  (35.2470, -80.8040),
    'Optimist Park':         (35.2400, -80.8290),
    'Wesley Heights':        (35.2330, -80.8640),
    'Biddleville':           (35.2440, -80.8600),
    'Myers Park':            (35.1880, -80.8250),
    'Eastover':              (35.1960, -80.8150),
    'Sedgefield':            (35.1950, -80.8550),
    'Montford':              (35.1740, -80.8450),
    'Cotswold':              (35.1860, -80.7960),
    'SouthPark':             (35.1530, -80.8320),
    'LoSo':                  (35.1650, -80.8770),
    'Quail Hollow':          (35.1200, -80.8550),
    'Providence/Arboretum':  (35.0880, -80.7810),
    'Ballantyne':            (35.0530, -80.8490),
    'Steele Creek':          (35.1150, -80.9700),
    'Airport/West Blvd':     (35.2140, -80.9430),
    'East Charlotte':        (35.2050, -80.7400),
    'University City':       (35.3070, -80.7350),
    'Northlake':             (35.3510, -80.8530),
    'Pineville':             (35.0832, -80.8923),
    'Matthews':              (35.1168, -80.7237),
    'Mint Hill':             (35.1796, -80.6473),
    'Huntersville':          (35.4107, -80.8429),
    'Cornelius':             (35.4868, -80.8601),
    'Davidson':              (35.4993, -80.8487),
}

OTHER_AREA = 'Other'


def distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in km."""
    lat1, lng1, lat2, lng2 = map(radians, (lat1, lng1, lat2, lng2))
    a = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lng2 - lng1) / 2) ** 2
    return 6371.0 * 2 * asin(sqrt(a))


def nearest_area(lat: float | None, lng: float | None) -> tuple[str, float | None]:
    """Return (area name, km to its centre). OTHER_AREA if none within AREA_RADIUS_KM."""
    if not lat or not lng:
        return OTHER_AREA, None
    name, km = min(
        ((n, distance_km(lat, lng, a_lat, a_lng)) for n, (a_lat, a_lng) in AREAS.items()),
        key=lambda pair: pair[1],
    )
    if km > AREA_RADIUS_KM:
        return OTHER_AREA, round(km, 2)
    return name, round(km, 2)


def area_box(name: str, radius_km: float = 2.5) -> BoundingBox:
    """Square box around an area's centre, for searching one neighborhood."""
    match = {n.lower(): n for n in AREAS}.get(name.strip().lower())
    if match is None:
        raise KeyError(name)
    lat, lng = AREAS[match]
    d_lat = radius_km / 111.0
    d_lng = radius_km / (111.0 * cos(radians(lat)))
    return BoundingBox(ne_lat=lat + d_lat, ne_lng=lng + d_lng, sw_lat=lat - d_lat, sw_lng=lng - d_lng)
