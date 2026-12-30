import csv
import os
import tempfile
import unittest
from datetime import date, timedelta
from io import StringIO
from unittest import mock

from docopt import docopt

from stl import listing as L
from stl import summary
from stl.command.stl_command import StlCommand
from stl.market import charlotte


def search_result(room_id, lat, lng, price='$600', qualifier='for 3 nights', card=('3 bedrooms', '4 beds'),
                  title='Home in Charlotte', rating='4.92 (118)'):
    """Shaped like pyairbnb.search_all() output (standardize.from_map_search)."""
    value, count = rating.split(' ')
    return {
        'room_id': room_id,
        'name': 'Cozy bungalow',
        'title': title,
        'structuredContent': {'primaryLine': [{'body': b} for b in card]},
        'badges': ['GUEST_FAVORITE'],
        'price': {'unit': {'qualifier': qualifier, 'amount': float(price.strip('$')), 'curency_symbol': '$'},
                  'total': {}, 'break_down': []},
        'fee': {'airbnb': {}, 'cleaning': {'amount': 95.0}},
        'rating': {'value': float(value), 'reviewCount': count.strip('()')},
        'coordinates': {'latitude': lat, 'longitud': lng},
    }


def raw_calendar(booked_days, today=None, horizon=120):
    today = today or date.today()
    days = []
    for i in range(horizon):
        d = today + timedelta(days=i)
        days.append({'calendarDate': d.isoformat(), 'available': i not in booked_days, 'minNights': 2})
    return [{'days': days}]


class FakeClient:
    def __init__(self, results, calendars=None, details=None):
        self.results = results
        self.calendars = calendars or {}
        self.details_by_id = details or {}
        self.search_calls = []

    def search(self, box, checkin, checkout, **filters):
        self.search_calls.append((box, checkin, checkout, filters))
        return self.results

    def calendar(self, listing_id):
        return self.calendars.get(listing_id, raw_calendar(set()))

    def details(self, listing_id):
        return self.details_by_id.get(listing_id, {})


class ListingTests(unittest.TestCase):
    def test_room_facts(self):
        self.assertEqual(L.parse_room_facts('3 bedrooms · 4 beds · 2.5 baths · 8 guests'),
                         {'bedrooms': 3, 'beds': 4, 'bathrooms': 2.5, 'guests': 8})
        self.assertEqual(L.parse_room_facts('Studio · 1 queen bed · 1 bath')['bedrooms'], 0)
        self.assertEqual(L.parse_room_facts('1 bedroom')['beds'], None)

    def test_nightly_price(self):
        self.assertEqual(L.nightly_price({'unit': {'amount': 600, 'qualifier': 'for 3 nights'}}, 3), 200)
        self.assertEqual(L.nightly_price({'unit': {'amount': 150, 'qualifier': 'night'}}, 3), 150)
        self.assertEqual(L.nightly_price({'unit': {'amount': 600, 'discount': 540, 'qualifier': 'for 3 nights'}}, 3), 180)
        self.assertEqual(L.nightly_price({'unit': {}, 'total': {'amount': 450}}, 3), 150)
        self.assertIsNone(L.nightly_price({}, 3))

    def test_from_search_result(self):
        row = L.from_search_result(search_result(123, 35.2235, -80.8055), '2027-01-01', '2027-01-04')
        self.assertEqual(row['area'], 'Plaza Midwood')
        self.assertEqual(row['bedrooms'], 3)
        self.assertEqual(row['nightly_price'], 200)
        self.assertEqual(row['review_count'], 118)
        self.assertEqual(row['property_type'], 'Home')
        self.assertEqual(row['url'], 'https://www.airbnb.com/rooms/123')

    def test_occupancy_and_revenue(self):
        today = date(2027, 1, 1)
        occ = L.occupancy(raw_calendar(set(range(0, 15)) | set(range(30, 48)), today=today), today=today)
        self.assertEqual(occ['booked_or_blocked_30d'], 15)
        self.assertEqual(occ['occupancy_30d'], 0.5)
        self.assertEqual(occ['booked_or_blocked_90d'], 33)
        self.assertEqual(occ['min_nights'], 2)
        row = L.add_revenue_estimate({'nightly_price': 200.0, **occ})
        self.assertEqual(row['est_revenue_next_30d'], 3000)
        self.assertEqual(row['est_annual_revenue'], round(200 * 0.367 * 365))

    def test_fully_blocked_calendar_is_inactive(self):
        today = date(2027, 1, 1)
        occ = L.occupancy(raw_calendar(set(range(120)), today=today), today=today)
        self.assertIsNone(occ['occupancy_90d'])

    def test_short_calendar_gives_no_window(self):
        today = date(2027, 1, 1)
        occ = L.occupancy(raw_calendar(set(), today=today, horizon=20), today=today)
        self.assertIsNone(occ['occupancy_30d'])

    def test_apply_details(self):
        row = L.from_search_result(search_result(9, 35.21, -80.86, card=()), None, None)
        L.apply_details(row, {'sub_description': {'items': ['6 guests', '2 bedrooms', '3 beds', '1.5 baths']},
                              'room_type': 'Entire home/apt', 'is_super_host': True,
                              'rating': {'review_count': 40, 'guest_satisfaction': 4.8}})
        self.assertEqual((row['bedrooms'], row['bathrooms'], row['guests']), (2, 1.5, 6))
        self.assertTrue(row['superhost'])


