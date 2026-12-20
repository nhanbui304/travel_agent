from textwrap import dedent

from agno.agent import Agent
from agno.tools.tavily import TavilyTools

from travel_agent.agents.llm import create_chat_model
from travel_agent.config.settings import Settings, settings


def create_researcher(config: Settings = settings) -> Agent:
	return Agent(
		name="Researcher",
		role="Searches for travel destinations, activities, and accommodations",
		model=create_chat_model(config),
		# Local development option:
		# from agno.models.ollama import Ollama
		# model=Ollama(id=settings.ollama_model),
		description=dedent(
			"""\
			You are a world-class travel researcher. Find relevant activities,
			restaurants, and accommodations for the requested destination.
			"""
		),
		instructions=[
			"Tạo ba truy vấn tìm kiếm bằng tiếng Việt hoặc tiếng Anh phù hợp với điểm đến và số ngày.",
			"Một truy vấn phải tìm các điểm tham quan nổi bật và hoạt động địa phương cụ thể.",
			"Một truy vấn phải ưu tiên nguồn chính thức như website du lịch địa phương, cơ quan du lịch hoặc website điểm tham quan.",
			"Một truy vấn phải ưu tiên các cẩm nang du lịch uy tín như Lonely Planet, Tripadvisor, Traveloka hoặc blog du lịch có nội dung cụ thể.",
			"Dùng web_search_using_tavily cho từng truy vấn; đọc nội dung, tiêu đề và URL, rồi tổng hợp sự kiện có thể kiểm chứng.",
			"Trả về tiếng Việt, ghi rõ tên điểm đến, mô tả ngắn, khu vực, thông tin thời gian nếu có và URL nguồn.",
			"Không ưu tiên các hoạt động chung chung như nghỉ tại khách sạn, đọc sách hoặc ở hồ bơi nếu không phải điểm nổi bật của điểm đến.",
		],
		# Tavily's defaults (advanced depth, 6000 tokens per search) flood the model's context
		# and time the research step out; basic depth is faster and costs 1 credit per search.
		tools=[
			TavilyTools(
				api_key=config.tavily_api_key,
				search_depth="basic",
				max_tokens=2000,
			)
		],
		add_datetime_to_context=True,
	)
