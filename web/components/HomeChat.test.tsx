import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import mapStyle from "@/lib/mapStyle.json";
import { EMPTY_DRAFT, type TripDraft } from "@/lib/tripDraft";
import Home from "./Home";

const router = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn() }));
const me = vi.hoisted(() => ({ user: null as object | null, signIn: vi.fn(async () => true) }));
vi.mock("next/navigation", () => ({ useRouter: () => router }));
vi.mock("@/lib/supabase/session", () => ({
  authHeaders: async () => (me.user ? { Authorization: "Bearer t" } : {}),
  currentUser: async () => me.user,
  signIn: me.signIn,
}));
vi.mock("./CountryMap", () => ({
  default: ({ to, far }: { to: { name: string } | null; far?: boolean }) => (
    <div data-testid="country-map" data-to={to?.name ?? ""} data-far={far ? "yes" : ""} />
  ),
}));

type Reply = { status?: number; body: object };
let answers: Record<string, Reply[]>;
let sent: { call: string; body: unknown; headers: Record<string, string> }[];
const sentTo = (call: string) => sent.filter((item) => item.call === call);

const draftOf = (patch: Partial<TripDraft> = {}): TripDraft => ({ ...EMPTY_DRAFT, ...patch });

beforeEach(() => {
  answers = { "GET /api/quota": [{ body: { remaining: 3, weekly: 5, today: 2 } }] };
  sent = [];
  me.user = { id: "u", email: "me@x.com", name: "Minh" };
  router.push.mockClear();
  router.replace.mockClear();
  me.signIn.mockClear();
  sessionStorage.clear();
  localStorage.clear();
  Element.prototype.scrollIntoView = () => {};
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const call = `${init?.method ?? "GET"} ${url}`;
      const headers = Object.fromEntries(new Headers(init?.headers).entries());
      sent.push({
        call,
        body: typeof init?.body === "string" ? JSON.parse(init.body) : init?.body,
        headers,
      });
      const queue = answers[call] ?? [];
      const answer = (queue.length > 1 ? queue.shift() : queue[0]) ?? { status: 404, body: {} };
      return new Response(JSON.stringify(answer.body), { status: answer.status ?? 200 });
    }),
  );
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const home = (today = "2027-01-05") => render(<Home today={today} />);
const chatInput = () => screen.getByLabelText("Bạn muốn đi đâu, mấy ngày?") as HTMLTextAreaElement;
const sendChat = (text: string) => {
  fireEvent.change(chatInput(), { target: { value: text } });
  fireEvent.click(screen.getByRole("button", { name: "Gửi" }));
};

it("flows from sentence to question to summary card and posts the expected job body", async () => {
  localStorage.setItem("own-keys", JSON.stringify({ gemini: "k-12345" }));
  answers["POST /api/trip-draft"] = [
    {
      body: {
        draft: draftOf({ destination: "Đà Lạt", country: "VN", num_days: 5 }),
        reply: "Đà Lạt, 5 ngày. Bạn đi hôm nào? Viết ngày cũng được, ví dụ 20/1.",
        complete: false,
        cities: null,
      },
    },
    {
      body: {
        draft: draftOf({
          destination: "Đà Lạt",
          country: "VN",
          num_days: 5,
          start_date: "2027-01-11",
          arrive_time: "09:30:00",
          leave_time: "18:15:00",
        }),
        reply: "Mình hiểu thế này. Mục nào chưa đúng thì bấm vào để đổi.",
        complete: true,
        cities: null,
      },
    },
  ];
  answers["POST /api/jobs"] = [{ status: 201, body: { id: "j9" } }];

  home();
  expect(screen.getByRole("log", { name: "Trò chuyện với trợ lý" })).toBeTruthy();
  // Form starts folded and map receives Europe direction signs.
  expect(screen.queryByLabelText("Điểm đến")).toBeNull();
  expect(screen.getByTestId("country-map").getAttribute("data-far")).toBe("yes");

  sendChat("Tôi muốn đi Đà Lạt 5 ngày");
  await screen.findByText(/Bạn đi hôm nào/);
  expect(sentTo("POST /api/trip-draft")[0].headers["x-gemini-key"]).toBe("k-12345");
  expect(screen.getByTestId("country-map").getAttribute("data-to")).toBe("Đà Lạt");
  // Samples disappear once conversation began.
  expect(screen.queryByRole("button", { name: "Đi Hà Giang 4 ngày" })).toBeNull();

  sendChat("tuần sau, bay 9:30 về 18:15");
  await screen.findByText("Mình hiểu thế này. Mục nào chưa đúng thì bấm vào để đổi.");
  const card = document.querySelector(".draft-card") as HTMLElement;
  expect(within(card).getByText("Đà Lạt 5 ngày")).toBeTruthy();
  expect(within(card).getByText("Hạ cánh 09:30, bay về 18:15")).toBeTruthy();
  expect(within(card).getByText(/hôm nay còn 2 lượt, tuần này còn 3\/5/)).toBeTruthy();
  expect(within(card).getByRole("link", { name: "Dùng key riêng" }).getAttribute("href")).toBe("/keys");

  fireEvent.click(within(card).getByRole("button", { name: "Lập lịch" }));
  await waitFor(() => expect(router.push).toHaveBeenCalledWith("/new/j9"));
  expect(sentTo("POST /api/jobs")[0].body).toEqual({
    destination: "Đà Lạt",
    num_days: 5,
    start_date: "2027-01-11",
    pace: "balanced",
    transport: null,
    country: "VN",
    arrive_time: "09:30",
    leave_time: "18:15",
  });
});

