from agno.run.agent import RunErrorEvent, RunOutput
from agno.run.base import RunStatus
import httpx
import pytest

from travel_agent.agents import llm as llm_module
from travel_agent.agents.llm import StructuredLLM, classify_error, create_chat_model
from travel_agent.config.settings import Settings
from travel_agent.models.llm_schemas import PlanDraft


def _install_fake_agent(monkeypatch, outcomes):
	"""Replace llm.Agent with a fake recording model settings and use_json_mode."""
	queue = list(outcomes)
	calls = []

	class FakeAgent:
		def __init__(self, *, model, description="", instructions=None, output_schema=None, use_json_mode=False):
			self.model = model
			self.description = description
			self.instructions = instructions
			self.output_schema = output_schema
			self.use_json_mode = use_json_mode

		def run(self, prompt, stream=False, images=None):
			calls.append(
				{
					"prompt": prompt,
					"stream": stream,
					"images": images,
					"model_id": self.model.id,
					"timeout": self.model.timeout,
					"use_json_mode": self.use_json_mode,
					"output_schema": self.output_schema,
				}
			)
			outcome = queue.pop(0)
			if isinstance(outcome, Exception):
				raise outcome
			return outcome

	monkeypatch.setattr(llm_module, "Agent", FakeAgent)
	return calls


def test_run_returns_schema_instance(monkeypatch):
	expected = PlanDraft(days=[])
	calls = _install_fake_agent(monkeypatch, [RunOutput(content=expected, status=RunStatus.completed)])
	client = StructuredLLM(Settings(llm_api_key="test-key"), sleep=lambda _: None)

	result = client.run("p", PlanDraft, step="lập lịch", deadline=60)

	assert result is expected
	assert len(calls) == 1
	assert calls[0]["stream"] is False
	assert calls[0]["output_schema"] is PlanDraft


def test_run_validates_string_content(monkeypatch):
	raw = '{"days":[{"day":1,"title":"HN","activities":[]}]}'
	_install_fake_agent(monkeypatch, [RunOutput(content=raw, status=RunStatus.completed)])
	client = StructuredLLM(Settings(llm_api_key="test-key"), sleep=lambda _: None)

	result = client.run("p", PlanDraft, step="lập lịch", deadline=60)

	assert isinstance(result, PlanDraft)
	assert result.days[0].title == "HN"


def test_transient_retries_with_backoff(monkeypatch):
	sleeps = []
	calls = _install_fake_agent(
		monkeypatch,
		[
			RunOutput(content="HTTP 503: overloaded", status=RunStatus.error),
			httpx.ReadTimeout("timed out"),
			RunOutput(content=PlanDraft(days=[]), status=RunStatus.completed),
		],
	)
	client = StructuredLLM(Settings(llm_api_key="test-key"), sleep=sleeps.append)

	result = client.run("p", PlanDraft, step="lập lịch", deadline=60)

	assert isinstance(result, PlanDraft)
	assert sleeps == [5, 10]
	assert len(calls) == 3
	assert [c["model_id"] for c in calls] == ["gemini-3.5-flash-lite"] * 3


def test_client_error_not_retried(monkeypatch):
	calls = _install_fake_agent(
		monkeypatch,
		[RunOutput(content="HTTP 401: invalid key", status=RunStatus.error)],
	)
	client = StructuredLLM(Settings(llm_api_key="test-key"), sleep=lambda _: None)

	with pytest.raises(RuntimeError, match="401"):
		client.run("p", PlanDraft, step="lập lịch", deadline=60)

	assert len(calls) == 1


def test_error_event_message_kept(monkeypatch):
	calls = _install_fake_agent(
		monkeypatch,
		[
			RunOutput(
				content="",
				status=RunStatus.error,
				events=[RunErrorEvent(content="HTTP 403: denied")],
			)
		],
	)
	client = StructuredLLM(Settings(llm_api_key="test-key"), sleep=lambda _: None)

	with pytest.raises(RuntimeError, match="403"):
		client.run("p", PlanDraft, step="lập lịch", deadline=60)

	assert len(calls) == 1


