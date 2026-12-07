import json
from decimal import Decimal
from pathlib import Path

import psycopg
import streamlit as st

from saved_bids import BidStore, connect, initialize, legacy_record, needs_review

ready = st.cache_resource(show_spinner=False)(initialize)
OUTCOMES = ["Planning", "Won", "Outbid"]


def recovery_copy():
    with st.expander("Recover bids from this browser"):
        st.caption("On the device and browser where you saved your bids, download the recovery file. After signing in, import it into your account below.")
        st.iframe(Path(__file__).with_name("bid_recovery.html").read_text(), height=105,
                  alt="Download a copy of browser-saved bids")


def import_copy(store, current):
    with st.expander("Import a browser recovery file"):
        upload = st.file_uploader("Saved bids JSON", type="json")
        if not upload:
            return
        try:
            data = json.loads(upload.getvalue())
            if data["format"] != "bidsift-spartanburg-v1" or not isinstance(data["records"], list):
                raise ValueError()
            records = [legacy_record(p) for p in data["records"]]
        except (KeyError, TypeError, ValueError, UnicodeError):
            st.error("Choose a BidSift browser recovery file.")
            return
        candidates = {}
        for parcel, details in records:
            if parcel not in current and details not in candidates.setdefault(parcel, []):
                candidates[parcel].append(details)
        unique = {p: items[0] for p, items in candidates.items() if len(items) == 1}
        if unique and st.button(f"Import {len(unique)} new properties"):
            with store.db.transaction():
                for parcel, details in unique.items():
                    store.add(parcel, details)
            st.rerun()
        # Show separate legacy entries even when multiple sale filenames used the same parcel.
        for index, (parcel, details) in enumerate(records):
            saved = current.get(parcel)
            if saved and all(saved["details"].get(k) == details[k] for k in ("notes", "status", "cents")):
                continue
            show_details(parcel, details)
            if saved:
                st.caption("Account entry for comparison")
                show_details(parcel, saved["details"])
            label = "Use these recovered notes and bid" if saved else "Import property"
            if st.button(label, key=f"import_bid_{upload.file_id}_{index}"):
                if saved:
                    edit(store, saved, {**saved["details"], **{k: details[k] for k in ("notes", "status", "cents")}})
                else:
                    store.add(parcel, details)
                    st.rerun()
        if records and not any(p not in current for p, _ in records):
            st.caption("All parcel numbers in this file already have an account entry.")


def show_details(parcel, d):
    st.text(f"{d['address'] or 'Address unavailable'} · {parcel}")
    st.text(f"Owner: {d.get('owner') or 'Unavailable'} · {d['kind']}\nSaved from: {d['source']}\n"
            f"Opening bid: {d.get('opening') or 'Unpublished'} · Outcome: {d['status']} · Final bid: "
            + ("Unrecorded" if d['cents'] is None else f"${d['cents']/100:,.2f}"))
    if d['notes']:
        st.text(d['notes'])


def edit(store, row, updated=None):
    if not store.change(row, updated):
        st.warning("This property changed on another device. Refresh the list before editing it again.")
    else:
        st.rerun()


def saved_list(store, properties, selected, source, compare, includes_mobile, event):
    pending = st.session_state.get("bid_to_add")
    if pending in properties:
        store.add(pending, properties[pending])
        st.session_state.pop("bid_to_add", None)
    if selected in properties:
        if st.button("Add selected property to my bid list"):
            store.add(selected, properties[selected])
    elif not selected:
        st.caption("Choose a property on the map or find it by address above to add it.")
    st.button("Refresh saved bids")
    rows = store.rows()
    comparison_key = ("bid_comparison_event", *store.scope)
    explicit = compare and st.button("Compare saved bids with the loaded sale list")
    if compare and (explicit or (event and st.session_state.get(str(comparison_key)) != event)):
        store.accept_list(source, properties, includes_mobile)
        st.session_state[str(comparison_key)] = event
    comparison = store.comparison()
    signature = comparison.get("signature")
    ids = set(comparison.get("ids", []))
    missing = {r["parcel"] for r in rows if needs_review(r, ids, signature, comparison.get("includes_mobile"))}
    if missing:
        st.warning(f"{len(missing)} saved properties are absent from {comparison['source']}. Review each one below.")
    for row in rows:
        d = row["details"]
        parcel = row["parcel"]
        review = parcel in missing
        with st.expander(f"{d['address'] or 'Address unavailable'} · {parcel}", expanded=review):
            show_details(parcel, d)
            key = f"bid_{parcel}_{row['revision']}"
            if review:
                st.caption("Missing from the compared county list. Keep this property or confirm removal below.")
                if st.button("Keep on my bid list", key=key+"_keep"):
                    edit(store, row, {**d, "kept_on": signature})
            with st.form(key):
                status = st.selectbox("Outcome", OUTCOMES, index=OUTCOMES.index(d["status"]))
                amount = st.number_input("Actual final bid ($)", min_value=0.0, step=0.01,
                                         value=None if d["cents"] is None else d["cents"]/100)
                notes = st.text_area("Notes", value=d["notes"])
                if st.form_submit_button("Save changes"):
                    cents = None if amount is None else int(Decimal(str(amount)).quantize(Decimal(".01")) * 100)
                    edit(store, row, {**d, "notes": notes, "status": status, "cents": cents})
            confirm = st.checkbox("Remove this property and its saved bid details", key=key+"_confirm")
            if st.button("Confirm removal", key=key+"_remove", disabled=not confirm):
                edit(store, row)
    if not rows:
        st.caption("Your account bid list is empty.")
    won = [r["details"]["cents"] for r in rows if r["details"]["status"] == "Won"]
    st.metric("Total spent", f"${sum(v or 0 for v in won)/100:,.2f}")
    if None in won:
        st.caption(f"{won.count(None)} winning bids have no recorded amount.")
    recovery_copy()
    import_copy(store, {r["parcel"]: r for r in rows})
    return [r["parcel"] for r in rows], len(missing)


def account_bids(county, properties, selected, source, compare, includes_mobile, event):
    try:
        url = st.secrets.get("bid_database_url")
        auth = st.secrets.get("auth", {})
    except FileNotFoundError:
        url, auth = None, {}
    if not url or not auth:
        st.info("Account bid storage needs sign-in and database configuration. You can recover existing bids below.")
    elif not st.user.is_logged_in:
        st.button("Sign in to My Bid List", on_click=st.login)
    elif st.user.get("iss") and st.user.get("sub"):
        identity = json.dumps([st.user["iss"], st.user["sub"]])
        st.caption(f"Signed in as {st.user.get('email') or st.user.get('name') or 'BidSift user'}")
        st.button("Sign out", on_click=st.logout)
        try:
            ready(url)
            with connect(url) as db:
                return saved_list(BidStore(db, identity, county), properties, selected, source, compare, includes_mobile, event)
        except psycopg.Error:
            st.error("Saved bids are unavailable. Retry after the database connection is restored.")
    else:
        st.error("The sign-in provider did not return an account identifier.")
    recovery_copy()
    return [], 0
