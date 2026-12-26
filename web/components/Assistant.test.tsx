import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { Day, TripData } from "@/lib/trip";
import { readKeys, saveKeys } from "@/lib/ownKeys";
import PrivacyPage from "@/app/privacy/page";
import Home from "./Home";
import KeysForm from "./KeysForm";
import TripEditor from "./TripEditor";

const map = vi.hoisted(() => ({ props: {} as { look: object | null; sides: object[] } }));
vi.mock("./TripMap", () => ({
  default: (props: typeof map.props) => {
    map.props = props;
    return null;
  },
}));
vi.mock("./CountryMap", () => ({ default: () => null }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("@/lib/useTripLive", () => ({ useTripLive: () => [] }));
vi.mock("@/lib/supabase/session", () => ({
  authHeaders: async () => ({ Authorization: "Bearer t" }),
  currentUser: async () => ({ id: "u", email: "me@x.com", name: "Minh" }),
  signIn: vi.fn(),
}));

const trip = (version: number, stops: string[], extra: Partial<TripData> = {}): TripData => ({
  id: "t1",
  version,
  access: { role: "owner", sign_in_to_edit: false },
  request: { destination: "Vũng Tàu" },
  itinerary: { days: [{ day_number: 1, activities: stops.map((id) => ({ id, title: `Điểm ${id}` })) }] },
  ...extra,
});
const said = (id: string, role: string, content: string, change: object | null = null, mine = role === "user") => ({
  id, role, content, mine, change,
});
const pending = { status: "pending", items: [{ label: "Bỏ Điểm b (ngày 1)", stops: [] }] };

type Reply = { status?: number; body: object };
let answers: Record<string, (Reply | Promise<Reply>)[]>;
let sent: { call: string; body: unknown; headers: Headers }[];
const sentTo = (call: string) => sent.filter((request) => request.call === call);

beforeEach(() => {
  answers = { "GET /api/trips/t1/messages": [{ body: { messages: [] } }] };
  sent = [];
  localStorage.clear();
  sessionStorage.clear();
  // The preview; jsdom cannot make one.
  URL.createObjectURL = () => "blob:picture";
  URL.revokeObjectURL = () => {};
  Element.prototype.scrollTo = () => {};
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function () {
    this.open = false;
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const call = `${init?.method ?? "GET"} ${url}`;
      sent.push({
        call,
        body: typeof init?.body === "string" ? JSON.parse(init.body) : init?.body,
        headers: new Headers(init?.headers),
      });
      const queue = answers[call] ?? [];
      const answer = await ((queue.length > 1 ? queue.shift() : queue[0]) ?? { status: 404, body: {} });
      return new Response(JSON.stringify(answer.body), { status: answer.status ?? 200 });
    }),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const open = () => fireEvent.click(screen.getByText("Hỏi trợ lý"));
const box = () => screen.getByLabelText<HTMLTextAreaElement>("Tin nhắn cho trợ lý");
const type = (text: string) => {
  fireEvent.change(box(), { target: { value: text } });
  fireEvent.keyDown(box(), { key: "Enter" });
};

it("asks, shows the proposal, applies it to the trip and can undo it", async () => {
  answers["POST /api/trips/t1/messages"] = [
    { body: { messages: [said("1", "user", "bỏ b"), said("2", "assistant", "Đề xuất:", pending)] } },
  ];
  answers["POST /api/trips/t1/messages/2/apply"] = [
    {
      body: {
        ...trip(5, ["a"]),
        message: said("2", "assistant", "Đề xuất:", { ...pending, status: "applied" }),
      },
    },
  ];
  answers["POST /api/trips/t1/undo"] = [{ body: trip(6, ["a", "b"]) }];
  render(<TripEditor original={trip(4, ["a", "b"])} />);
  open();
  type("bỏ b");
  await screen.findByText("Bỏ Điểm b (ngày 1)");
  expect(screen.getByText("Điểm b")).toBeTruthy();
  fireEvent.click(screen.getByText("Áp dụng"));
  await screen.findByText("Đã áp dụng");
  expect(screen.queryByText("Điểm b")).toBeNull();
  expect(screen.queryByText("Áp dụng")).toBeNull();
  fireEvent.click(screen.getAllByText("Hoàn tác")[0]);
  await screen.findByText("Điểm b");
  expect(sentTo("POST /api/trips/t1/undo")[0].body).toEqual({ version: 5, to: 4 });
});

it("keeps the question when the assistant fails", async () => {
  answers["POST /api/trips/t1/messages"] = [{ status: 503, body: { detail: "Gemini đang quá tải" } }];
  render(<TripEditor original={trip(4, ["a"])} />);
  open();
  type("quán nào ngon");
  await screen.findByText("Gemini đang quá tải");
  expect(box().value).toBe("quán nào ngon");
});

it("goes on while minimised and says when the answer is there", async () => {
  let reply!: (answer: Reply) => void;
  answers["POST /api/trips/t1/messages"] = [new Promise<Reply>((resolve) => (reply = resolve))];
  render(<TripEditor original={trip(4, ["a"])} />);
  open();
  await screen.findByText(/Lịch chỉ đổi khi/);
  type("chào");
  const typing = (await screen.findByText("Trợ lý đang trả lời…")).closest(".bubble")!;
  expect(typing.querySelectorAll(".dots i")).toHaveLength(3);
  fireEvent.keyDown(box(), { key: "Escape" });
  expect(screen.getByText("Trợ lý đang trả lời…").closest("button")).toBeTruthy();
  await act(async () => reply({ body: { messages: [said("1", "user", "chào"), said("2", "assistant", "Chào bạn")] } }));
  fireEvent.click(await screen.findByText("Trợ lý đã trả lời"));
  expect(document.querySelector(".dots")).toBeNull();
  expect(screen.getByText("Chào bạn")).toBeTruthy();
});

it("does not send while a Vietnamese word is still being typed", () => {
  render(<TripEditor original={trip(4, ["a"])} />);
  open();
  fireEvent.change(box(), { target: { value: "quan" } });
  fireEvent.keyDown(box(), { key: "Enter", isComposing: true });
  expect(sentTo("POST /api/trips/t1/messages")).toHaveLength(0);
});

it("asks about the last change from its card", async () => {
  answers["POST /api/trips/t1/edit"] = [
    { body: { ...trip(5, ["b"]), advice: { verdict: "bad", reasons: ["Thêm 20 phút"], suggestion: null } } },
  ];
  answers["POST /api/trips/t1/messages"] = [{ body: { messages: [said("2", "assistant", "Nên giữ")] } }];
  render(<TripEditor original={trip(4, ["a", "b"])} />);
  fireEvent.click(screen.getByText("Điểm a"));
  fireEvent.click(screen.getByText("Bỏ khỏi lịch"));
  await screen.findByText("Đã bỏ Điểm a");
  const card = screen.getByText("Đã bỏ Điểm a").closest("section")!;
  fireEvent.click([...card.querySelectorAll("button")].find((button) => button.textContent === "Hỏi trợ lý")!);
  await screen.findByText("Nên giữ");
  expect(sentTo("POST /api/trips/t1/messages")[0].body).toEqual({
    text: "Đã bỏ Điểm a. Thêm 20 phút. Vậy có hợp lý không?",
  });
});

it.each([
  ["the sample trip", { access: undefined }, /chuyến đã lưu/],
  ["people who may only look", { access: { role: "view", sign_in_to_edit: false } as const }, /chỉ xem/],
])("never asks the server for %s", (_who, extra, text) => {
  render(<TripEditor original={trip(1, ["a"], extra)} />);
  open();
  expect(screen.getByText(text)).toBeTruthy();
  expect(screen.queryByLabelText("Tin nhắn cho trợ lý")).toBeNull();
  expect(sent.filter(({ call }) => call.includes("messages"))).toHaveLength(0);
});

it("shows a better order for a day before applying it", async () => {
  const stops = ["b", "a", "c"].map((id) => ({ id, title: `Điểm ${id}`, start_time: "08:00" }));
  answers["POST /api/plan/arrange"] = [
    { body: { arrangement: { order: ["b", "a", "c"], saved_minutes: 25, total_minutes: 40, estimated: false, stops } } },
  ];
  answers["POST /api/trips/t1/edit"] = [{ body: { ...trip(5, ["b", "a", "c"]), advice: null } }];
  render(<TripEditor original={trip(4, ["a", "b", "c"])} />);
  fireEvent.click(screen.getByText("Sắp lại ngày"));
  await screen.findByText("Bớt 25 phút đi đường");
  expect(sentTo("POST /api/trips/t1/edit")).toHaveLength(0);
  fireEvent.click(screen.getByText("Đổi theo thứ tự này"));
  await screen.findByText("Đã sắp lại ngày 1");
  expect(sentTo("POST /api/trips/t1/edit")[0].body).toEqual({
    version: 4,
    op: { type: "arrange", day: 1, order: ["b", "a", "c"] },
  });
  expect(screen.queryByText("Bớt 25 phút đi đường")).toBeNull();
});

it("shows a better order for the whole trip, and which stops come from another day", async () => {
  const stop = (id: string) => ({ id, title: `Điểm ${id}`, start_time: "08:00" });
  const order = [["a", "d"], ["c", "b"]];
  const found = { order, saved_minutes: 35, saved_km: 32.9, total_minutes: 137, estimated: false };
  const days = order.map((ids, index) => ({ day: index + 1, title: `Khu ${index + 1}`, stops: ids.map(stop) }));
  answers["POST /api/plan/arrange-trip"] = [{ body: { arrangement: { ...found, days } } }];
  const original = trip(4, ["a", "b"]);
  const [first] = original.itinerary.days as Day[];
  const second = { ...first, day_number: 2, activities: first.activities.map((old, n) => ({ ...old, id: "cd"[n] })) };
  original.itinerary = { ...original.itinerary, days: [first, second] };
  answers["POST /api/trips/t1/edit"] = [{ body: { ...original, version: 5, advice: null } }];
  render(<TripEditor original={original} />);
  fireEvent.click(screen.getByText("Sắp lại cả chuyến"));
  await screen.findByText("Bớt 35 phút đi đường");
  expect(screen.getByText("Đường ngắn hơn 32,9 km.")).toBeTruthy();
  expect(screen.getByText("(từ ngày 2)")).toBeTruthy();
  expect(screen.getByText("(từ ngày 1)")).toBeTruthy();
  expect(sentTo("POST /api/trips/t1/edit")).toHaveLength(0);
  fireEvent.click(screen.getByText("Đổi cả chuyến"));
  await screen.findByText("Đã sắp lại cả chuyến");
  expect(sentTo("POST /api/trips/t1/edit")[0].body).toEqual({ version: 4, op: { type: "arrange_trip", days: order } });
});

it("says so when a day is already in a good order", async () => {
  answers["POST /api/plan/arrange"] = [{ body: { arrangement: null } }];
  render(<TripEditor original={trip(4, ["a", "b", "c"])} />);
  fireEvent.click(screen.getByText("Sắp lại ngày"));
  await screen.findByText(/Thứ tự hiện tại đã gọn/);
});

it("checks own keys, keeps the good ones and never shows them again", async () => {
  answers["POST /api/keys/check"] = [{ body: { gemini: "ok", tavily: "wrong" } }];
  const { container } = render(<KeysForm />);
  fireEvent.change(await screen.findByLabelText("Gemini"), { target: { value: " gemini-key-1 " } });
  fireEvent.change(screen.getByLabelText("Tavily"), { target: { value: "tavily-key-1" } });
  fireEvent.click(screen.getByText("Kiểm tra và lưu"));
  await screen.findByText(/Key này không dùng được/);
  expect(sentTo("POST /api/keys/check")[0].headers.get("X-Gemini-Key")).toBe("gemini-key-1");
  expect(readKeys()).toEqual({ gemini: "gemini-key-1" });
  expect(screen.getByLabelText<HTMLInputElement>("Gemini").value).toBe("");
  expect(container.innerHTML).not.toContain("gemini-key-1");
  fireEvent.click(screen.getByLabelText("Xóa key Gemini"));
  expect(readKeys()).toEqual({});
});

it("sends own keys only where they are used", async () => {
  saveKeys({ gemini: "gemini-key-1", tavily: "tavily-key-1" });
  answers["GET /api/quota"] = [{ body: { remaining: 0, weekly: 5 } }];
  answers["POST /api/jobs"] = [{ status: 201, body: { id: "j" } }];
  render(<Home today="2027-01-05" />);
  fireEvent.click(screen.getByRole("button", { name: "Tự điền từng ô" }));
  await screen.findByText(/Đang dùng key riêng/);
  fireEvent.change(screen.getByLabelText("Điểm đến"), { target: { value: "Huế" } });
  fireEvent.submit(screen.getByLabelText("Điểm đến").closest("form")!);
  await waitFor(() => expect(sentTo("POST /api/jobs")).toHaveLength(1));
  expect(sentTo("POST /api/jobs")[0].headers.get("X-Tavily-Key")).toBe("tavily-key-1");
  expect(sentTo("GET /api/quota")[0].headers.get("X-Gemini-Key")).toBeNull();
});

it("offers places to choose from, and adds the chosen one to the plan", async () => {
  const start = trip(4, ["a", "b"]);
  start.itinerary.days = [
    { day_number: 1, activities: [{ id: "a", title: "Hải đăng", lat: 10.33, lon: 107.07 }] },
    { day_number: 2, activities: [{ id: "b", title: "Bãi Sau", lat: 10.34, lon: 107.09 }] },
  ];
  const grill = { place_id: "g1", name: "Gà nướng Cô Ba", category: "food", lat: 10.349, lon: 107.09, address: "1 Trần Phú", rating: 4.5, reviews: 120 };
  answers["POST /api/trips/t1/messages"] = [
    { body: { messages: [said("1", "user", "tìm gà nướng"), { ...said("2", "assistant", "Mình tìm được 1 chỗ"), places: [grill] }] } },
  ];
  const after = structuredClone(start);
  after.version = 5;
  after.itinerary.days![1].activities!.push({ id: "c", title: "Gà nướng Cô Ba", place_id: "g1" });
  answers["POST /api/trips/t1/edit"] = [{ body: { ...after, advice: null } }];
  // jsdom has no dialogs and does not scroll.
  Element.prototype.scrollTo = () => {};
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function () {
    this.open = false;
  };
  render(<TripEditor original={start} />);
  open();
  type("tìm gà nướng");
  await screen.findByText("Gà nướng Cô Ba");
  expect(screen.getByText("1 Trần Phú")).toBeTruthy();
  expect(screen.getByText("Cách Bãi Sau (ngày 2) 1 km")).toBeTruthy();
  // It is small and on the map, and its photo lies in a frame of its own instead of over all of this.
  const card = screen.getByText("Gà nướng Cô Ba").closest("li")!;
  expect(card.querySelector(".option-photo")).toBeTruthy();
  expect(card.querySelector("a")?.href).toContain("query_place_id=g1");
  fireEvent.click(screen.getByLabelText("Xem Gà nướng Cô Ba trên bản đồ"));
  expect(map.props.look).toMatchObject({ key: "spot:g1", lat: 10.349 });
  expect(map.props.sides).toEqual([expect.objectContaining({ key: "spot:g1", icon: "food" })]);
  fireEvent.click(screen.getByLabelText("Thêm Gà nướng Cô Ba vào lịch"));
  // The day of the nearest stop is chosen already.
  expect(screen.getByLabelText<HTMLSelectElement>("Vào ngày").value).toBe("2");
  fireEvent.click(screen.getByText("Tự sắp cho hợp"));
  await screen.findByText("Đã có trong lịch");
  expect(sentTo("POST /api/trips/t1/edit")[0].body).toMatchObject({ op: { type: "add", day: 2, place_id: "g1" } });
  expect(screen.queryByLabelText("Thêm Gà nướng Cô Ba vào lịch")).toBeNull();
});

it("says that a place of an article is only roughly on the map, and keeps its address when it is added", async () => {
  const river = { name: "Gà Ven Sông", category: "food", address: "159 Nguyễn Công Trứ, Tuy Hòa", source_url: "https://bao.vn/ga", lat: 10.349, lon: 107.09 };
  const lost = { name: "Gà Nẫu", category: "food", source_url: "javascript:alert(1)" };
  answers["POST /api/trips/t1/messages"] = [
    { body: { messages: [said("1", "user", "tìm gà nướng"), { ...said("2", "assistant", "Mình tìm được 2 chỗ."), places: [river, lost] }] } },
  ];
  answers["POST /api/trips/t1/edit"] = [{ body: trip(2, ["a", "b", "c"]) }];
  render(<TripEditor original={trip(1, ["a", "b"])} />);
  open();
  type("tìm gà nướng");
  const card = (await screen.findByText("Gà Ven Sông")).closest("li")!;
  expect(within(card).getByText("Vị trí trên bản đồ gần đúng")).toBeTruthy();
  expect(within(card).getByText<HTMLAnchorElement>("Bài viết nhắc tới").href).toBe("https://bao.vn/ga");
  // By name: the position would open some house in the same street.
  expect(new URL(within(card).getByText<HTMLAnchorElement>("Ảnh, đánh giá trên Google Maps").href).searchParams.get("query")).toBe(
    "Gà Ven Sông, 159 Nguyễn Công Trứ, Tuy Hòa",
  );
  const other = screen.getByText("Gà Nẫu").closest("li")!;
  expect(within(other).getByText("Chưa có vị trí trên bản đồ")).toBeTruthy();
  expect(within(other).queryByText("Bài viết nhắc tới")).toBeNull();
  expect(within(other).queryByText("Xem trên bản đồ")).toBeNull();
  fireEvent.click(screen.getByLabelText("Xem Gà Ven Sông trên bản đồ"));
  expect(map.props.look).toMatchObject({ lat: 10.349 });
  fireEvent.click(screen.getByLabelText("Thêm Gà Ven Sông vào lịch"));
  fireEvent.click(screen.getByText("Tự sắp cho hợp"));
  await waitFor(() => expect(sentTo("POST /api/trips/t1/edit")).toHaveLength(1));
  const { op } = sentTo("POST /api/trips/t1/edit")[0].body as { op: object };
  expect(op).toMatchObject({ type: "add", title: "Gà Ven Sông", category: "food", address: river.address, lat: 10.349 });
  expect(op).not.toHaveProperty("place_id");
});

const empty = () => trip(1, []);
const suggested = { status: "pending", items: [{ label: "Thêm vào ngày 1", stops: ["09:00 Bạch Dinh"] }] };

it("suggests stops for a day that is still empty and adds them when applied", async () => {
  answers["POST /api/trips/t1/messages"] = [
    { body: { messages: [said("1", "user", "Gợi ý cho ngày 1"), said("2", "assistant", "Mình gợi ý:", suggested)] } },
  ];
  answers["POST /api/trips/t1/messages/2/apply"] = [
    { body: { ...trip(2, ["a"]), message: said("2", "assistant", "Mình gợi ý:", { ...suggested, status: "applied" }) } },
  ];
  render(<TripEditor original={empty()} />);
  fireEvent.click(screen.getByText("Gợi ý cho ngày này"));
  await screen.findByText("09:00 Bạch Dinh");
  expect(sentTo("POST /api/trips/t1/messages")[0].body).toEqual({ text: "Gợi ý cho ngày 1", day: 1 });
  expect(screen.queryByText("Điểm a")).toBeNull();
  fireEvent.click(screen.getByText("Áp dụng"));
  await screen.findByText("Điểm a");
});

it("offers no suggestion on a full day, nor to people who cannot use the assistant", () => {
  const { unmount } = render(<TripEditor original={trip(1, ["a", "b", "c", "d", "e"])} />);
  expect(screen.queryByText("Gợi ý cho ngày này")).toBeNull();
  unmount();
  const { unmount: close } = render(<TripEditor original={{ ...empty(), access: { role: "view", sign_in_to_edit: false } }} />);
  expect(screen.queryByText("Gợi ý cho ngày này")).toBeNull();
  close();
  render(<TripEditor original={{ ...empty(), access: undefined }} />);
  expect(screen.queryByText("Gợi ý cho ngày này")).toBeNull();
});

it("lets the assistant look for a place that is not saved yet", async () => {
  answers["GET /api/places?city=V%C5%A9ng+T%C3%A0u&q=b%C3%A1nh+kh%E1%BB%8Dt"] = [{ body: { places: [] } }];
  answers["POST /api/trips/t1/messages"] = [{ body: { messages: [said("1", "user", "Tìm bánh khọt")] } }];
  render(<TripEditor original={empty()} />);
  fireEvent.click(screen.getByText("Thêm điểm"));
  fireEvent.change(screen.getByLabelText("Thêm vào ngày 1"), { target: { value: "bánh khọt" } });
  fireEvent.click(await screen.findByText("Nhờ trợ lý tìm “bánh khọt”"));
  await waitFor(() => expect(sentTo("POST /api/trips/t1/messages")[0].body).toEqual({ text: "Tìm bánh khọt" }));
});

it("does not leave a failed suggestion in the box, where sending it would replan the whole day", async () => {
  answers["POST /api/trips/t1/messages"] = [{ status: 503, body: { detail: "Gemini đang quá tải" } }];
  render(<TripEditor original={trip(1, ["a"])} />);
  fireEvent.click(screen.getByText("Gợi ý cho ngày này"));
  await screen.findByText("Gemini đang quá tải");
  expect(box().value).toBe("");
  expect((screen.getByText("Gợi ý cho ngày này") as HTMLButtonElement).disabled).toBe(false);
});

it("invites to fill an empty day, but only those who may", () => {
  const { unmount } = render(<TripEditor original={empty()} />);
  expect(screen.getByText(/Thêm nơi bạn muốn đi/)).toBeTruthy();
  unmount();
  render(<TripEditor original={{ ...empty(), access: { role: "view", sign_in_to_edit: false } }} />);
  expect(screen.getByText("Ngày này chưa có điểm nào.")).toBeTruthy();
});

it("always says how many free questions are left", async () => {
  answers["GET /api/trips/t1/messages"] = [{ body: { messages: [], left: 4 } }];
  answers["POST /api/trips/t1/messages"] = [
    { status: 201, body: { messages: [said("1", "user", "chào")], left: 3 } },
    { status: 429, body: { detail: "Hôm nay bạn đã hỏi trợ lý hết lượt miễn phí." } },
  ];
  render(<TripEditor original={trip(1, ["a"])} />);
  open();
  await screen.findByText(/Còn 4 lượt hỏi miễn phí hôm nay/);
  type("chào");
  await screen.findByText(/Còn 3 lượt hỏi miễn phí hôm nay/);
  type("nữa");
  await screen.findByText(/mai hỏi tiếp được/);
  expect(box().value).toBe("nữa");
});

it("fits the rest of a late day in, and lets a stop be kept", async () => {
  const original = trip(4, ["a", "b"]);
  const [first] = original.itinerary.days as Day[];
  first.activities.forEach((stop, index) => (stop.start_time = ["07:00", "09:00"][index]));
  const kept = { id: "a", title: "Điểm a", start_time: "08:00", stay_minutes: 60, old_start: "07:00", old_stay: 90 };
  const plan = (dropped: object[]) => ({ body: { stops: [kept], dropped, problems: [], estimated: false } });
  answers["POST /api/plan/late"] = [
    plan([{ id: "b", title: "Điểm b", start_time: null, day: null, index: null }]),
    { body: { stops: [kept, { ...kept, id: "b", start_time: "09:10" }], dropped: [], problems: ["Tới Điểm b hơi muộn"], estimated: false } },
  ];
  answers["POST /api/trips/t1/edit"] = [{ body: { ...original, version: 5, advice: null } }];
  render(<TripEditor original={original} />);
  fireEvent.click(screen.getByText("Đang trễ"));
  fireEvent.click(screen.getByText("1 giờ"));
  await screen.findByText("Không đủ giờ cho tất cả, nên bớt 1 điểm");
  expect(sentTo("POST /api/plan/late")[0].body).toMatchObject({ day: 1, next: "a", start: "08:00", keep: [], must: [] });
  expect(screen.getByText("(ở 60 phút, trước là 90)")).toBeTruthy();

  fireEvent.click(screen.getByLabelText("Phải đi Điểm b"));
  await screen.findByText("Tới Điểm b hơi muộn");
  expect(sentTo("POST /api/plan/late")[1].body).toMatchObject({ start: "08:00", must: ["b"] });
  // Nothing is changed before they say so.
  expect(sentTo("POST /api/trips/t1/edit")).toHaveLength(0);
  fireEvent.click(screen.getByText("Đổi theo giờ này"));
  await screen.findByText("Đã dời giờ ngày 1");
  expect(sentTo("POST /api/trips/t1/edit")[0].body).toEqual({
    version: 4,
    op: {
      type: "late",
      day: 1,
      stops: [
        { id: "a", start_time: "08:00", stay_minutes: 60 },
        { id: "b", start_time: "09:10", stay_minutes: 60 },
      ],
      dropped: [],
    },
  });
});

const photo = (name = "lich.png", type = "image/png", bytes: BlobPart = "img") => new File([bytes], name, { type });
const pickPicture = (file: File) => {
  fireEvent.change(screen.getByLabelText("Ảnh lịch trình"), { target: { files: [file] } });
};
const twoDays = (): TripData => ({
  ...trip(4, ["a"]),
  itinerary: {
    days: [
      { day_number: 1, activities: [{ id: "a", title: "Hải đăng", lat: 10.33, lon: 107.07 }] },
      { day_number: 2, activities: [{ id: "b", title: "Bãi Sau", lat: 10.34, lon: 107.09 }] },
    ],
  },
});

it("sends a schedule picture with text, shows waiting state and clears the picture on success", async () => {
  saveKeys({ gemini: "gk-1", tavily: "tk-1" });
  let reply!: (answer: Reply) => void;
  answers["POST /api/trips/t1/messages/picture"] = [new Promise<Reply>((resolve) => (reply = resolve))];
  render(<TripEditor original={trip(4, ["a"])} />);
  open();
  await screen.findByText(/gửi ảnh lịch trình/);
  const pickBtn = screen.getByRole("button", { name: "Gửi ảnh lịch trình" });
  expect(pickBtn).toBeTruthy();

  const file = photo("tour.png");
  pickPicture(file);
  expect(screen.getByText("tour.png")).toBeTruthy();
  expect(document.querySelector<HTMLImageElement>(".chat-picked img")?.getAttribute("src")).toBe("blob:picture");
  fireEvent.change(box(), { target: { value: "đối chiếu giúp mình" } });
  fireEvent.click(screen.getByText("Gửi"));

  expect(screen.getByText("Đã gửi 1 ảnh")).toBeTruthy();
  expect(screen.getByText("đối chiếu giúp mình")).toBeTruthy();
  expect(screen.getByText("Đang đọc ảnh và đối chiếu, có thể mất một phút.")).toBeTruthy();

  await act(async () =>
    reply({
      status: 201,
      body: {
        messages: [
          { ...said("1", "user", "đối chiếu giúp mình"), picture: true },
          said("2", "assistant", "Ảnh có 3 điểm, 1 điểm bạn đã có trong lịch."),
        ],
      },
    }),
  );

  expect(screen.getByText("Ảnh có 3 điểm, 1 điểm bạn đã có trong lịch.")).toBeTruthy();
  expect(screen.getByText("Đã gửi 1 ảnh")).toBeTruthy();
  expect(screen.queryByText("tour.png")).toBeNull();
  const req = sentTo("POST /api/trips/t1/messages/picture")[0];
  expect(req.headers.get("Content-Type")).toBeNull();
  expect(req.headers.get("X-Gemini-Key")).toBe("gk-1");
  const form = req.body as FormData;
  expect((form.get("image") as File).name).toBe("tour.png");
  expect(form.get("text")).toBe("đối chiếu giúp mình");
});

it("sends a schedule picture alone with no text", async () => {
  answers["POST /api/trips/t1/messages/picture"] = [
    {
      status: 201,
      body: {
        messages: [
          { ...said("1", "user", "Đối chiếu ảnh này với lịch của mình."), picture: true },
          said("2", "assistant", "Ảnh có 2 điểm, 2 điểm bạn đã có trong lịch."),
        ],
      },
    },
  ];
  render(<TripEditor original={trip(4, ["a"])} />);
  open();
  await screen.findByText(/Lịch chỉ đổi khi/);
  expect((screen.getByText("Gửi") as HTMLButtonElement).disabled).toBe(true);
  pickPicture(photo("alone.webp", "image/webp"));
  expect((screen.getByText("Gửi") as HTMLButtonElement).disabled).toBe(false);
  fireEvent.click(screen.getByText("Gửi"));
  await screen.findByText("Ảnh có 2 điểm, 2 điểm bạn đã có trong lịch.");
  const form = sentTo("POST /api/trips/t1/messages/picture")[0].body as FormData;
  expect((form.get("image") as File).name).toBe("alone.webp");
  expect(form.get("text")).toBeNull();
});

it("takes a pasted picture in the text box, ignores pasted text, refuses bad files and removes the picture", async () => {
  render(<TripEditor original={trip(4, ["a"])} />);
  open();
  await screen.findByText(/Lịch chỉ đổi khi/);

  // Pasting text leaves the box alone.
  fireEvent.paste(box(), { clipboardData: { files: [] } });
  expect(screen.queryByLabelText("Bỏ ảnh")).toBeNull();

  // Excel puts a picture of the cells beside their text.
  fireEvent.paste(box(), { clipboardData: { files: [photo("cells.png")], getData: () => "08:00 Bạch Dinh" } });
  expect(screen.queryByLabelText("Bỏ ảnh")).toBeNull();

  // Wrong type and too big are refused and not taken.
  pickPicture(photo("doc.pdf", "application/pdf"));
  expect(screen.getByRole("alert").textContent).toContain("Chỉ nhận ảnh png, jpg hoặc webp.");
  expect(screen.queryByLabelText("Bỏ ảnh")).toBeNull();

  pickPicture(photo("huge.png", "image/png", new Uint8Array(4 * 1024 * 1024 + 1)));
  expect(screen.getByRole("alert").textContent).toMatch(/lớn hơn 4 MB/);
  expect(screen.queryByLabelText("Bỏ ảnh")).toBeNull();

  // Pasting a valid picture takes it and clears the previous error.
  fireEvent.paste(box(), { clipboardData: { files: [photo("clip.jpg", "image/jpeg")] } });
  expect(screen.getByText("clip.jpg")).toBeTruthy();
  expect(screen.queryByRole("alert")).toBeNull();

  // Removing clears the preview and disables Send again.
  fireEvent.click(screen.getByLabelText("Bỏ ảnh"));
  expect(screen.queryByText("clip.jpg")).toBeNull();
  expect((screen.getByText("Gửi") as HTMLButtonElement).disabled).toBe(true);
});

it("restores both text and picture when sending a picture fails", async () => {
  answers["POST /api/trips/t1/messages/picture"] = [{ status: 503, body: { detail: "Gemini đang quá tải" } }];
  render(<TripEditor original={trip(4, ["a"])} />);
  open();
  await screen.findByText(/Lịch chỉ đổi khi/);
  pickPicture(photo("retry.png"));
  fireEvent.change(box(), { target: { value: "xem giúp lịch này" } });
  fireEvent.click(screen.getByText("Gửi"));

  await screen.findByText("Gemini đang quá tải");
  expect(box().value).toBe("xem giúp lịch này");
  expect(screen.getByText("retry.png")).toBeTruthy();
});

it("never sends or loses a chosen picture during day suggestion or asking about last change", async () => {
  answers["POST /api/trips/t1/messages"] = [
    { body: { messages: [said("1", "user", "Gợi ý cho ngày 1"), said("2", "assistant", "Mình gợi ý:", suggested)] } },
    { body: { messages: [said("3", "assistant", "Nên giữ")] } },
  ];
  answers["POST /api/trips/t1/edit"] = [
    { body: { ...trip(5, []), advice: { verdict: "bad", reasons: ["Thêm 20 phút"], suggestion: null } } },
  ];
  render(<TripEditor original={trip(4, ["a"])} />);
  open();
  await screen.findByText(/Lịch chỉ đổi khi/);
  pickPicture(photo("kept.png"));
  expect(screen.getByText("kept.png")).toBeTruthy();

  fireEvent.click(screen.getByText("Gợi ý cho ngày này"));
  await screen.findByText("09:00 Bạch Dinh");
  expect(sentTo("POST /api/trips/t1/messages/picture")).toHaveLength(0);
  expect(sentTo("POST /api/trips/t1/messages")[0].body).toEqual({ text: "Gợi ý cho ngày 1", day: 1 });
  expect(screen.getByText("kept.png")).toBeTruthy();

  // Also test ask about last change.
  fireEvent.click(screen.getByText("Điểm a"));
  fireEvent.click(screen.getByText("Bỏ khỏi lịch"));
  await screen.findByText("Đã bỏ Điểm a");
  const card = screen.getByText("Đã bỏ Điểm a").closest("section")!;
  fireEvent.click([...card.querySelectorAll("button")].find((button) => button.textContent === "Hỏi trợ lý")!);
  await screen.findByText("Nên giữ");
  expect(sentTo("POST /api/trips/t1/messages/picture")).toHaveLength(0);
  expect(screen.getByText("kept.png")).toBeTruthy();
});

it("shows text, then proposal, then place cards with reason in one message and keeps cards after apply", async () => {
  const savedCard = {
    place_id: "g1",
    name: "Gà nướng Cô Ba",
    category: "food",
    lat: 10.349,
    lon: 107.09,
    reason: "Gần Bãi Sau, hợp ăn trưa ngày 2.",
    day: 2,
  };
  const replyMsg = {
    ...said("2", "assistant", "Ảnh có 2 điểm, 1 điểm bạn đã có trong lịch.", pending),
    places: [savedCard],
  };
  answers["POST /api/trips/t1/messages/picture"] = [
    { status: 201, body: { messages: [{ ...said("1", "user", "Đối chiếu ảnh này với lịch của mình."), picture: true }, replyMsg] } },
  ];
  answers["POST /api/trips/t1/messages/2/apply"] = [
    { body: { ...trip(5, ["a"]), message: { ...replyMsg, change: { ...pending, status: "applied" } } } },
  ];

  render(<TripEditor original={trip(4, ["a", "b"])} />);
  open();
  pickPicture(photo("both.png"));
  fireEvent.click(screen.getByText("Gửi"));

  const textNode = await screen.findByText("Ảnh có 2 điểm, 1 điểm bạn đã có trong lịch.");
  const bubble = textNode.closest<HTMLElement>(".bubble")!;
  const proposalNode = within(bubble).getByText("Bỏ Điểm b (ngày 1)").closest(".chat-change")!;
  const cardsNode = within(bubble).getByText("Gà nướng Cô Ba").closest(".chat-places")!;
  expect(textNode.compareDocumentPosition(proposalNode) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(proposalNode.compareDocumentPosition(cardsNode) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(within(bubble).getByText("Gần Bãi Sau, hợp ăn trưa ngày 2.")).toBeTruthy();

  fireEvent.click(within(bubble).getByText("Áp dụng"));
  await screen.findByText("Đã áp dụng");
  expect(within(bubble).getByText("Gà nướng Cô Ba")).toBeTruthy();
});

it("finds an unsaved place card, updates it, then opens the add flow with the suggested day", async () => {
  saveKeys({ serpapi: "sk-1" });
  const start = twoDays();
  const unsavedCard = { name: "Bánh khọt Gốc Vú Sữa", reason: "Đáng thử sáng ngày 2.", day: 2, unsaved: true as const };
  const foundCard = {
    place_id: "bk1",
    name: "Bánh khọt Gốc Vú Sữa",
    category: "food",
    lat: 10.335,
    lon: 107.072,
    address: "14 Nguyễn Trường Tộ",
    reason: "Đáng thử sáng ngày 2.",
    day: 2,
  };
  let finishFind!: (answer: Reply) => void;
  answers["GET /api/trips/t1/messages"] = [
    { body: { messages: [{ ...said("2", "assistant", "Ảnh có 1 điểm mới."), places: [unsavedCard] }] } },
  ];
  answers["POST /api/trips/t1/messages/2/places/0/find"] = [new Promise<Reply>((resolve) => (finishFind = resolve))];
  const after = structuredClone(start);
  after.version = 5;
  after.itinerary.days![1].activities!.push({ id: "c", title: "Bánh khọt Gốc Vú Sữa", place_id: "bk1" });
  answers["POST /api/trips/t1/edit"] = [{ body: { ...after, advice: null } }];

  render(<TripEditor original={start} />);
  open();
  const card = (await screen.findByText("Bánh khọt Gốc Vú Sữa")).closest("li")!;
  expect(within(card).getByText("Chưa có trong danh sách đã lưu")).toBeTruthy();
  expect(within(card).queryByText("Xem trên bản đồ")).toBeNull();
  expect(within(card).queryByText(/Cách /)).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: "Tìm và thêm Bánh khọt Gốc Vú Sữa" }));
  expect(within(card).getByText("Đang tìm…")).toBeTruthy();
  expect((within(card).getByText("Đang tìm…") as HTMLButtonElement).disabled).toBe(true);

  await act(async () =>
    finishFind({ body: { message: { ...said("2", "assistant", "Ảnh có 1 điểm mới."), places: [foundCard] } } }),
  );

  const findReq = sentTo("POST /api/trips/t1/messages/2/places/0/find")[0];
  expect(findReq.headers.get("X-SerpApi-Key")).toBe("sk-1");
  // Goes straight into AddOption with the card's suggested day (2), even though nearest stop is on day 1.
  expect(screen.getByLabelText<HTMLSelectElement>("Vào ngày").value).toBe("2");
  expect(within(card).getByText("14 Nguyễn Trường Tộ")).toBeTruthy();

  fireEvent.click(screen.getByText("Tự sắp cho hợp"));
  await screen.findByText("Đã có trong lịch");
  expect(sentTo("POST /api/trips/t1/edit")[0].body).toMatchObject({ op: { type: "add", day: 2, place_id: "bk1" } });
});

it("handles a missing place after find and lets the user add it by name only", async () => {
  const start = twoDays();
  const unsavedCard = { name: "Quán Ẩn Danh", reason: "Quán địa phương.", day: 2, unsaved: true as const };
  const missingCard = { name: "Quán Ẩn Danh", reason: "Quán địa phương.", day: 2, missing: true as const };
  answers["GET /api/trips/t1/messages"] = [
    { body: { messages: [{ ...said("2", "assistant", "Ảnh có 1 điểm mới."), places: [unsavedCard] }] } },
  ];
  answers["POST /api/trips/t1/messages/2/places/0/find"] = [
    { body: { message: { ...said("2", "assistant", "Ảnh có 1 điểm mới."), places: [missingCard] } } },
  ];
  const after = structuredClone(start);
  after.version = 5;
  after.itinerary.days![1].activities!.push({ id: "c", title: "Quán Ẩn Danh" });
  answers["POST /api/trips/t1/edit"] = [{ body: { ...after, advice: null } }];

  render(<TripEditor original={start} />);
  open();
  const card = (await screen.findByText("Quán Ẩn Danh")).closest("li")!;
  fireEvent.click(screen.getByRole("button", { name: "Tìm và thêm Quán Ẩn Danh" }));

  await within(card).findByText("Chưa tìm thấy vị trí trên bản đồ");
  expect(screen.queryByText("Tự sắp cho hợp")).toBeNull();
  expect(within(card).queryByText("Xem trên bản đồ")).toBeNull();
  expect(within(card).queryByText(/Cách /)).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: "Thêm Quán Ẩn Danh bằng tên" }));
  expect(screen.getByLabelText<HTMLSelectElement>("Vào ngày").value).toBe("2");
  fireEvent.click(screen.getByText("Tự sắp cho hợp"));
  await screen.findByText("Đã có trong lịch");
  expect(sentTo("POST /api/trips/t1/edit")[0].body).toMatchObject({ op: { type: "add", day: 2, title: "Quán Ẩn Danh" } });
  const { op } = sentTo("POST /api/trips/t1/edit")[0].body as { op: Record<string, unknown> };
  expect(op).not.toHaveProperty("place_id");
  expect(op).not.toHaveProperty("lat");
  expect(op).not.toHaveProperty("lon");
});

