from streamlit.testing.v1 import AppTest
import tax_sale_app as app
from test_app import feature, launch, sale_df


def test_address_selection_drives_comps_and_title(monkeypatch):
    monkeypatch.setattr(app, "county_candidate", lambda: (None, "Offline", "now"))
    monkeypatch.setattr(app, "load_tax_sale_file", lambda _: sale_df.copy())
    monkeypatch.setattr(app, "fetch_parcels", lambda _: {"features": [feature()]})
    monkeypatch.setattr(app, "render_recorder_search", lambda *args: None)
    test = AppTest.from_function(launch).run(timeout=20)
    assert not test.exception
    test.text_input(key="address_query").input("address").run()
    match = test.selectbox(key="address_match")
    assert match.options == ["Address · Owner · 001"]
    match.set_value("001").run()
    assert test.session_state.selected_property == "001"
    for label, metric in [("Value & Comps", "County appraised value"), ("Lien review", "Current Bid")]:
        test.session_state.property_workspace = label
        test.run()
        assert not test.exception
        assert any(item.label == metric for item in test.metric)


def test_map_popup_updates_shared_property(monkeypatch):
    import streamlit as st

    monkeypatch.setattr(app, "county_candidate", lambda: (None, "Offline", "now"))
    monkeypatch.setattr(app, "load_tax_sale_file", lambda _: sale_df.copy())
    monkeypatch.setattr(app, "fetch_parcels", lambda _: {"features": [feature()]})

    def map_component(map_object, *, key, on_change, **kwargs):
        assert "selectedParcel" in map_object.get_root().render()
        def click():
            st.session_state[key] = {"selectedParcel": "001"}
            on_change()
        st.button("Simulate map selection", on_click=click)

    monkeypatch.setattr(app, "st_folium", map_component)
    test = AppTest.from_function(launch).run(timeout=20)
    next(button for button in test.button if button.label == "Simulate map selection").click().run()
    assert not test.exception
    assert test.session_state.selected_property == "001"
    assert any("Address · Owner · 001" in item.value for item in test.markdown)
