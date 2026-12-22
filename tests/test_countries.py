import pytest

from travel_agent.services.countries import COUNTRIES, find_country, get_country


@pytest.mark.parametrize(
	("text", "code"),
	[("singapore", "SG"), ("Sing", "SG"), ("Nhật", "JP"), ("nhat ban", "JP"), ("Japan", "JP"), ("Hồng Kông", "HK"), ("Việt Nam", "VN")],
)
def test_finds_a_country_by_any_of_its_names(text, code):
	assert find_country(text).code == code


@pytest.mark.parametrize("text", ["Huế", "Trung Quốc", "", "Nhật Bản và Hàn Quốc"])
def test_other_text_is_no_country(text):
	assert find_country(text) is None


def test_an_unknown_code_counts_as_vietnam():
	assert get_country("ZZ").code == "VN"
	assert get_country("sg").currency == "SGD"


def test_small_countries_need_no_city():
	assert COUNTRIES["SG"].cities == ()
	assert COUNTRIES["JP"].cities == ("Tokyo", "Osaka", "Kyoto")
