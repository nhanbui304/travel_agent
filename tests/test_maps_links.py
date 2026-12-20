from urllib.parse import parse_qs, urlparse

from travel_agent.services.maps_links import day_directions_urls, place_url


def test_place_url_encodes_vietnamese_text():
	url = place_url("Văn Miếu - Quốc Tử Giám", "Hà Nội")
	parsed = urlparse(url)
	params = parse_qs(parsed.query)

	assert url.startswith("https://www.google.com/maps/search/?")
	assert params["api"] == ["1"]
	assert params["query"] == ["Văn Miếu - Quốc Tử Giám, Hà Nội"]
	assert "Văn" not in url  # properly percent-encoded


def test_day_directions_urls_fewer_than_two_returns_empty():
	assert day_directions_urls([], "Hà Nội", "motorbike") == []
	assert day_directions_urls(["Hồ Gươm"], "Hà Nội", "motorbike") == []


def test_day_directions_urls_travelmodes():
	locs = ["Hồ Gươm", "Văn Miếu", "Lăng Bác"]

	for transport, expected_mode in (
		("motorbike", "driving"),
		("car", "driving"),
		("walk", "walking"),
	):
		urls = day_directions_urls(locs, "Hà Nội", transport)
		assert len(urls) == 1
		params = parse_qs(urlparse(urls[0]).query)
		assert params["travelmode"] == [expected_mode]
		assert params["origin"] == ["Hồ Gươm, Hà Nội"]
		assert params["destination"] == ["Lăng Bác, Hà Nội"]
		assert params["waypoints"] == ["Văn Miếu, Hà Nội"]


def test_day_directions_urls_splits_over_nine_waypoints():
	# 11 stops = origin + 9 waypoints + destination -> single URL
	eleven = [f"Điểm {i}" for i in range(1, 12)]
	urls_11 = day_directions_urls(eleven, "Hà Nội", "motorbike")
	assert len(urls_11) == 1
	assert len(parse_qs(urlparse(urls_11[0]).query)["waypoints"][0].split("|")) == 9

	# 13 stops -> 2 URLs; second URL starts at previous URL's last stop (Điểm 11)
	thirteen = [f"Điểm {i}" for i in range(1, 14)]
	urls_13 = day_directions_urls(thirteen, "Hà Nội", "car")
	assert len(urls_13) == 2

	first = parse_qs(urlparse(urls_13[0]).query)
	second = parse_qs(urlparse(urls_13[1]).query)
	assert first["origin"] == ["Điểm 1, Hà Nội"]
	assert first["destination"] == ["Điểm 11, Hà Nội"]
	assert len(first["waypoints"][0].split("|")) == 9
	assert second["origin"] == ["Điểm 11, Hà Nội"]
	assert second["waypoints"] == ["Điểm 12, Hà Nội"]
	assert second["destination"] == ["Điểm 13, Hà Nội"]