it("keeps one truth between card edits and the folded form in both directions without extra requests", async () => {
  answers["POST /api/trip-draft"] = [
    {
      body: {
        draft: draftOf({ destination: "Đà Lạt", country: "VN", num_days: 5, start_date: "2027-01-11" }),
        reply: "Mình hiểu thế này. Mục nào chưa đúng thì bấm vào để đổi.",
        complete: true,
        cities: null,
      },
    },
    {
      body: {
        draft: draftOf({ destination: "Đà Lạt", country: "VN", num_days: 7, start_date: "2027-01-11", transport: "car", pace: "relaxed" }),
        reply: "Đã đổi rồi.",
        complete: true,
        cities: null,
      },
    },
  ];
  home();
  sendChat("Đà Lạt 5 ngày 11/1");
  await screen.findByText("Đà Lạt 5 ngày");
  expect(sentTo("POST /api/trip-draft")).toHaveLength(1);

  // Edit transport and days in the card -> sends no request.
  const card = () => document.querySelector(".draft-card") as HTMLElement;
  fireEvent.click(within(card()).getByRole("button", { name: /Đi bằng/ }));
  expect(within(card()).getByText("Công cộng gồm metro, xe buýt và đi bộ.")).toBeTruthy();
  const transportButtons = within(card())
    .getAllByRole("button")
    .filter((button) => ["Tùy nơi đến", "Xe máy", "Ô tô", "Công cộng"].includes(button.textContent ?? ""));
  expect(transportButtons.map((button) => button.textContent)).toEqual(["Tùy nơi đến", "Xe máy", "Ô tô", "Công cộng"]);
  fireEvent.click(within(card()).getByRole("button", { name: "Ô tô" }));

  fireEvent.click(within(card()).getByRole("button", { name: /Số ngày/ }));
  fireEvent.click(within(card()).getByRole("button", { name: "7 ngày" }));
  expect(sentTo("POST /api/trip-draft")).toHaveLength(1);

  // Open the folded form -> shows 7 days (not 3!) and "car".
  fireEvent.click(screen.getByRole("button", { name: "Tự điền từng ô" }));
  expect(screen.getByRole("button", { name: "Ẩn các ô" })).toBeTruthy();
  const form = screen.getByLabelText("Điểm đến").closest("form")!;
  expect((screen.getByLabelText("Điểm đến") as HTMLInputElement).value).toBe("Đà Lạt");
  expect((screen.getByLabelText("Số ngày") as HTMLInputElement).value).toBe("7");
  expect((within(form).getByLabelText("Đi bằng") as HTMLSelectElement).value).toBe("car");

  // Edit in the form -> reflects immediately in the card.
  fireEvent.change(screen.getByLabelText("Số ngày"), { target: { value: "4" } });
  fireEvent.change(screen.getByLabelText("Nhịp đi"), { target: { value: "relaxed" } });
  expect(within(card()).getByText("Đà Lạt 4 ngày")).toBeTruthy();
  expect(within(card()).getByText("Thong thả")).toBeTruthy();

  // A new complete reply shows only the newest card (not two cards).
  sendChat("đổi sang 7 ngày");
  await screen.findByText("Đã đổi rồi.");
  expect(document.querySelectorAll(".draft-card")).toHaveLength(1);
});