it("shows the error in the box and keeps the card unsaved when find fails", async () => {
  const unsavedCard = { name: "Quán Lỗi", reason: "Đáng ghé.", day: 1, unsaved: true as const };
  answers["GET /api/trips/t1/messages"] = [
    { body: { messages: [{ ...said("2", "assistant", "Ảnh có 1 điểm mới."), places: [unsavedCard] }] } },
  ];
  answers["POST /api/trips/t1/messages/2/places/0/find"] = [
    { status: 503, body: { detail: "Chưa tra được chỗ này, thử lại sau nhé." } },
  ];

  render(<TripEditor original={trip(4, ["a"])} />);
  open();
  const card = (await screen.findByText("Quán Lỗi")).closest("li")!;
  fireEvent.click(screen.getByRole("button", { name: "Tìm và thêm Quán Lỗi" }));

  await screen.findByText("Chưa tra được chỗ này, thử lại sau nhé.");
  expect(within(card).getByText("Chưa có trong danh sách đã lưu")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Tìm và thêm Quán Lỗi" })).toBeTruthy();
  expect(screen.queryByText("Tự sắp cho hợp")).toBeNull();
});

it("explains assistant pictures and chosen place lookups on the privacy page", () => {
  render(<PrivacyPage />);
  expect(screen.getByText(/không lưu ảnh lịch trình bạn gửi.*khi gửi cho trợ lý/)).toBeTruthy();
  expect(screen.getByText(/dấu hiệu khi có gửi ảnh/)).toBeTruthy();
  expect(screen.getByText(/điểm trong ảnh bạn chọn tra thêm/)).toBeTruthy();
});

it("adds a place with a known position without its address, and does not scroll away from a looked-up card", async () => {
  const card = { name: "Bạch Dinh", category: "sight", address: "4 Trần Phú", unsaved: true, day: 1 };
  const found = { ...card, unsaved: undefined, lat: 10.35, lon: 107.07 };
  answers["GET /api/trips/t1/messages"] = [{ body: { messages: [{ ...said("2", "assistant", "Đáng thêm:"), places: [card] }] } }];
  answers["POST /api/trips/t1/messages/2/places/0/find"] = [
    { body: { message: { ...said("2", "assistant", "Đáng thêm:"), places: [found] } } },
  ];
  const scrolled = vi.spyOn(Element.prototype, "scrollTo").mockImplementation(() => {});
  render(<TripEditor original={trip(4, ["a"])} />);
  open();
  const find = await screen.findByRole("button", { name: "Tìm và thêm Bạch Dinh" });
  // The scroll for the first messages comes just after they are shown.
  await act(async () => {});
  scrolled.mockClear();
  fireEvent.click(find);
  fireEvent.click(await screen.findByText("Tự sắp cho hợp"));
  await waitFor(() => expect(sentTo("POST /api/trips/t1/edit")).toHaveLength(1));
  expect(scrolled).not.toHaveBeenCalled();
  expect((sentTo("POST /api/trips/t1/edit")[0].body as { op: object }).op).toEqual({
    type: "add", day: 1, title: "Bạch Dinh", category: "sight", lat: 10.35, lon: 107.07,
  });
  scrolled.mockRestore();
});

it("disables proposal buttons while finding an unsaved card on the message", async () => {
  const unsavedCard = { name: "Quán Ốc Mới", reason: "Đáng thử.", day: 1, unsaved: true as const };
  const foundCard = { place_id: "o1", name: "Quán Ốc Mới", category: "food", lat: 10.34, lon: 107.08, reason: "Đáng thử.", day: 1 };
  const msg = { ...said("2", "assistant", "Đề xuất và gợi ý:", pending), places: [unsavedCard] };
  let finishFind!: (answer: Reply) => void;
  answers["GET /api/trips/t1/messages"] = [{ body: { messages: [msg] } }];
  answers["POST /api/trips/t1/messages/2/places/0/find"] = [new Promise<Reply>((resolve) => (finishFind = resolve))];

  render(<TripEditor original={trip(4, ["a", "b"])} />);
  open();
  const findBtn = await screen.findByRole("button", { name: "Tìm và thêm Quán Ốc Mới" });
  const applyBtn = screen.getByRole("button", { name: "Áp dụng" }) as HTMLButtonElement;
  const dismissBtn = screen.getByRole("button", { name: "Bỏ qua" }) as HTMLButtonElement;
  expect(applyBtn.disabled).toBe(false);
  expect(dismissBtn.disabled).toBe(false);

  fireEvent.click(findBtn);
  expect(applyBtn.disabled).toBe(true);
  expect(dismissBtn.disabled).toBe(true);

  await act(async () => finishFind({ body: { message: { ...msg, places: [foundCard] } } }));
  expect(applyBtn.disabled).toBe(false);
  expect(dismissBtn.disabled).toBe(false);
});
