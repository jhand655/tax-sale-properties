"""Private, durable bid lists. Every query is scoped to a verified identity and county."""
import hashlib
import json
import uuid

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


class BidStore:
    def __init__(self, db, identity, county):
        self.db = db
        self.scope = (identity, county)

    def comparison(self):
        row = self.db.execute(
            "SELECT comparison FROM bidsift_bid_comparisons WHERE identity=%s AND county=%s", self.scope
        ).fetchone()
        return row["comparison"] if row else {}

    def accept_list(self, source, ids, includes_mobile):
        comparison = {"source": source, "ids": sorted(ids), "includes_mobile": includes_mobile,
                      "signature": list_signature(source, ids)}
        self.db.execute(
            "INSERT INTO bidsift_bid_comparisons (identity,county,comparison) VALUES (%s,%s,%s) "
            "ON CONFLICT (identity,county) DO UPDATE SET comparison=excluded.comparison",
            (*self.scope, Jsonb(comparison)),
        )

    def rows(self):
        return self.db.execute(
            "SELECT parcel, details, revision FROM bidsift_saved_bids "
            "WHERE identity=%s AND county=%s ORDER BY added DESC, parcel", self.scope
        ).fetchall()

    def add(self, parcel, details):
        return self.db.execute(
            "INSERT INTO bidsift_saved_bids (identity,county,parcel,details,revision) "
            "VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
            (*self.scope, parcel, Jsonb(details), uuid.uuid4().hex),
        ).rowcount

    def change(self, row, details=None):
        where = " WHERE identity=%s AND county=%s AND parcel=%s AND revision=%s"
        args = (*self.scope, row["parcel"], row["revision"])
        if details is None:
            return self.db.execute("DELETE FROM bidsift_saved_bids" + where, args).rowcount
        return self.db.execute(
            "UPDATE bidsift_saved_bids SET details=%s,revision=%s" + where,
            (Jsonb(details), uuid.uuid4().hex, *args),
        ).rowcount


def connect(url):
    return psycopg.connect(url, connect_timeout=5, row_factory=dict_row, autocommit=True)


def initialize(url):
    with connect(url) as db, db.transaction():
        db.execute("SELECT pg_advisory_xact_lock(487120318)")
        db.execute("""CREATE TABLE IF NOT EXISTS bidsift_bid_comparisons (
            identity text NOT NULL, county text NOT NULL, comparison jsonb NOT NULL,
            PRIMARY KEY(identity,county)
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS bidsift_saved_bids (
            identity text NOT NULL, county text NOT NULL, parcel text NOT NULL,
            details jsonb NOT NULL, revision text NOT NULL,
            added timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(identity,county,parcel)
        )""")


def list_signature(label, ids):
    return hashlib.sha256(json.dumps([label, sorted(ids)]).encode()).hexdigest()


def needs_review(row, ids, signature, includes_mobile):
    details = row["details"]
    return bool(signature and row["parcel"] not in ids
                and (includes_mobile or details.get("kind") != "Mobile homes")
                and details.get("kept_on") != signature)


def legacy_record(record):
    parcel = str(record["id"]).strip().upper()
    cents = record.get("cents")
    if not parcel or record.get("status") not in ("Won", "Planning", "Outbid"):
        raise ValueError("Unrecognized saved property.")
    if cents is not None and (type(cents) is not int or cents < 0):
        raise ValueError("Unrecognized saved amount.")
    address = str(record.get("address") or "")
    return parcel, dict(address=address.removeprefix("Mobile home · "), source=str(record.get("sale") or ""),
                        owner="", opening="", kind="Mobile homes" if address.startswith("Mobile home · ") else "Real estate",
                        status=record["status"], cents=cents, notes=str(record.get("notes") or ""))