it("keeps the chat draft across sign-in, shows the card again without auto-starting, and drops a past date", async () => {
  me.user = null;
  const complete = draftOf({ destination: "Tokyo", country: "JP", num_days: 5, start_date: "2027-01-10" });
  answers["POST /api/trip-draft"] = [
    { body: { draft: complete, reply: "Mình hiểu thế này.", complete: true, cities: null } },
  ];
  home("2027-01-05");
  sendChat("Đi Tokyo 5 ngày từ 10/1");
  await screen.findByText("Tokyo 5 ngày");

  fireEvent.click(screen.getByRole("button", { name: "Đăng nhập để lập lịch" }));
  await waitFor(() => expect(me.signIn).toHaveBeenCalledOnce());
  expect(sentTo("POST /api/jobs")).toEqual([]);

  // Come back signed in while date is still in the future -> card returns via text: "", no auto-start.
  cleanup();
  me.user = { id: "u", email: "me@x.com", name: "Minh" };
  sent = [];
  answers["POST /api/trip-draft"] = [
    { body: { draft: complete, reply: "Mình hiểu thế này.", complete: true, cities: null } },
  ];
  home("2027-01-05");
  await screen.findByText("Tokyo 5 ngày");
  expect(screen.getByRole("button", { name: "Lập lịch" })).toBeTruthy();
  expect(sentTo("POST /api/trip-draft")[0].body).toEqual({ text: "", draft: complete });
  expect(sentTo("POST /api/jobs")).toEqual([]);

  // Come back after the start date passed -> start_date is dropped and server asks for a new date.
  cleanup();
  sent = [];
  const dropped = draftOf({ destination: "Tokyo", country: "JP", num_days: 5, start_date: null });
  answers["POST /api/trip-draft"] = [
    { body: { draft: dropped, reply: "Tokyo, 5 ngày. Bạn đi hôm nào?", complete: false, cities: null } },
  ];
  home("2027-01-15");
  await screen.findByText("Tokyo, 5 ngày. Bạn đi hôm nào?");
  expect(sentTo("POST /api/trip-draft")[0].body).toEqual({ text: "", draft: dropped });
  expect(document.querySelector(".draft-card")).toBeNull();
});

it("shows the error, restores the text and opens the form on 429 and 503", async () => {
  answers["POST /api/trip-draft"] = [
    { status: 429, body: { detail: "Hôm nay bạn đã nhắn hết lượt dùng thử." } },
  ];
  home("2027-01-05");
  sendChat("Đi Đà Lạt 5 ngày");
  await screen.findByText("Hôm nay bạn đã nhắn hết lượt dùng thử.");
  // Text went back into the box and the form opened with 3 days & today.
  expect(chatInput().value).toBe("Đi Đà Lạt 5 ngày");
  expect((screen.getByLabelText("Số ngày") as HTMLInputElement).value).toBe("3");
  expect((screen.getAllByLabelText("Ngày đi")[0] as HTMLInputElement).value).toBe("2027-01-05");

  // 503 also opens the form after folding it back.
  fireEvent.click(screen.getByRole("button", { name: "Ẩn các ô" }));
  expect(screen.queryByLabelText("Điểm đến")).toBeNull();
  answers["POST /api/trip-draft"] = [{ status: 503, body: { detail: "AI đang bận." } }];
  fireEvent.click(screen.getByRole("button", { name: "Gửi" }));
  await screen.findByText("AI đang bận.");
  expect(screen.getByLabelText("Điểm đến")).toBeTruthy();
});