class MarketTests(unittest.TestCase):
    def test_nearest_area(self):
        self.assertEqual(charlotte.nearest_area(35.2271, -80.8431)[0], 'Uptown')
        self.assertEqual(charlotte.nearest_area(35.0, -80.3)[0], charlotte.OTHER_AREA)

    def test_area_box(self):
        box = charlotte.area_box('noda')
        self.assertTrue(box.contains(*charlotte.AREAS['NoDa']))
        with self.assertRaises(KeyError):
            charlotte.area_box('Atlantis')


class CommandTests(unittest.TestCase):
    def run_cli(self, argv, client):
        args = docopt(StlCommand.__doc__, argv=argv)
        with mock.patch('stl.scraper.airbnb_scraper.time.sleep'):
            StlCommand(args).execute(client=client)

    def test_default_search_is_charlotte(self):
        client = FakeClient([
            search_result(1, 35.2235, -80.8055),
            search_result(1, 35.2235, -80.8055),                      # duplicate
            search_result(2, 35.2470, -80.8040, card=('2 bedrooms',)),
            search_result(3, 36.10, -79.80),                          # Greensboro, outside the box
        ], calendars={'1': raw_calendar(set(range(20)))})
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, 'out.csv')
            self.run_cli(['search', '--out', out], client)
            box, checkin, checkout, filters = client.search_calls[0]
            self.assertEqual(box, charlotte.CHARLOTTE)
            self.assertEqual(filters, {'place_type': 'Entire home/apt'})
            with open(out, newline='') as f:
                rows = list(csv.DictReader(f))
        self.assertEqual([r['listing_id'] for r in rows], ['1', '2'])
        self.assertEqual(rows[0]['area'], 'Plaza Midwood')
        self.assertEqual(rows[0]['booked_or_blocked_30d'], '20')
        self.assertEqual(list(rows[0].keys()), L.FIELDS)

    def test_bedrooms_and_area_filters(self):
        client = FakeClient([search_result(1, 35.2235, -80.8055), search_result(2, 35.2240, -80.8060, card=('2 bedrooms',))])
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, 'out.csv')
            self.run_cli(['search', '--area', 'Plaza Midwood', '--bedrooms', '3', '--no-calendar', '--out', out], client)
            with open(out, newline='') as f:
                rows = list(csv.DictReader(f))
        self.assertEqual([r['listing_id'] for r in rows], ['1'])
        self.assertEqual(client.search_calls[0][3]['min_bedrooms'], 3)

    def test_summary(self):
        rows = [
            {'area': 'NoDa', 'bedrooms': '3', 'nightly_price': '200', 'occupancy_90d': '0.5',
             'est_annual_revenue': '36500', 'review_count': '10'},
            {'area': 'NoDa', 'bedrooms': '3', 'nightly_price': '240', 'occupancy_90d': '0.7',
             'est_annual_revenue': '61320', 'review_count': '30'},
            {'area': 'NoDa', 'bedrooms': '2', 'nightly_price': '150', 'occupancy_90d': '',
             'est_annual_revenue': '', 'review_count': '5'},
        ]
        out = summary.summarize(rows, bedrooms=3)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]['median_nightly'], 220)
        self.assertEqual(out[0]['median_occupancy_90d'], 0.6)
        with mock.patch('sys.stdout', new=StringIO()) as fake_out:
            summary.print_table(out)
        self.assertIn('NoDa', fake_out.getvalue())


if __name__ == '__main__':
    unittest.main()