def test_quota_switches_to_gemma_for_rest_of_run(monkeypatch):
	sleeps = []
	calls = _install_fake_agent(
		monkeypatch,
		[
			RunOutput(content="HTTP 429: RESOURCE_EXHAUSTED", status=RunStatus.error),
			RunOutput(content=PlanDraft(days=[]), status=RunStatus.completed),
			RunOutput(content=PlanDraft(days=[]), status=RunStatus.completed),
		],
	)
	client = StructuredLLM(Settings(llm_api_key="test-key", llm_second_model=""), sleep=sleeps.append)

	first = client.run("p1", PlanDraft, step="nghiên cứu", deadline=45)
	second = client.run("p2", PlanDraft, step="lập lịch", deadline=60)

	assert isinstance(first, PlanDraft)
	assert isinstance(second, PlanDraft)
	assert client.used_fallback is True
	assert calls[1]["model_id"] == "gemma-4-31b-it"
	assert calls[1]["timeout"][1] == 180
	assert calls[2]["model_id"] == "gemma-4-31b-it"
	assert calls[2]["timeout"][1] == 180
	assert sleeps == []


def test_transient_exhausted_tries_fallback_once(monkeypatch):
	sleeps = []
	calls = _install_fake_agent(
		monkeypatch,
		[RunOutput(content="HTTP 503: busy", status=RunStatus.error)] * 4
		+ [RunOutput(content=PlanDraft(days=[]), status=RunStatus.completed)],
	)
	client = StructuredLLM(Settings(llm_api_key="test-key", llm_second_model=""), sleep=sleeps.append)

	result = client.run("p", PlanDraft, step="lập lịch", deadline=60)

	assert isinstance(result, PlanDraft)
	assert len(calls) == 5
	assert calls[4]["model_id"] == "gemma-4-31b-it"
	assert sleeps == [5, 10, 20]


def test_no_fallback_for_other_base_url(monkeypatch):
	calls = _install_fake_agent(
		monkeypatch,
		[RunOutput(content="HTTP 503: busy", status=RunStatus.error)] * 5,
	)
	cfg = Settings(llm_api_key="test-key", llm_base_url="https://api.openai.com/v1")
	client = StructuredLLM(cfg, sleep=lambda _: None)

	with pytest.raises(RuntimeError, match="503"):
		client.run("p", PlanDraft, step="lập lịch", deadline=60)

	assert len(calls) == 4


def test_no_fallback_when_disabled(monkeypatch):
	calls = _install_fake_agent(
		monkeypatch,
		[RunOutput(content="HTTP 429: RESOURCE_EXHAUSTED", status=RunStatus.error)],
	)
	cfg = Settings(llm_api_key="test-key", llm_second_model="", llm_fallback_model="")
	client = StructuredLLM(cfg, sleep=lambda _: None)

	with pytest.raises(RuntimeError, match="429"):
		client.run("p", PlanDraft, step="lập lịch", deadline=60)

	assert len(calls) == 1


def test_schema_error_switches_to_json_mode(monkeypatch):
	sleeps = []
	calls = _install_fake_agent(
		monkeypatch,
		[
			RunOutput(content="HTTP 400: Invalid response_format", status=RunStatus.error),
			RunOutput(content=PlanDraft(days=[]), status=RunStatus.completed),
		],
	)
	client = StructuredLLM(Settings(llm_api_key="test-key"), sleep=sleeps.append)

	result = client.run("p", PlanDraft, step="lập lịch", deadline=60)

	assert isinstance(result, PlanDraft)
	assert len(calls) == 2
	assert calls[0]["use_json_mode"] is False
	assert calls[1]["use_json_mode"] is True
	assert sleeps == []


def test_invalid_json_counts_as_transient(monkeypatch):
	sleeps = []
	calls = _install_fake_agent(
		monkeypatch,
		[
			RunOutput(content='{"days": [', status=RunStatus.completed),
			RunOutput(content=PlanDraft(days=[]), status=RunStatus.completed),
		],
	)
	client = StructuredLLM(Settings(llm_api_key="test-key"), sleep=sleeps.append)

	result = client.run("p", PlanDraft, step="lập lịch", deadline=60)

	assert isinstance(result, PlanDraft)
	assert len(calls) == 2
	assert sleeps == [5]