it("does not send on composing Enter or Shift+Enter, and sends on plain Enter", async () => {
  answers["POST /api/trip-draft"] = [
    { body: { draft: draftOf({ destination: "Huế" }), reply: "Huế, bạn đi mấy ngày?", complete: false, cities: null } },
  ];
  home();
  fireEvent.change(chatInput(), { target: { value: "Đi Huế" } });
  fireEvent.keyDown(chatInput(), { key: "Enter", isComposing: true });
  fireEvent.keyDown(chatInput(), { key: "Enter", shiftKey: true });
  expect(sentTo("POST /api/trip-draft")).toEqual([]);

  fireEvent.keyDown(chatInput(), { key: "Enter" });
  await screen.findByText("Huế, bạn đi mấy ngày?");
  expect(sentTo("POST /api/trip-draft")).toHaveLength(1);
});

it("handles city buttons with text: '' for both known and unknown cities without spending an AI turn", async () => {
  answers["POST /api/trip-draft"] = [
    {
      body: {
        draft: draftOf({ destination: "Nhật Bản", num_days: 7 }),
        reply: "Nhật Bản rộng quá cho một chuyến. Bạn muốn đi đâu?",
        complete: false,
        cities: { country: "Nhật Bản", choose: ["Tokyo", "Sapporo"] },
      },
    },
    {
      body: {
        draft: draftOf({ destination: "Tokyo", country: "JP", num_days: 7 }),
        reply: "Tokyo, 7 ngày. Bạn đi hôm nào?",
        complete: false,
        cities: null,
      },
    },
  ];
  home();
  sendChat("Đi Nhật 1 tuần");
  fireEvent.click(await screen.findByRole("button", { name: "Tokyo" }));
  await screen.findByText("Tokyo, 7 ngày. Bạn đi hôm nào?");
  expect(sentTo("POST /api/trip-draft")[1].body).toEqual({
    text: "",
    draft: draftOf({ destination: "Tokyo", country: "JP", num_days: 7 }),
  });

  // Unknown city keeps its country name ("Sapporo, Nhật Bản").
  cleanup();
  sent = [];
  answers["POST /api/trip-draft"] = [
    {
      body: {
        draft: draftOf({ destination: "Nhật Bản", num_days: 7 }),
        reply: "Nhật Bản rộng quá cho một chuyến. Bạn muốn đi đâu?",
        complete: false,
        cities: { country: "Nhật Bản", choose: ["Sapporo"] },
      },
    },
    {
      body: {
        draft: draftOf({ destination: "Sapporo, Nhật Bản", country: null, num_days: 7 }),
        reply: "Sapporo, Nhật Bản, 7 ngày. Bạn đi hôm nào?",
        complete: false,
        cities: null,
      },
    },
  ];
  home();
  sendChat("Đi Nhật 1 tuần");
  fireEvent.click(await screen.findByRole("button", { name: "Sapporo" }));
  await screen.findByText("Sapporo, Nhật Bản, 7 ngày. Bạn đi hôm nào?");
  expect(sentTo("POST /api/trip-draft")[1].body).toEqual({
    text: "",
    draft: draftOf({ destination: "Sapporo, Nhật Bản", country: null, num_days: 7 }),
  });
});

it("fills only the input box when a sample button is clicked", () => {
  home();
  const sample = screen.getByRole("button", { name: "Đi Hà Giang 4 ngày" });
  expect(screen.getByRole("button", { name: "Quy Nhơn cuối tuần này" })).toBeTruthy();
  fireEvent.click(sample);
  expect(chatInput().value).toBe("Đi Hà Giang 4 ngày");
  expect(sentTo("POST /api/trip-draft")).toEqual([]);
  // Samples are still visible because nothing was sent yet.
  expect(screen.getByRole("button", { name: "Đi Hà Giang 4 ngày" })).toBeTruthy();
});

