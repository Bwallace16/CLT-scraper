# CLT Scraper

Charlotte, NC short-term rental comps from Airbnb.

Run one command and get a CSV of every entire-home Airbnb listing in Charlotte with the numbers that size up rental
income: nightly price, bedrooms, neighborhood, how booked the calendar is, reviews, and a rough revenue estimate. Then
summarize it by neighborhood and bedroom count to see what a house like yours could earn.

## Quick start

```shell
cp .env.dist .env
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt

# every entire-home listing in the City of Charlotte
./stl.py search -v

# what do 3 bedroom places in Plaza Midwood earn?
./stl.py search --area "Plaza Midwood" --bedrooms 3 --details -v
./stl.py summary plaza-midwood_2026-12-05.csv --bedrooms 3
```

Requires Python 3.10 or newer.

## Commands

```
stl.py search [<query>] [--market=<market>] [--area=<area>] [--bbox=<bbox>]
              [--checkin=<checkin> --checkout=<checkout>] [--priceMin=<priceMin>] [--priceMax=<priceMax>]
              [--bedrooms=<bedrooms>] [--roomType=<roomType>] [--details] [--no-calendar]
              [--limit=<limit>] [--out=<out>] [--currency=<currency>] [-v|--verbose]
stl.py calendar <listingId>
stl.py summary <csv> [--bedrooms=<bedrooms>] [--area=<area>] [--all-areas]
stl.py areas
```

**search** pulls listings and writes a CSV. With no arguments it searches the City of Charlotte.

- `--market mecklenburg` widens it to the whole county (adds Huntersville, Cornelius, Davidson, Matthews, Mint Hill
  and Pineville).
- `--area "NoDa"` searches one neighborhood. `./stl.py areas` lists them.
- `--bedrooms 3` keeps only 3 bedroom listings. Add `--details` so listings whose search card hides the bedroom count
  are not dropped.
- `--details` opens each listing page for bedrooms, baths, guests and superhost status. One extra request per listing,
  so it is slower.
- `--no-calendar` skips the availability calendar. Much faster, but you lose occupancy and revenue.
- `--checkin` / `--checkout` set the stay used for the price quote. Default is a 3 night stay starting 28 days out.
- `<query>` searches somewhere else instead, e.g. `./stl.py search "Asheville, NC"` (looked up on OpenStreetMap).
  `--bbox ne_lat,ne_lng,sw_lat,sw_lng` sets an exact box.

**calendar** prints the occupancy numbers for one listing id (the number in `airbnb.com/rooms/<id>`).

**summary** reads a search CSV and prints medians by neighborhood and bedroom count: nightly price, 90 day occupancy,
estimated annual revenue, reviews. `--all-areas` rolls every neighborhood together.

## CSV columns

| Column | What it is |
|---|---|
| `listing_id`, `url` | Airbnb id and link |
| `area`, `area_km` | Nearest Charlotte neighborhood and the distance to its centre point |
| `latitude`, `longitude` | Approximate location (Airbnb blurs it slightly) |
| `property_type`, `room_type` | "Home", "Condo", etc. Room type is filled by `--details` |
| `bedrooms`, `beds`, `bathrooms`, `guests` | From the search card, or the listing page with `--details` |
| `nightly_price` | Price per night for the quoted stay, before fees and taxes |
| `cleaning_fee` | When Airbnb shows it in search |
| `search_checkin`, `search_checkout` | The stay the price was quoted for |
| `rating`, `review_count`, `superhost`, `badges` | Guest signals. Review count is a decent proxy for how long and how busy a listing has been |
| `booked_or_blocked_30d`, `booked_or_blocked_90d` | Nights unavailable in the next 30 and 90 days |
| `occupancy_30d`, `occupancy_90d` | Those nights as a share. Left empty when the whole 90 days is closed (usually an inactive listing) |
| `min_nights` | Most common minimum stay |
| `est_revenue_next_30d` | `nightly_price` x nights unavailable in the next 30 days |
| `est_annual_revenue` | `nightly_price` x `occupancy_90d` x 365 |
| `name`, `scraped_at` | Listing title and when it was pulled |

## Read the estimates with care

- Airbnb's calendar doesn't say why a night is unavailable. A host blocking dates looks the same as a booking, so
  occupancy and revenue here are an upper bound.
- `est_annual_revenue` takes the next 90 days and stretches it to a year. Charlotte has busy stretches (summer, big
  events, holidays) and slow ones, so run it a few times across the year before you lean on it.
- Nightly price is one quote for one stay. Weekend and event pricing will differ.
- Neighborhoods are tagged by nearest centre point within 4 km, not official boundaries. Anything farther out is
  `Other`.

## How it works

Airbnb retired the `ExploreSearch` and `PdpPlatformSections` endpoints this project was built on, so the old code no
longer returned data. Search, calendars and listing details now go through
[pyairbnb](https://github.com/johnbalvin/pyairbnb), an actively maintained library that tracks Airbnb's current
StaysSearch and calendar APIs. If Airbnb changes again, `pip install -U pyairbnb` is usually the fix.

Charlotte presets and neighborhood centre points live in `stl/market/charlotte.py`. Edit that file to add areas or
change the search boxes.

## Tests

```shell
python3 -m unittest discover -s tests
```

The tests use canned data and make no network calls.

## Heads up

Scraping Airbnb goes against its terms of service, and Airbnb can rate limit or block your IP. Keep runs modest, and
for decisions with real money behind them, check the numbers against a paid data source such as AirDNA.
