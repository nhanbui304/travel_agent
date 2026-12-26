import pytest

from travel_agent.services.destinations import (
	_INSTRUCTIONS,
	Destination,
	DestinationGuess,
	UnknownDestination,
	UnsupportedCountry,
	resolve_destination,
)

EXTRA_INSTRUCTION = (
	"Chỉ xét phần Điểm đến có phải địa danh ở nước đó không; "
	"tên nước đi kèm không làm một từ vô nghĩa thành địa danh."
)


class FakeLLM:
	def __init__(self, kind="city", code=""):
		self.answer, self.asked, self.instructions = DestinationGuess(kind=kind, country_code=code), [], []

	def run(self, prompt, schema, **options):
		self.asked.append(prompt)
		self.instructions.append(options.get("instructions"))
		return self.answer


def find(text, llm=None, hint=None):
	llm = llm or FakeLLM()
	return resolve_destination(text, llm, deadline=5, hint=hint), llm


def test_country_names_need_no_ai():
	found, llm = find("Singapore")
	assert found == Destination("Singapore", "SG") and llm.asked == []
	found, llm = find("Nhật Bản")
	assert found == Destination("Nhật Bản", "JP", ("Tokyo", "Osaka", "Kyoto")) and llm.asked == []
	found, llm = find("Japan")
	assert found == Destination("Japan", "JP", ("Tokyo", "Osaka", "Kyoto")) and llm.asked == []


@pytest.mark.parametrize(
	("text", "code"),
	[("Kyoto, Nhật Bản", "JP"), ("kyoto, Japan", "JP"), ("Da Nang, Việt Nam", "VN")],
)
def test_a_featured_city_with_its_country_needs_no_ai(text, code):
	found, llm = find(text)
	assert found == Destination(text, code) and llm.asked == []


def test_a_hint_needs_no_ai():
	found, llm = find("Huế", hint="VN")
	assert found == Destination("Huế", "VN") and llm.asked == []


@pytest.mark.parametrize(
	("text", "expected"),
	[
		(", Nhật Bản", Destination("Nhật Bản", "JP", ("Tokyo", "Osaka", "Kyoto"))),
		("  , Japan", Destination("Nhật Bản", "JP", ("Tokyo", "Osaka", "Kyoto"))),
		(", Singapore", Destination("Singapore", "SG")),
	],
)
def test_empty_before_a_named_country_acts_like_typing_only_the_country(text, expected):
	found, llm = find(text)
	assert found == expected and llm.asked == []


def test_a_hint_does_not_turn_a_big_country_into_a_city():
	assert find("Nhật Bản", hint="JP")[0].choose
	found, llm = find(", Nhật Bản", hint="JP")
	assert found == Destination("Nhật Bản", "JP", ("Tokyo", "Osaka", "Kyoto")) and llm.asked == []


@pytest.mark.parametrize(
	("text", "expected_prompt", "code"),
	[
		("Nick, Nhật Bản", "Điểm đến: Nick\nNước người dùng ghi: Nhật Bản", ""),
		("Nick, Japan", "Điểm đến: Nick\nNước người dùng ghi: Nhật Bản", "JP"),
		("con mèo, Vietnam", "Điểm đến: con mèo\nNước người dùng ghi: Việt Nam", ""),
	],
)
def test_a_non_place_with_a_named_country_is_checked_split_and_refused(text, expected_prompt, code):
	llm = FakeLLM("unknown", code)
	with pytest.raises(UnknownDestination):
		find(text, llm)
	assert llm.asked == [expected_prompt]
	assert llm.instructions == [[*_INSTRUCTIONS, EXTRA_INSTRUCTION]]


@pytest.mark.parametrize("code", ["JP", "", "CN", "US"])
def test_an_accepted_place_with_a_named_country_keeps_the_typed_country(code):
	found, llm = find("Kanazawa, Nhật Bản", FakeLLM("city", code))
	assert found == Destination("Kanazawa, Nhật Bản", "JP")
	assert llm.asked == ["Điểm đến: Kanazawa\nNước người dùng ghi: Nhật Bản"]
	assert llm.instructions == [[*_INSTRUCTIONS, EXTRA_INSTRUCTION]]


@pytest.mark.parametrize("code", ["JP", "", "CN", "US"])
def test_a_country_answer_with_a_named_country_returns_whole_typed_country(code):
	found, llm = find("Nippon, Nhật Bản", FakeLLM("country", code))
	assert found == Destination("Nippon, Nhật Bản", "JP", ("Tokyo", "Osaka", "Kyoto"))
	assert llm.asked == ["Điểm đến: Nippon\nNước người dùng ghi: Nhật Bản"]


def test_ai_places_an_unknown_city_without_a_named_country():
	found, llm = find("Kanazawa", FakeLLM("city", "jp"), hint="ZZ")
	assert found == Destination("Kanazawa", "JP")
	assert llm.asked == ["Điểm đến: Kanazawa"]
	assert llm.instructions == [_INSTRUCTIONS]


def test_a_comma_not_followed_by_a_country_behaves_like_before():
	found, llm = find("Paris, Texas", FakeLLM("city", "US"))
	assert found == Destination("Paris, Texas", "US")
	assert llm.asked == ["Điểm đến: Paris, Texas"]
	assert llm.instructions == [_INSTRUCTIONS]


def test_ai_may_know_the_country_by_another_name():
	assert find("Nippon", FakeLLM("country", "JP"))[0].choose == ("Tokyo", "Osaka", "Kyoto")


def test_places_the_app_cannot_plan():
	with pytest.raises(UnsupportedCountry):
		find("Thượng Hải", FakeLLM("city", "CN"))
	with pytest.raises(UnknownDestination):
		find("asdfgh", FakeLLM("unknown", ""))
	with pytest.raises(UnknownDestination):
		find("asdfgh", FakeLLM("city", ""))