it("shows waiting dots and sends only one message at a time", async () => {
  let resolveFetch!: (value: Response) => void;
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init?: RequestInit) => {
      const call = `${init?.method ?? "GET"} ${url}`;
      sent.push({ call, body: typeof init?.body === "string" ? JSON.parse(init.body) : init?.body, headers: {} });
      if (call === "POST /api/trip-draft") {
        return new Promise<Response>((resolve) => {
          resolveFetch = resolve;
        });
      }
      return Promise.resolve(new Response(JSON.stringify({ remaining: 3, weekly: 5, today: 2 }), { status: 200 }));
    }),
  );

  home();
  sendChat("Đi Huế 3 ngày");
  expect(document.querySelector(".waiting .dots")).toBeTruthy();
  expect((screen.getByRole("button", { name: "Gửi" }) as HTMLButtonElement).disabled).toBe(true);
  await waitFor(() => expect(sentTo("POST /api/trip-draft")).toHaveLength(1));
  // Trying to send a second message while waiting does nothing.
  fireEvent.change(chatInput(), { target: { value: "thêm nữa" } });
  fireEvent.keyDown(chatInput(), { key: "Enter" });
  expect(sentTo("POST /api/trip-draft")).toHaveLength(1);

  resolveFetch(
    new Response(
      JSON.stringify({
        draft: draftOf({ destination: "Huế", country: "VN", num_days: 3 }),
        reply: "Huế, 3 ngày. Bạn đi hôm nào?",
        complete: false,
        cities: null,
      }),
      { status: 200 },
    ),
  );
  await screen.findByText("Huế, 3 ngày. Bạn đi hôm nào?");
  expect(document.querySelector(".waiting .dots")).toBeNull();
});

it("offers only the four transport choices in PlanForm and three in TourForm", async () => {
  home();
  fireEvent.click(screen.getByRole("button", { name: "Tự điền từng ô" }));
  await screen.findByText("Lập lịch");
  const form = screen.getByLabelText("Điểm đến").closest("form")!;
  const planOptions = [...(within(form).getByLabelText("Đi bằng") as HTMLSelectElement).options].map((option) => [
    option.value,
    option.textContent,
  ]);
  expect(planOptions).toEqual([
    ["", "Tùy nơi đến"],
    ["motorbike", "Xe máy"],
    ["car", "Ô tô"],
    ["transit", "Công cộng"],
  ]);

  fireEvent.click(screen.getByRole("button", { name: "Gửi ảnh lịch trình" }));
  const tourSelect = document.querySelector(".tour-form select[name=transport]") as HTMLSelectElement;
  const tourOptions = [...tourSelect.options].map((option) => [option.value, option.textContent]);
  expect(tourOptions).toEqual([
    ["motorbike", "Xe máy"],
    ["car", "Ô tô"],
    ["transit", "Công cộng"],
  ]);
});

it("uses the light Asia palette far out while keeping zoom 9+ and archipelago labels intact", () => {
  const layer = (id: string) => mapStyle.layers.find((item) => item.id === id) as Record<string, unknown>;
  expect((layer("background").paint as Record<string, unknown>)["background-color"]).toEqual([
    "interpolate",
    ["linear"],
    ["zoom"],
    6.6,
    "#FBFCFC",
    9,
    "#EDF1F0",
  ]);
  expect((layer("water").paint as Record<string, unknown>)["fill-color"]).toEqual([
    "interpolate",
    ["linear"],
    ["zoom"],
    6.6,
    "#D3E0E6",
    9,
    "#A6D0EC",
  ]);
  expect((layer("vietnam").paint as Record<string, unknown>)["fill-color"]).toBe("#F6C21C");
  const islandNames = layer("island_names");
  expect((islandNames.layout as Record<string, unknown>)["text-allow-overlap"]).toBe(true);
  expect((islandNames.layout as Record<string, unknown>)["text-ignore-placement"]).toBe(true);
  expect((islandNames.paint as Record<string, unknown>)["text-color"]).toBe("#14202B");
  const names = mapStyle.sources.islands.data.features
    .filter((feature) => "label" in feature.properties)
    .map((feature) => feature.properties.name);
  expect(names).toEqual(["Quần đảo\nHoàng Sa", "Quần đảo\nTrường Sa"]);
});

