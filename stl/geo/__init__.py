"""Turn a free-text place ("Asheville, NC") into a search bounding box."""
from stl.market.charlotte import BoundingBox


def geocode_bbox(query: str) -> BoundingBox:
    """Look a place up on OpenStreetMap (Nominatim) and return its bounding box."""
    from geopy.geocoders import Nominatim

    location = Nominatim(user_agent='clt-scraper').geocode(query, exactly_one=True)
    if location is None:
        raise ValueError('Could not find "{}". Try --bbox instead.'.format(query))
    south, north, west, east = map(float, location.raw['boundingbox'])
    return BoundingBox(ne_lat=north, ne_lng=east, sw_lat=south, sw_lng=west)