def test_chat_model_timeout_tuple():
	cfg = Settings(llm_api_key="k")
	gemma = create_chat_model(cfg, "gemma-4-31b-it", 180)
	gemini = create_chat_model(cfg, "gemini-3.5-flash-lite", 45)
	other = create_chat_model(cfg, "gpt-4o-mini", 60)

	assert gemma.timeout == (90, 180, 90, 90)
	assert gemma.reasoning_effort == "none"
	assert gemma.retries == 0
	assert gemma.max_retries == 0
	assert gemini.timeout == (90, 45, 90, 90)
	assert gemini.reasoning_effort == "none"
	assert other.timeout == (90, 60, 90, 90)
	assert other.reasoning_effort is None


def test_classify_error_priority():
	assert classify_error("HTTP 429: quota exceeded") == "quota"
	assert classify_error("RESOURCE_EXHAUSTED") == "quota"
	assert classify_error("HTTP 400: Invalid response_format") == "schema"
	assert classify_error("HTTP 400: bad json_schema") == "schema"
	assert classify_error("HTTP 403: PERMISSION_DENIED") == "client"
	assert classify_error("Invalid api key") == "client"
	assert classify_error("HTTP 503: overloaded") == "transient"


def test_compatible_openai_chat_prefixes_status_code(monkeypatch):
	from agno.exceptions import ModelProviderError
	from agno.models.openai import OpenAIChat

	def raise_provider_error(self, *args, **kwargs):
		raise ModelProviderError(message="denied", status_code=403)

	monkeypatch.setattr(OpenAIChat, "invoke", raise_provider_error)
	model = create_chat_model(Settings(llm_api_key="k"))

	with pytest.raises(ModelProviderError, match="HTTP 403: denied"):
		model.invoke([], None)


def test_validation_error_with_client_or_quota_text_is_transient(monkeypatch):
	sleeps = []
	calls = _install_fake_agent(
		monkeypatch,
		[
			RunOutput(content='{"address": "400 404 429 quota"}', status=RunStatus.completed),
			RunOutput(content=PlanDraft(days=[]), status=RunStatus.completed),
		],
	)
	client = StructuredLLM(Settings(llm_api_key="test-key"), sleep=sleeps.append)

	result = client.run("p", PlanDraft, step="lập lịch", deadline=60)

	assert isinstance(result, PlanDraft)
	assert len(calls) == 2
	assert [c["model_id"] for c in calls] == ["gemini-3.5-flash-lite", "gemini-3.5-flash-lite"]
	assert client.used_fallback is False
	assert sleeps == [5]


def test_transient_exhausted_tries_fallback_only_once(monkeypatch):
	sleeps = []
	calls = _install_fake_agent(
		monkeypatch,
		[RunOutput(content="HTTP 503: busy", status=RunStatus.error)] * 6,
	)
	client = StructuredLLM(Settings(llm_api_key="test-key", llm_second_model=""), sleep=sleeps.append)

	with pytest.raises(RuntimeError, match="503"):
		client.run("p", PlanDraft, step="lập lịch", deadline=60)

	assert len(calls) == 5
	assert calls[4]["model_id"] == "gemma-4-31b-it"
	assert client.used_fallback is False
	assert sleeps == [5, 10, 20]


def test_friendly_llm_error_messages():
	from travel_agent.agents.llm import friendly_llm_error

	overloaded = 'Bước nghiên cứu lỗi khi gọi LLM: HTTP 503: [{"error": {"code": 503, "status": "UNAVAILABLE"}}]'
	assert "quá tải" in friendly_llm_error(overloaded)
	assert "{" not in friendly_llm_error(overloaded)
	assert "hết lượt" in friendly_llm_error("HTTP 429: RESOURCE_EXHAUSTED")
	assert "API key" in friendly_llm_error("HTTP 401: invalid api key")
	assert friendly_llm_error("LLM không trả về lịch trình hợp lệ: thiếu ngày 2") == (
		"LLM không trả về lịch trình hợp lệ: thiếu ngày 2"
	)