it("keeps form edits made while a chat reply or city choice is in flight", async () => {
  let resolveChat!: (value: Response) => void;
  let resolveCity!: (value: Response) => void;
  let chatCalls = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init?: RequestInit) => {
      const call = `${init?.method ?? "GET"} ${url}`;
      sent.push({ call, body: typeof init?.body === "string" ? JSON.parse(init.body) : init?.body, headers: {} });
      if (call === "POST /api/trip-draft") {
        chatCalls++;
        if (chatCalls === 1) return new Promise<Response>((resolve) => { resolveChat = resolve; });
        if (chatCalls === 2) return new Promise<Response>((resolve) => { resolveCity = resolve; });
      }
      return Promise.resolve(new Response(JSON.stringify({ remaining: 3, weekly: 5, today: 2 }), { status: 200 }));
    }),
  );

  home("2027-01-05");
  fireEvent.click(screen.getByRole("button", { name: "Tự điền từng ô" }));
  sendChat("đi Nhật Bản");
  await waitFor(() => expect(sentTo("POST /api/trip-draft")).toHaveLength(1));

  // Edit days in the form while waiting for the reply; reply changes only the place.
  fireEvent.change(screen.getByLabelText("Số ngày"), { target: { value: "6" } });
  resolveChat(
    new Response(
      JSON.stringify({
        draft: draftOf({ destination: "Nhật Bản", num_days: 3, start_date: "2027-01-05" }),
        reply: "Nhật Bản rộng quá cho một chuyến. Bạn muốn đi đâu?",
        complete: false,
        cities: { country: "Nhật Bản", choose: ["Tokyo"] },
      }),
      { status: 200 },
    ),
  );
  await screen.findByRole("button", { name: "Tokyo" });
  expect((screen.getByLabelText("Điểm đến") as HTMLInputElement).value).toBe("Nhật Bản");
  expect((screen.getByLabelText("Số ngày") as HTMLInputElement).value).toBe("6");

  // Edit days again while choosing a city button is in flight.
  fireEvent.click(screen.getByRole("button", { name: "Tokyo" }));
  await waitFor(() => expect(sentTo("POST /api/trip-draft")).toHaveLength(2));
  fireEvent.change(screen.getByLabelText("Số ngày"), { target: { value: "8" } });
  resolveCity(
    new Response(
      JSON.stringify({
        draft: draftOf({ destination: "Tokyo", country: "JP", num_days: 6, start_date: "2027-01-05" }),
        reply: "Mình hiểu thế này.",
        complete: true,
        cities: null,
      }),
      { status: 200 },
    ),
  );
  await screen.findByText("Tokyo 8 ngày");
  expect((screen.getByLabelText("Số ngày") as HTMLInputElement).value).toBe("8");
});

it("does not stick a guessed transport when typing Huế then switching to Tokyo in chat", async () => {
  answers["POST /api/trip-draft"] = [
    {
      body: {
        draft: draftOf({ destination: "Tokyo", country: "JP", num_days: 3, start_date: "2027-01-05", transport: null }),
        reply: "Mình hiểu thế này.",
        complete: true,
        cities: null,
      },
    },
  ];
  home("2027-01-05");
  fireEvent.click(screen.getByRole("button", { name: "Tự điền từng ô" }));
  fireEvent.change(screen.getByLabelText("Điểm đến"), { target: { value: "Huế" } });
  const form = screen.getByLabelText("Điểm đến").closest("form")!;
  expect((within(form).getByLabelText("Đi bằng") as HTMLSelectElement).value).toBe("");

  sendChat("đi Tokyo");
  await screen.findByText("Tokyo 3 ngày");
  expect((sentTo("POST /api/trip-draft")[0].body as { draft: TripDraft }).draft.transport).toBeNull();
  expect((within(form).getByLabelText("Đi bằng") as HTMLSelectElement).value).toBe("");
});

it("keeps the card date editor open while typing and refuses past start dates on both card and form", async () => {
  answers["POST /api/trip-draft"] = [
    {
      body: {
        draft: draftOf({ destination: "Đà Lạt", country: "VN", num_days: 3, start_date: "2027-01-10" }),
        reply: "Mình hiểu thế này.",
        complete: true,
        cities: null,
      },
    },
  ];
  home("2027-01-05");
  sendChat("Đà Lạt 3 ngày 10/1");
  await screen.findByText("Đà Lạt 3 ngày");

  const card = document.querySelector(".draft-card") as HTMLElement;
  fireEvent.click(within(card).getByRole("button", { name: /Ngày đi/ }));
  const dateInput = within(card).getByLabelText("Ngày khác") as HTMLInputElement;
  fireEvent.change(dateInput, { target: { value: "0002-01-10" } });
  // Editor stays open while keyboard segment editing produces intermediate dates.
  expect(within(card).getByLabelText("Ngày khác")).toBeTruthy();

  // Launching from the card with a past date is refused with a message.
  fireEvent.click(within(card).getByRole("button", { name: "Lập lịch" }));
  expect(within(card).getByRole("alert").textContent).toContain("Ngày đi đã qua rồi");
  expect(sentTo("POST /api/jobs")).toEqual([]);

  // Launching from the form with a past date is also refused with a message.
  fireEvent.click(screen.getByRole("button", { name: "Tự điền từng ô" }));
  const form = screen.getByLabelText("Điểm đến").closest("form")!;
  fireEvent.change(within(form).getByLabelText("Ngày đi"), { target: { value: "2027-01-04" } });
  fireEvent.submit(form);
  expect(within(form).getByRole("alert").textContent).toContain("Ngày đi đã qua rồi");
  expect(sentTo("POST /api/jobs")).toEqual([]);
});

