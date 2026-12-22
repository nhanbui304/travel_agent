import pytest

from travel_agent.services.destinations import (
	Destination,
	DestinationGuess,
	UnknownDestination,
	UnsupportedCountry,
	resolve_destination,
)


class FakeLLM:
	def __init__(self, kind="city", code=""):
		self.answer, self.asked = DestinationGuess(kind=kind, country_code=code), []

	def run(self, prompt, schema, **options):
		self.asked.append(prompt)
		return self.answer


def find(text, llm=None, hint=None):
	llm = llm or FakeLLM()
	return resolve_destination(text, llm, deadline=5, hint=hint), llm


def test_country_names_need_no_ai():
	found, llm = find("Singapore")
	assert found == Destination("Singapore", "SG") and llm.asked == []
	found, llm = find("Nhật Bản")
	assert found == Destination("Nhật Bản", "JP", ("Tokyo", "Osaka", "Kyoto")) and llm.asked == []


def test_a_city_with_its_country_or_a_hint_needs_no_ai():
	assert find("Kyoto, Nhật Bản")[0] == Destination("Kyoto, Nhật Bản", "JP")
	found, llm = find("Huế", hint="VN")
	assert found == Destination("Huế", "VN") and llm.asked == []


def test_a_hint_does_not_turn_a_big_country_into_a_city():
	assert find("Nhật Bản", hint="JP")[0].choose


def test_ai_places_an_unknown_city():
	found, llm = find("Kanazawa", FakeLLM("city", "jp"), hint="ZZ")
	assert found == Destination("Kanazawa", "JP") and len(llm.asked) == 1


def test_ai_may_know_the_country_by_another_name():
	assert find("Nippon", FakeLLM("country", "JP"))[0].choose == ("Tokyo", "Osaka", "Kyoto")


def test_places_the_app_cannot_plan():
	with pytest.raises(UnsupportedCountry):
		find("Thượng Hải", FakeLLM("city", "CN"))
	with pytest.raises(UnknownDestination):
		find("asdfgh", FakeLLM("unknown", ""))
	with pytest.raises(UnknownDestination):
		find("asdfgh", FakeLLM("city", ""))
