from collections.abc import Sequence
import logging
import re
import time
from typing import Literal, TypeVar

from agno.agent import Agent
from agno.exceptions import ModelAuthenticationError, ModelProviderError
from agno.media import Image
from agno.models.openai import OpenAIChat
from agno.run.agent import RunErrorEvent, RunOutput
from agno.run.base import RunStatus
from pydantic import BaseModel, ValidationError

from travel_agent.config.settings import Settings

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)
ErrorKind = Literal["quota", "schema", "client", "transient"]

# Agno adds these internal keys to tool definitions. OpenAI ignores them, but strict
# OpenAI-compatible endpoints (e.g. Gemini) reject the request with HTTP 400.
_INTERNAL_TOOL_KEYS = ("requires_confirmation", "external_execution", "approval_type")

_QUOTA_RE = re.compile(r"\b429\b|RESOURCE_EXHAUSTED|quota", re.IGNORECASE)
_BAD_REQUEST_RE = re.compile(r"\b400\b")
_SCHEMA_RE = re.compile(r"response_format|json_schema|schema", re.IGNORECASE)
_CLIENT_RE = re.compile(
	r"\b(400|401|403|404|413|422)\b|PERMISSION_DENIED|UNAUTHENTICATED|INVALID_ARGUMENT|api[ _-]?key",
	re.IGNORECASE,
)

_PRIMARY_ATTEMPTS = 4
_PRIMARY_BASE_DELAY = 5.0
_SECOND_ATTEMPTS = 2
_FALLBACK_ATTEMPTS = 2
_FALLBACK_DELAY = 5.0
_GEMINI_HOST = "generativelanguage.googleapis.com"


class CompatibleOpenAIChat(OpenAIChat):
	def get_request_params(self, *args, **kwargs):
		params = super().get_request_params(*args, **kwargs)
		for tool in params.get("tools") or []:
			function = tool.get("function") if isinstance(tool, dict) else None
			if isinstance(function, dict):
				for key in _INTERNAL_TOOL_KEYS:
					function.pop(key, None)
		return params

	def invoke(self, *args, **kwargs):
		try:
			return super().invoke(*args, **kwargs)
		except (ModelProviderError, ModelAuthenticationError) as exc:
			if exc.status_code is not None and not str(exc.message).startswith(f"HTTP {exc.status_code}:"):
				exc.message = f"HTTP {exc.status_code}: {exc.message}"
				exc.args = (exc.message,)
			raise


def create_chat_model(
	config: Settings,
	model_id: str | None = None,
	read_timeout: float | None = None,
) -> OpenAIChat:
	effective_model = model_id or config.llm_model
	reasoning_effort = "none" if effective_model.lower().startswith(("gemini", "gemma")) else None
	return CompatibleOpenAIChat(
		id=effective_model,
		api_key=config.llm_api_key,
		base_url=config.llm_base_url,
		max_completion_tokens=config.llm_max_tokens,
		reasoning_effort=reasoning_effort,
		# (connect, read, write, pool); the openai client takes a plain tuple.
		timeout=(config.llm_timeout, read_timeout or config.llm_plan_timeout, config.llm_timeout, config.llm_timeout),
		# Retries are handled by StructuredLLM with fresh Agent runs.
		max_retries=0,
		retries=0,
	)


def classify_error(text: str) -> ErrorKind:
	if _QUOTA_RE.search(text):
		return "quota"
	if _BAD_REQUEST_RE.search(text) and _SCHEMA_RE.search(text):
		return "schema"
	if _CLIENT_RE.search(text):
		return "client"
	return "transient"


_OVERLOADED_RE = re.compile(r"\b(500|502|503|504)\b|UNAVAILABLE|high demand|overloaded|timed? ?out", re.IGNORECASE)


def friendly_llm_error(text: str) -> str:
	"""Short Vietnamese message for an LLM failure; the raw provider JSON is not shown."""
	kind = classify_error(text)
	if kind == "quota":
		return "Gemini đã hết lượt miễn phí hôm nay. Thử lại sau, hoặc dùng API key riêng."
	if kind == "client" and re.search(r"\b(401|403)\b|api[ _-]?key|PERMISSION_DENIED|UNAUTHENTICATED", text, re.IGNORECASE):
		return "API key của LLM không hợp lệ hoặc không có quyền dùng model này."
	if _OVERLOADED_RE.search(text):
		return "Gemini đang quá tải hoặc phản hồi quá chậm. Bạn thử lại sau ít phút nhé."
	return text[:300]


class OutOfTime(RuntimeError):
	"""The allowed time ran out before the model answered, so it is worth calling again."""

	def __init__(self, step: str, *, use_fallback: bool):
		super().__init__(f"Bước {step} chưa xong trong thời gian cho phép: timed out")
		self.use_fallback = use_fallback


# Less time than this is not worth starting a call for.
_MIN_PRIMARY_SECONDS = 20.0
_MIN_FALLBACK_SECONDS = 75.0


