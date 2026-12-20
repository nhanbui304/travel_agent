from travel_agent.ui.streamlit_app import trip_link


def test_trip_link_appends_query_param():
	trip_id = "11111111-2222-3333-4444-555555555555"
	assert trip_link("http://localhost:8501/", trip_id) == f"http://localhost:8501/?trip={trip_id}"


def test_trip_link_strips_existing_query_and_fragment():
	trip_id = "11111111-2222-3333-4444-555555555555"
	assert (
		trip_link("https://x.streamlit.app/?trip=old#a", trip_id)
		== f"https://x.streamlit.app/?trip={trip_id}"
	)


def test_trip_link_preserves_missing_trailing_slash():
	trip_id = "11111111-2222-3333-4444-555555555555"
	assert trip_link("http://localhost:8501", trip_id) == f"http://localhost:8501?trip={trip_id}"


def test_trip_link_without_base_url():
	assert trip_link(None, "abc") == "?trip=abc"
