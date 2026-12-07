# Spartanburg County Tax Sale Deal Finder

Development baseline: saved Investor UI v6.2 (October 21, 2026), upgraded to v6.2.1-dev.
Entry point remains `tax_sale_app.py`. Development branch: `development/investor-v6.2-reliability`.
Production `main` has not been modified. Do not change the existing Streamlit deployment's branch until the development build has been reviewed and approved.

## Run locally

Tested with Python 3.12. Create and activate a virtual environment, then:

```sh
python -m pip install -r requirements.txt
python -m streamlit run tax_sale_app.py
```

For tests:

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Dependencies are pinned to versions used in validation. Excel support includes `.xlsx`, `.xlsm`, and `.xls`.

## Data and matching

The bundled `Cleaned_Spartanburg_Tax_Sale_2024.csv` is a historical 642-row list recovered from repository commit `b373070`. It is not a current offering list. Uploaded files must supply Item Number, Tax Map Number, Owner Name, Property Address (or legacy Address), and Bid Amount. Optional Max Return Bid and legacy Max Bid are supported. Parcel IDs are read as text to preserve leading zeros; existing Excel numeric cells cannot recover zeros already lost in the source.

Missing parcel IDs and invalid, nonfinite, or negative bids are excluded and reported. All rows sharing a duplicate parcel ID are held for review; the app does not choose one arbitrarily. Correct the source and re-upload. Invalid optional maximum bids are displayed as missing.

Matching is exact after trimming whitespace and uppercasing. The app does not guess punctuation or match by owner/address. County object IDs are resolved first, and every geometry batch is checked against the requested IDs. Incomplete batches stop the load rather than presenting partial success. Multiple county geometries for the same parcel are retained; inventory counts and shortlist rows use unique parcel IDs. Missing or unusable polygon geometry appears in the unmatched/unmappable report.

County responses are cached for 24 hours. The fetched timestamp is shown in UTC; Refresh county data clears the shared cache. Current county records may differ from historical sale records. County appraised totals are only shown when both land and building values are present; a reported zero is valid.

## Property classes

Residential, Commercial, Industrial, Land / Other, and Unknown / Review use explicit text or conservative short-code heuristics from county PropertyType, LandUse, and BuildingType. Unknown numeric codes and conflicting uses remain Unknown / Review. Word boundaries avoid substring matches such as “plant” in “plantation.” These labels are screening aids, not verified zoning or a county-approved code crosswalk. County service metadata supplied no coded domain for these fields during validation. Review original fields in each popup.

## Preserved features

- Clickable parcel boundaries and bid/Max Return bubbles with full property popups.
- Street and satellite basemaps, map legend, bid colors and layer controls.
- Bid, owner/address/parcel search, property classes and residential/commercial quick view.
- Beds, baths, acreage, living area and year-built filters.
- County appraisal details, dashboard statistics, unmatched review and GeoJSON export.
- Added invalid-row CSV export, filtered shortlist CSV export, freshness indicators and refresh.

Polygon rendering uses one GeoJSON collection instead of one layer per geometry. Individual bid bubbles remain clickable. Large lists still have substantial browser payloads; marker virtualization or geometry simplification should be separately evaluated before changing display behavior.

## Development preview and production

Create a separate Streamlit app targeting the development branch and `tax_sale_app.py`; use the pinned requirements and Python 3.12. Do not repoint the existing production app to this branch. Validate uploads, filters, map popups, exports and mobile display in the preview before approving a merge. No production merge or deployment is included in this change.

See `DEVELOPMENT_REVIEW.md` for validation results and follow-up work.

## Account-synced My Bid List

Configure persistent PostgreSQL storage and a default Streamlit OIDC provider before enabling this version for bidders. Use a dedicated database and a database role with permission to create and read/write its two BidSift tables. Back up the database. Register the deployed app's exact callback URL with the identity provider. Put the following settings in the deployment's Streamlit secrets, replacing the placeholders. The database URL belongs at the TOML root, above the auth section.

```toml
bid_database_url = "postgresql://USER:PASSWORD@HOST:5432/DATABASE?sslmode=require"

[auth]
redirect_uri = "https://YOUR-APP.streamlit.app/oauth2callback"
cookie_secret = "LONG_RANDOM_SECRET"
client_id = "OIDC_CLIENT_ID"
client_secret = "OIDC_CLIENT_SECRET"
server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"
```

Sign in with the same provider account on each device. The app identifies the account by issuer and subject, and each county has a separate saved list. Changing identity providers can require a data migration. On the original browser and app URL, open **My bid list → Recover bids from this browser**, download the backup, then sign in and use **Import a browser recovery file**. The backup includes all legacy sale filenames. If a parcel has conflicting notes or bids, compare the entries before choosing which to use.

An accepted county list or uploaded sale list triggers a comparison. You can also compare the loaded list explicitly. The app keeps the comparison with the account so an older default list on another device does not dismiss outstanding decisions. Archived and invalid lists skip the comparison. Removing a won property also removes its amount from total spent.