class StructuredLLM:
	def __init__(self, config: Settings, sleep=time.sleep, *, budget: float | None = None, clock=time.monotonic):
		"""budget: seconds from now for everything this object does. No limit when None."""
		self.config = config
		self._sleep = sleep
		self._clock = clock
		self._ends = clock() + budget if budget is not None else None
		self.used_fallback: bool = False
		self.json_mode: bool = False

	def reset(self) -> None:
		self.used_fallback = False
		self.json_mode = False

	def _fallback_available(self) -> bool:
		return bool(self.config.llm_fallback_model) and _GEMINI_HOST in self.config.llm_base_url

	def _main_models(self) -> list[tuple[str, int]]:
		"""The quick models in the order to ask them, and how often each is tried."""
		models = [(self.config.llm_model, _PRIMARY_ATTEMPTS)]
		second = self.config.llm_second_model
		if second and second != self.config.llm_model and _GEMINI_HOST in self.config.llm_base_url:
			models.append((second, _SECOND_ATTEMPTS))
		return models

	def _time_for(self, wanted: float, minimum: float, step: str, *, use_fallback: bool) -> float:
		"""How long the next call may take."""
		if self._ends is None:
			return wanted
		left = self._ends - self._clock()
		if left < min(wanted, minimum):
			raise OutOfTime(step, use_fallback=use_fallback)
		return min(wanted, left)

	def _invoke_once(
		self,
		prompt: str,
		schema: type[T],
		*,
		model_id: str,
		read_timeout: float,
		description: str,
		instructions: Sequence[str],
		images: Sequence[tuple[bytes, str]] = (),
	) -> tuple[T | None, str, ErrorKind | None]:
		agent = Agent(
			model=create_chat_model(self.config, model_id=model_id, read_timeout=read_timeout),
			description=description,
			instructions=list(instructions),
			output_schema=schema,
			use_json_mode=self.json_mode,
		)
		try:
			if images:
				agno_images = [Image(content=content, format=fmt) for content, fmt in images]
				output = agent.run(prompt, stream=False, images=agno_images)
			else:
				output = agent.run(prompt, stream=False)
		except Exception as exc:
			override: ErrorKind | None = "client" if isinstance(exc, ModelAuthenticationError) else None
			return None, f"{type(exc).__name__}: {exc}"[:300], override

		if not isinstance(output, RunOutput):
			return None, "no output", "transient"

		event_error = ""
		is_auth = False
		for event in output.events or ():
			if isinstance(event, RunErrorEvent):
				event_error = str(event.content or event.error_type or "")[:300]
				if event.error_type == "model_authentication_error":
					is_auth = True

		if output.status != RunStatus.error:
			if isinstance(output.content, schema):
				return output.content, "", None
			if isinstance(output.content, str):
				try:
					return schema.model_validate_json(output.content), "", None
				except (ValidationError, ValueError) as exc:
					return None, f"ValidationError: {exc}"[:300], "transient"
			return None, f"Unexpected content type: {type(output.content).__name__}", "transient"

		last_error = event_error
		if not last_error and output.content:
			last_error = str(output.content)[:300]
		return None, last_error or "no output", "client" if is_auth else None

	def run(
		self,
		prompt: str,
		schema: type[T],
		*,
		step: str,
		deadline: float,
		description: str = "",
		instructions: Sequence[str] = (),
		images: Sequence[tuple[bytes, str]] = (),
	) -> T:
		fallback_available = self._fallback_available()
		last_error = ""
		models = [] if self.used_fallback and fallback_available else self._main_models()
		for position, (model_id, attempts) in enumerate(models):
			last = position == len(models) - 1
			attempt = 0
			schema_retried = False
			while attempt < attempts:
				parsed, err, kind_override = self._invoke_once(
					prompt,
					schema,
					model_id=model_id,
					read_timeout=self._time_for(
						# The main model already failed in this run, so the next one starts with the other.
						deadline,
						_MIN_PRIMARY_SECONDS,
						step,
						use_fallback=(position > 0 or attempt > 0) and fallback_available,
					),
					description=description,
					instructions=instructions,
					images=images,
				)
				if parsed is not None:
					return parsed
				last_error = err
				kind: ErrorKind = kind_override or classify_error(err)
				logger.warning("LLM step %s, %s attempt %s/%s failed (%s)", step, model_id, attempt + 1, attempts, kind)
				if kind == "schema" and not schema_retried and not self.json_mode:
					schema_retried = True
					self.json_mode = True
					continue
				if kind in ("client", "schema"):
					# The first model took this key and this request, so the fault lies with the second one.
					if position > 0 and fallback_available:
						break
					raise RuntimeError(f"Bước {step} lỗi khi gọi LLM: {last_error}")
				if kind == "quota":
					# Free calls also run out for a minute only, so the next step asks the first model again,
					# unless both are used up.
					if last and fallback_available:
						self.used_fallback = True
					break
				attempt += 1
				if attempt < attempts:
					self._sleep(_PRIMARY_BASE_DELAY * (2 ** (attempt - 1)))

		if fallback_available:
			max_fb_attempts = _FALLBACK_ATTEMPTS if self.used_fallback else 1
			attempt = 0
			schema_retried = False
			while attempt < max_fb_attempts:
				parsed, err, kind_override = self._invoke_once(
					prompt,
					schema,
					model_id=self.config.llm_fallback_model,
					read_timeout=self._time_for(
						self.config.llm_fallback_timeout, _MIN_FALLBACK_SECONDS, step, use_fallback=True
					),
					description=description,
					instructions=instructions,
					images=images,
				)
				if parsed is not None:
					return parsed
				last_error = err
				kind = kind_override or classify_error(err)
				logger.warning(
					"LLM fallback step %s attempt %s/%s failed (%s)",
					step,
					attempt + 1,
					max_fb_attempts,
					kind,
				)
				if kind == "schema" and not schema_retried and not self.json_mode:
					schema_retried = True
					self.json_mode = True
					continue
				if kind in ("client", "schema"):
					break
				attempt += 1
				if attempt < max_fb_attempts:
					self._sleep(_FALLBACK_DELAY)

		raise RuntimeError(f"Bước {step} lỗi khi gọi LLM: {last_error}")