it("shows launch problems and server city choices only in the surface that launched", async () => {
  answers["POST /api/trip-draft"] = [
    {
      body: {
        draft: draftOf({ destination: "Nhật Bản", num_days: 4, start_date: "2027-01-10" }),
        reply: "Mình hiểu thế này.",
        complete: true,
        cities: null,
      },
    },
  ];
  answers["POST /api/jobs"] = [
    { status: 429, body: { detail: "Bạn đã dùng hết lượt." } },
    { body: { country: "Nhật Bản", choose: ["Osaka"] } },
  ];
  home("2027-01-05");
  sendChat("Nhật Bản 4 ngày 10/1");
  await screen.findByText("Nhật Bản 4 ngày");
  fireEvent.click(screen.getByRole("button", { name: "Tự điền từng ô" }));

  const card = document.querySelector(".draft-card") as HTMLElement;
  const form = screen.getByLabelText("Điểm đến").closest("form")!;

  // Launch from card -> alert appears once, only in the card.
  fireEvent.click(within(card).getByRole("button", { name: "Lập lịch" }));
  await waitFor(() => expect(within(card).getByRole("alert").textContent).toBe("Bạn đã dùng hết lượt."));
  expect(screen.getAllByRole("alert")).toHaveLength(1);
  expect(within(form).queryByRole("alert")).toBeNull();

  // Launch from form -> server city choice appears once, only in the form.
  fireEvent.submit(form);
  await waitFor(() => expect(within(form).getByRole("button", { name: "Osaka" })).toBeTruthy());
  expect(screen.getAllByRole("button", { name: "Osaka" })).toHaveLength(1);
  expect(within(card).queryByRole("button", { name: "Osaka" })).toBeNull();
});

it("keeps from:'chat' while restore is pending and opens the form with an error if restore fails", async () => {
  let resolveRestore!: (value: Response) => void;
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init?: RequestInit) => {
      const call = `${init?.method ?? "GET"} ${url}`;
      sent.push({ call, body: typeof init?.body === "string" ? JSON.parse(init.body) : init?.body, headers: {} });
      if (call === "POST /api/trip-draft") {
        return new Promise<Response>((resolve) => { resolveRestore = resolve; });
      }
      return Promise.resolve(new Response(JSON.stringify({ remaining: 3, weekly: 5, today: 2 }), { status: 200 }));
    }),
  );

  // Saved chat draft with a past date (which readDraft drops to null).
  sessionStorage.setItem(
    "plan-form",
    JSON.stringify({
      draft: draftOf({ destination: "Tokyo", country: "JP", num_days: 5, start_date: "2027-01-01" }),
      from: "chat",
    }),
  );
  home("2027-01-05");
  await waitFor(() => expect(sentTo("POST /api/trip-draft")).toHaveLength(1));

  // While restore is pending, sessionStorage must NOT be overwritten to from: "form".
  expect(JSON.parse(sessionStorage.getItem("plan-form")!).from).toBe("chat");

  // Restore fails -> page is not blank: shows error message and opens form with known fields.
  resolveRestore(new Response(JSON.stringify({ detail: "Máy chủ tạm bận." }), { status: 503 }));
  await screen.findByText("Máy chủ tạm bận.");
  expect((screen.getByLabelText("Điểm đến") as HTMLInputElement).value).toBe("Tokyo");
  expect((screen.getByLabelText("Số ngày") as HTMLInputElement).value).toBe("5");
  expect((screen.getAllByLabelText("Ngày đi")[0] as HTMLInputElement).value).toBe("2027-01-05");
});
