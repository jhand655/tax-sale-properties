"""Discover configured county sale lists and read their published tables."""
from html.parser import HTMLParser
from io import BytesIO
from time import time_ns
import re
from urllib.parse import urljoin, urlparse

import pdfplumber
import requests

PAGE = "https://www.spartanburgcounty.gov/640/2026-Tax-Sale-Info"
SPARTANBURG = {
    "key": "spartanburg", "name": "Spartanburg County, South Carolina", "page": PAGE,
    "sales": [{
        "start": "2026-12-08", "end": "2026-12-09", "start_time": "10:00 AM ET",
        "registration_deadline": None, "registration_closed": True,
        "sale_notice": "https://www.spartanburgcounty.gov/1206/Notice-to-Bidders-of-Terms-and-Condition",
        "registration_notice": "https://www.spartanburgcounty.gov/178/Tax-Collector",
        "verified": "2026-12-07",
    }],
    "lists": {"Real estate": r"real estate (?:sales? tax |tax sale )?list",
              "Mobile homes": r"mobile homes? (?:sales? tax |tax sale )?list"},
}
HEADINGS = {
    "map+mh#": "Tax Map Number",
    "item number": "Item Number", "item #": "Item Number",
    "map number": "Tax Map Number", "tax map number": "Tax Map Number",
    "owner name": "Owner Name", "defaulting taxpayer owner name": "Owner Name",
    "description": "Property Address", "description best known property address": "Property Address",
    "new owner name": "New Owner Name", "bid amount": "Bid Amount",
    "opening bid": "Bid Amount", "total tax due bid amount needed": "Bid Amount",
}
REQUIRED = {"Item Number", "Tax Map Number", "Owner Name", "Property Address"}


class ListingPage(HTMLParser):
    def __init__(self, market):
        super().__init__()
        self.href = None
        self.label = []
        self.market = market
        self.links = {kind: set() for kind in market["lists"]}
        self.text = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.href = dict(attrs).get("href")
            self.label = []

    def handle_data(self, data):
        self.text.append(data)
        if self.href:
            self.label.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.href:
            label = " ".join(" ".join(self.label).lower().split())
            for kind, pattern in self.market["lists"].items():
                if re.fullmatch(pattern, label):
                    self.links[kind].add(urljoin(self.market["page"], self.href))
            self.href = None


def download(url, source_page):
    if urlparse(url).scheme != "https" or urlparse(url).hostname != urlparse(source_page).hostname:
        raise ValueError("County source address has changed.")
    with requests.get(url, params={"_checked": str(time_ns())}, headers={"Cache-Control": "no-cache"}, timeout=(20, 45), stream=True, allow_redirects=False) as response:
        if response.status_code == 403:
            location = "sale page" if url == source_page else "sale document"
            raise ValueError(f"The county denied this app access to its {location} (HTTP 403).")
        if response.status_code != 200:
            raise ValueError(f"County source returned HTTP {response.status_code}.")
        buf = BytesIO()
        for chunk in response.iter_content(65536):
            buf.write(chunk)
            if buf.tell() > 24 * 1024 * 1024:
                raise ValueError("County document exceeds the supported size.")
        return buf.getvalue()


def read_list(pdf, *, upload_kind=None):
    rows = []
    seen = set()
    columns = None
    with pdfplumber.open(BytesIO(pdf)) as doc:
        for number, page in enumerate(doc.pages, 1):
            table = page.extract_table()
            if not table:
                raise ValueError(f"Unrecognized table on page {number}.")
            headings = [" ".join((s or "").lower().split()) for s in table[0]]
            # In the county spreadsheet PDF, the end of "Item Number"
            # overlaps the adjacent "Map Number" heading.
            if headings[:2] == ["item numb", "emrap number"]:
                headings[:2] = ["item number", "map number"]
            if columns is None or not (table[0][0] or "").strip().isdigit():
                parsed = [HEADINGS.get(s) for s in headings]
                if None in parsed or len(set(parsed)) != len(parsed) or not REQUIRED <= set(parsed):
                    raise ValueError(f"Unrecognized columns on page {number}: {', '.join(headings)}.")
                if upload_kind and ("map+mh#" in headings) != (upload_kind == "Mobile homes"):
                    raise ValueError(f"The headings on page {number} do not match the {upload_kind.lower()} list.")
                columns = parsed
                table = table[1:]
            for cells in table:
                if len(cells) != len(columns):
                    raise ValueError(f"Unexpected column count on page {number}.")
                row = dict(zip(columns, [" ".join((s or "").split()) for s in cells], strict=True))
                parcel = row["Tax Map Number"]
                if not row["Item Number"].isdigit() or not parcel or parcel in seen:
                    raise ValueError(f"Incomplete or duplicate parcel on page {number}.")
                seen.add(parcel)
                bid = row.setdefault("Bid Amount", "").replace("$", "").replace(",", "").strip()
                if bid and not re.fullmatch(r"\d+(?:\.\d{1,2})?", bid):
                    raise ValueError(f"Unreadable bid on page {number}.")
                row["Bid Amount"] = bid
                rows.append(row)
            page.close()
    if not rows:
        raise ValueError("The county document contains no parcel rows.")
    return sorted(rows, key=lambda row: row["Tax Map Number"])


def fetch_listing(market=SPARTANBURG):
    source = market["page"]
    page = ListingPage(market)
    page.feed(download(source, source).decode("utf-8"))
    year = re.search(r"\b(20\d\d)\s+Delinquent Tax Sale Lists", " ".join(page.text), re.I)
    if not year:
        raise ValueError("Unrecognized county sale year.")

    def read_source(kind):
        links = page.links[kind]
        if len(links) != 1:
            raise ValueError(f"The county has not posted a recognizable {kind.lower()} list.")
        url, = links
        rows = read_list(download(url, source), upload_kind=kind)
        return {"url": url, "rows": rows}

    candidate = {"year": year[1], **read_source("Real estate")}
    if "Mobile homes" in market["lists"]:
        try:
            mobile = read_source("Mobile homes")
            for row in mobile["rows"]:
                row["Sale list"] = "Mobile homes"
            if {r["Tax Map Number"] for r in mobile["rows"]}.intersection(
                    r["Tax Map Number"] for r in candidate["rows"]):
                raise ValueError("The two lists contain overlapping sale identifiers.")
            candidate["mobile"] = mobile
        except Exception as exc:
            candidate["mobile"] = {"error": str(exc)}
    return candidate