def test_run_passes_images_to_agent(monkeypatch):
	calls = _install_fake_agent(
		monkeypatch,
		[
			RunOutput(content="HTTP 429: RESOURCE_EXHAUSTED", status=RunStatus.error),
			RunOutput(content=PlanDraft(days=[]), status=RunStatus.completed),
		],
	)
	client = StructuredLLM(Settings(llm_api_key="test-key"), sleep=lambda _: None)

	result = client.run(
		"đọc ảnh",
		PlanDraft,
		step="chat",
		deadline=60,
		images=[(b"\x89PNGfake", "png")],
	)

	assert isinstance(result, PlanDraft)
	assert len(calls) == 2
	for call in calls:
		imgs = call["images"]
		assert imgs is not None and len(imgs) == 1
		assert imgs[0].content == b"\x89PNGfake"
		assert imgs[0].format == "png"


def test_run_without_images_unchanged(monkeypatch):
	calls = _install_fake_agent(
		monkeypatch,
		[RunOutput(content=PlanDraft(days=[]), status=RunStatus.completed)],
	)
	client = StructuredLLM(Settings(llm_api_key="test-key"), sleep=lambda _: None)

	result = client.run("p", PlanDraft, step="chat", deadline=60)

	assert isinstance(result, PlanDraft)
	assert len(calls) == 1
	assert not calls[0]["images"]


FIRST, SECOND, LAST = "gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemma-4-31b-it"


def _failed(text):
	return RunOutput(content=text, status=RunStatus.error)


def _done():
	return RunOutput(content=PlanDraft(days=[]), status=RunStatus.completed)


NO_CALLS_LEFT = "HTTP 429: RESOURCE_EXHAUSTED"


def _asked(monkeypatch, outcomes, steps=1, **settings):
	calls = _install_fake_agent(monkeypatch, outcomes)
	client = StructuredLLM(Settings(llm_api_key="test-key", **settings), sleep=lambda _: None)
	for _ in range(steps):
		client.run("p", PlanDraft, step="lập lịch", deadline=60)
	return client, [call["model_id"] for call in calls]


def test_second_model_answers_when_the_first_is_used_up_and_the_first_is_asked_again(monkeypatch):
	client, asked = _asked(monkeypatch, [_failed(NO_CALLS_LEFT), _done(), _done()], steps=2)
	assert asked == [FIRST, SECOND, FIRST]
	assert client.used_fallback is False


def test_last_model_only_when_both_are_used_up(monkeypatch):
	client, asked = _asked(monkeypatch, [_failed(NO_CALLS_LEFT)] * 2 + [_done()] * 2, steps=2)
	assert asked == [FIRST, SECOND, LAST, LAST]
	assert client.used_fallback is True


def test_second_model_helps_when_the_first_is_overloaded(monkeypatch):
	_, asked = _asked(monkeypatch, [_failed("HTTP 503: busy")] * 4 + [_done()])
	assert asked == [FIRST] * 4 + [SECOND]


def test_a_second_model_that_is_gone_does_not_stop_the_last(monkeypatch):
	_, asked = _asked(monkeypatch, [_failed(NO_CALLS_LEFT), _failed("HTTP 404: no such model"), _done()])
	assert asked == [FIRST, SECOND, LAST]


def test_second_model_works_without_a_last_one(monkeypatch):
	_, asked = _asked(monkeypatch, [_failed(NO_CALLS_LEFT), _done()], llm_fallback_model="")
	assert asked == [FIRST, SECOND]
	with pytest.raises(RuntimeError, match="429"):
		_asked(monkeypatch, [_failed(NO_CALLS_LEFT)] * 2, llm_fallback_model="")


def test_the_same_model_is_not_asked_twice(monkeypatch):
	_, asked = _asked(monkeypatch, [_failed(NO_CALLS_LEFT), _done()], llm_second_model=FIRST)
	assert asked == [FIRST, LAST]
