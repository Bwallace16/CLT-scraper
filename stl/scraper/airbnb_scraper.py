"""Search a market on Airbnb and build income-sizing rows.

Network access goes through pyairbnb (https://github.com/johnbalvin/pyairbnb),
which tracks Airbnb's current StaysSearch and calendar APIs. The old
ExploreSearch / PdpPlatformSections endpoints this project used were retired by
Airbnb.
"""
from __future__ import annotations

import random
import time
from logging import Logger

from stl import listing as L
from stl.market.charlotte import BoundingBox


class AirbnbClient:
    """Thin wrapper so the scraper can be tested without the network."""

    def __init__(self, currency: str = 'USD', proxy_url: str = '', timeout: int = 60):
        import pyairbnb  # imported here so tests can run without it

        self._pyairbnb = pyairbnb
        self._currency = currency
        self._proxy_url = proxy_url
        self._timeout = timeout
        self._api_key = None

    def _key(self) -> str:
        if self._api_key is None:
            self._api_key = self._pyairbnb.get_api_key(self._proxy_url, timeout=self._timeout)
        return self._api_key

    def search(self, box: BoundingBox, checkin: str, checkout: str, **filters) -> list[dict]:
        return self._pyairbnb.search_all(
            check_in=checkin,
            check_out=checkout,
            ne_lat=box.ne_lat,
            ne_long=box.ne_lng,
            sw_lat=box.sw_lat,
            sw_long=box.sw_lng,
            zoom_value=11,
            complete=True,  # split the map so Airbnb's result cap doesn't hide listings
            currency=self._currency,
            language='en',
            proxy_url=self._proxy_url,
            timeout=self._timeout,
            **filters,
        )

    def calendar(self, listing_id: str):
        return self._pyairbnb.get_calendar(
            api_key=self._key(),
            room_id=str(listing_id),
            proxy_url=self._proxy_url,
            timeout=self._timeout,
            return_dataclass=False,
        )

    def details(self, listing_id: str) -> dict:
        return self._pyairbnb.get_details(
            room_id=int(listing_id),
            currency=self._currency,
            proxy_url=self._proxy_url,
            timeout=self._timeout,
        )


class AirbnbSearchScraper:
    def __init__(self, client, logger: Logger, delay: tuple[float, float] | None = (1.0, 3.0)):
        self.__client = client
        self.__logger = logger
        self.__delay = delay

    def run(
            self,
            box: BoundingBox,
            checkin: str,
            checkout: str,
            filters: dict | None = None,
            with_calendar: bool = True,
            with_details: bool = False,
            bedrooms: int | None = None,
            area: str | None = None,
            limit: int | None = None,
    ) -> list[dict]:
        filters = {k: v for k, v in (filters or {}).items() if v not in (None, '', [])}
        self.__logger.info('Searching %s for %s to %s %s', box, checkin, checkout, filters)
        results = self.__client.search(box, checkin, checkout, **filters)
        self.__logger.info('Airbnb returned %d results', len(results))

        rows, seen = [], set()
        for result in results:
            row = L.from_search_result(result, checkin, checkout)
            if not row['listing_id'] or row['listing_id'] == '0' or row['listing_id'] in seen:
                continue
            if row['latitude'] and row['longitude'] and not box.contains(row['latitude'], row['longitude']):
                continue  # Airbnb pads results with nearby listings outside the box
            seen.add(row['listing_id'])
            rows.append(row)

        if area:
            rows = [r for r in rows if r['area'].lower() == area.lower()]
        if limit:
            rows = rows[:limit]

        kept = []
        for n, row in enumerate(rows, 1):
            if with_details:
                self.__safe(row, 'details', lambda: L.apply_details(row, self.__client.details(row['listing_id'])))
            if bedrooms is not None and row['bedrooms'] != bedrooms:
                continue  # checked after details, which fills bedrooms the search card sometimes leaves out
            if with_calendar:
                self.__safe(row, 'calendar', lambda: row.update(L.occupancy(self.__client.calendar(row['listing_id']))))
            L.add_revenue_estimate(row)
            kept.append(row)
            self.__logger.info(
                '%4d %-20s %5s br  $%-7s occ90 %-6s %s',
                n, row['area'], row['bedrooms'], row['nightly_price'], row.get('occupancy_90d'), row['url'],
            )

        if bedrooms is not None:
            unknown = sum(r['bedrooms'] is None for r in rows)
            if unknown:
                self.__logger.warning(
                    '%d listings showed no bedroom count and were left out; --details fills it in', unknown)
        rows = kept

        self.__logger.info('Kept %d listings', len(rows))
        return rows

    def __safe(self, row: dict, what: str, call):
        """One bad listing shouldn't stop the run."""
        if self.__delay:
            time.sleep(random.uniform(*self.__delay))
        try:
            call()
        except Exception as e:  # noqa: BLE001 - log and carry on
            self.__logger.warning('%s: could not get %s: %s', row['listing_id'], what, e)
