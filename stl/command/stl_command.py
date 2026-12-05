import json
import logging
import os
import re
import sys
from datetime import date, timedelta
from logging import Logger

from stl import summary as summary_mod
from stl.listing import occupancy
from stl.market import charlotte
from stl.market.charlotte import BoundingBox
from stl.persistence.csv import Csv
from stl.scraper.airbnb_scraper import AirbnbClient, AirbnbSearchScraper


class StlCommand:
    """CLT Scraper: Charlotte, NC short-term rental comps from Airbnb

Usage:
    stl.py search [<query>] [--market=<market>] [--area=<area>] [--bbox=<bbox>]
                  [--checkin=<checkin> --checkout=<checkout>] [--priceMin=<priceMin>] [--priceMax=<priceMax>]
                  [--bedrooms=<bedrooms>] [--roomType=<roomType>] [--details] [--no-calendar]
                  [--limit=<limit>] [--out=<out>] [--currency=<currency>] [-v|--verbose]
    stl.py calendar <listingId> [--currency=<currency>] [-v|--verbose]
    stl.py summary <csv> [--bedrooms=<bedrooms>] [--area=<area>] [--all-areas]
    stl.py areas
    stl.py (-h | --help)

Arguments:
    <query>          Optional place to search instead of Charlotte, e.g. "Asheville, NC" (looked up on OpenStreetMap)
    <listingId>      An Airbnb listing id (the number in airbnb.com/rooms/<id>)
    <csv>            A CSV written by the search command

Options:
    --market=<market>      charlotte (city) or mecklenburg (whole county) [default: charlotte]
    --area=<area>          One Charlotte area only, e.g. "Plaza Midwood" (see: stl.py areas)
    --bbox=<bbox>          Custom box "ne_lat,ne_lng,sw_lat,sw_lng"; overrides market, area and query
    --checkin=<checkin>    Check-in date for the price quote, e.g. "2027-01-14" (default: 28 days out)
    --checkout=<checkout>  Check-out date (default: 3 nights after check-in)
    --priceMin=<priceMin>  Minimum price
    --priceMax=<priceMax>  Maximum price
    --bedrooms=<bedrooms>  Only listings with exactly this many bedrooms
    --roomType=<roomType>  "Entire home/apt", "Private room", or "any" (default: SEARCH_ROOMTYPE or entire home)
    --details              Open each listing page too: fills bedrooms, baths, guests, superhost. Slower.
    --no-calendar          Skip the availability calendar (no occupancy or revenue estimate). Faster.
    --limit=<limit>        Stop after this many listings
    --out=<out>            CSV path (default: <market or area>_<date>.csv)
    --currency=<currency>  USD, EUR, etc. (default: SEARCH_CURRENCY or USD)
    --all-areas            In summary, group all areas together by bedroom count
    -v, --verbose          Show progress
"""

    def __init__(self, args: dict):
        self.__args = args
        self.__logger = StlCommand.__get_logger(bool(args.get('--verbose')))

    @staticmethod
    def __get_logger(is_verbose: bool) -> Logger:
        logging.basicConfig(
            level=logging.INFO if is_verbose else logging.WARNING,
            format='%(asctime)s [%(levelname)s] %(message)s',
            handlers=[logging.StreamHandler(sys.stdout)]
        )
        return logging.getLogger('stl')

    def execute(self, client=None):
        args = self.__args
        currency = args.get('--currency') or os.getenv('SEARCH_CURRENCY', 'USD')

        if args.get('areas'):
            for name, (lat, lng) in charlotte.AREAS.items():
                print('{:<22} {:.4f}, {:.4f}'.format(name, lat, lng))
            return

        if args.get('summary'):
            rows = summary_mod.load(args['<csv>'])
            bedrooms = int(args['--bedrooms']) if args.get('--bedrooms') else None
            summary_mod.print_table(summary_mod.summarize(
                rows, bedrooms=bedrooms, area=args.get('--area'), by_area=not args.get('--all-areas')))
            return

        client = client or AirbnbClient(currency=currency, proxy_url=os.getenv('PROXY_URL', ''))

        if args.get('calendar'):
            print(json.dumps(occupancy(client.calendar(args['<listingId>'])), indent=2))
            return

        if args.get('search'):
            box, label = self.__resolve_box()
            checkin, checkout = self.__dates()
            room_type = args.get('--roomType') or os.getenv('SEARCH_ROOMTYPE') or 'Entire home/apt'
            filters = {
                'place_type': '' if room_type.lower() == 'any' else room_type,
                'price_min':  args.get('--priceMin'),
                'price_max':  args.get('--priceMax'),
            }
            bedrooms = int(args['--bedrooms']) if args.get('--bedrooms') else None
            if bedrooms:
                filters['min_bedrooms'] = bedrooms

            scraper = AirbnbSearchScraper(client, self.__logger)
            rows = scraper.run(
                box, checkin, checkout,
                filters=filters,
                with_calendar=not args.get('--no-calendar'),
                with_details=bool(args.get('--details')),
                bedrooms=bedrooms,
                area=args.get('--area') if label == 'area' else None,
                limit=int(args['--limit']) if args.get('--limit') else None,
            )
            if not rows:
                self.__logger.warning('No listings found.')
            out = args.get('--out') or '{}_{}.csv'.format(self.__slug(), date.today().isoformat())
            Csv(out).save(label, rows)
            print('Saved {} listings to {}'.format(len(rows), out))
            return

        raise RuntimeError('Unexpected command: {}'.format(args))

    def __resolve_box(self) -> tuple[BoundingBox, str]:
        """Pick the search box. Precedence: --bbox, --area, <query>, --market."""
        args = self.__args
        if args.get('--bbox'):
            parts = [float(p) for p in args['--bbox'].split(',')]
            if len(parts) != 4:
                raise SystemExit('--bbox needs four numbers: ne_lat,ne_lng,sw_lat,sw_lng')
            return BoundingBox(*parts), 'bbox'
        if args.get('--area'):
            try:
                return charlotte.area_box(args['--area']), 'area'
            except KeyError:
                raise SystemExit('Unknown area "{}". Run: stl.py areas'.format(args['--area']))
        query = (args.get('<query>') or '').strip()
        if query and not re.match(r'^charlotte\b', query, re.I):
            from stl.geo import geocode_bbox
            return geocode_bbox(query), 'query'
        market = (args.get('--market') or charlotte.DEFAULT_MARKET).lower()
        if market not in charlotte.MARKETS:
            raise SystemExit('Unknown market "{}". Use one of: {}'.format(market, ', '.join(charlotte.MARKETS)))
        return charlotte.MARKETS[market], market

    def __dates(self) -> tuple[str, str]:
        args = self.__args
        if args.get('--checkin') and args.get('--checkout'):
            return args['--checkin'], args['--checkout']
        start = date.today() + timedelta(days=28)
        return start.isoformat(), (start + timedelta(days=3)).isoformat()

    def __slug(self) -> str:
        args = self.__args
        label = args.get('--area') or args.get('<query>') or args.get('--market') or charlotte.DEFAULT_MARKET
        if args.get('--bbox'):
            label = 'bbox'
        return re.sub(r'[^a-z0-9]+', '-', label.lower()).strip('-')
