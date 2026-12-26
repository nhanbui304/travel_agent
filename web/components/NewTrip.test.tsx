import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { demoTrip } from "@/lib/demo";
import { parseTrip } from "@/lib/trip";
import Home from "./Home";
import JobProgress from "./JobProgress";
import KeepTrip from "./KeepTrip";
import ErrorPage from "@/app/error";
import NotFound from "@/app/not-found";
import MyTrips from "./MyTrips";
import PlaceDetails from "./PlaceDetails";
import TourExample from "./TourExample";

const router = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn() }));
const me = vi.hoisted(() => ({ user: null as object | null, signIn: vi.fn(async () => true) }));
vi.mock("next/navigation", () => ({ useRouter: () => router }));
vi.mock("@/lib/supabase/session", () => ({
  authHeaders: async () => ({ Authorization: "Bearer t" }),
  currentUser: async () => me.user,
  signIn: me.signIn,
}));

// "METHOD path" -> answers, the last one is kept.
let answers: Record<string, { status?: number; body: object }[]>;
let sent: { call: string; body: unknown; type: string | null }[];
const sentTo = (call: string) => sent.filter((request) => request.call === call);

beforeEach(() => {
  answers = { "GET /api/quota": [{ body: { remaining: 3, weekly: 5, today: 2 } }] };
  sent = [];
  me.user = { id: "u", email: "me@x.com", name: "Minh" };
  router.push.mockClear();
  router.replace.mockClear();
  me.signIn.mockClear();
  sessionStorage.clear();
  // The preview; jsdom cannot make one.
  URL.createObjectURL = () => "blob:picture";
  URL.revokeObjectURL = () => {};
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
        type: new Headers(init?.headers).get("Content-Type"),
      });
      const queue = answers[call] ?? [];
      const answer = (queue.length > 1 ? queue.shift() : queue[0]) ?? { status: 404, body: {} };
      return new Response(JSON.stringify(answer.body), { status: answer.status ?? 200 });
    }),
  );
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const home = (today = "2027-01-05") => render(<Home today={today} />);
const openForm = () => fireEvent.click(screen.getByRole("button", { name: "Tự điền từng ô" }));
const fill = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const planForm = () => screen.getByLabelText("Điểm đến").closest("form")!;

it("sends the form and opens the progress page", async () => {
  answers["POST /api/jobs"] = [{ status: 201, body: { id: "j1" } }];
  home();
  openForm();
  await screen.findByText(/hôm nay còn 2 lượt, tuần này còn 3\/5/);
  fill("Điểm đến", " Huế ");
  fill("Số ngày", "2");
  fireEvent.click(screen.getByText("Lập lịch"));
  await waitFor(() => expect(router.push).toHaveBeenCalledWith("/new/j1"));
  expect(sentTo("POST /api/jobs")[0].body).toEqual({
    destination: "Huế",
    num_days: 2,
    start_date: "2027-01-05",
    pace: "balanced",
    transport: null,
    country: "VN",
  });
});

const goingBy = () => (planForm().elements.namedItem("transport") as HTMLSelectElement).value;

it("keeps transport unset until the visitor chooses one", async () => {
  home();
  openForm();
  await screen.findByText("Lập lịch");
  expect(goingBy()).toBe("");
  fill("Điểm đến", "Singapore");
  expect(goingBy()).toBe("");
  fill("Điểm đến", "Huế");
  expect(goingBy()).toBe("");
  fill("Điểm đến", "Lisbon");
  expect(goingBy()).toBe("");
  fireEvent.change(planForm().elements.namedItem("transport") as HTMLSelectElement, { target: { value: "car" } });
  fill("Điểm đến", "Huế");
  expect(goingBy()).toBe("car");
});

it("leaves the country and how to get around to the server for a place it does not know", async () => {
  answers["POST /api/jobs"] = [{ status: 201, body: { id: "j1" } }];
  home();
  openForm();
  await screen.findByText("Lập lịch");
  fill("Điểm đến", "Lisbon");
  fireEvent.submit(planForm());
  await waitFor(() => expect(router.push).toHaveBeenCalled());
  expect(sentTo("POST /api/jobs")[0].body).toEqual({
    destination: "Lisbon",
    num_days: 3,
    start_date: "2027-01-05",
    pace: "balanced",
    transport: null,
  });
});

it("asks which city when a big country was typed", async () => {
  answers["POST /api/jobs"] = [
    { body: { country: "Nhật Bản", choose: ["Tokyo", "Sapporo"] } },
    { status: 201, body: { id: "j1" } },
  ];
  home();
  openForm();
  await screen.findByText("Lập lịch");
  fill("Điểm đến", "Nhật Bản");
  fill("Số ngày", "4");
  fill("Hạ cánh lúc", "10:30");
  fill("Bay về lúc", "15:00");
  fireEvent.submit(planForm());
  fireEvent.click(await screen.findByText("Tokyo"));
  await waitFor(() => expect(router.push).toHaveBeenCalledWith("/new/j1"));
  expect((screen.getByLabelText("Điểm đến") as HTMLInputElement).value).toBe("Tokyo");
  expect(sentTo("POST /api/jobs")[1].body).toEqual({
    destination: "Tokyo",
    num_days: 4,
    start_date: "2027-01-05",
    pace: "balanced",
    transport: null,
    country: "JP",
    arrive_time: "10:30",
    leave_time: "15:00",
  });
});

it("names the country of a chosen city it does not know", async () => {
  answers["POST /api/jobs"] = [{ body: { country: "Nhật Bản", choose: ["Sapporo"] } }];
  home();
  openForm();
  await screen.findByText("Lập lịch");
  fill("Điểm đến", "Nhật Bản");
  fireEvent.submit(planForm());
  fireEvent.click(await screen.findByText("Sapporo"));
  await waitFor(() => expect(sentTo("POST /api/jobs")).toHaveLength(2));
  expect(sentTo("POST /api/jobs")[1].body).toMatchObject({ destination: "Sapporo, Nhật Bản" });
});

it("drops the cities to choose from when another place is typed", async () => {
  answers["POST /api/jobs"] = [{ body: { country: "Nhật Bản", choose: ["Tokyo"] } }];
  home();
  openForm();
  await screen.findByText("Lập lịch");
  fill("Điểm đến", "Nhật Bản");
  fireEvent.submit(planForm());
  await screen.findByText("Tokyo");
  fill("Điểm đến", "Huế");
  expect(screen.queryByText("Tokyo")).toBeNull();
});

it("says why a trip was refused and lets the visitor try again", async () => {
  answers["POST /api/jobs"] = [{ status: 429, body: { detail: "Bạn đã dùng hết lượt." } }];
  home();
  openForm();
  await screen.findByText("Lập lịch");
  fireEvent.submit(planForm());
  await screen.findByText("Bạn muốn đi đâu? Nhập điểm đến nhé.");
  fill("Điểm đến", "Huế");
  fireEvent.submit(planForm());
  await screen.findByText("Bạn đã dùng hết lượt.");
  expect((screen.getByText("Lập lịch") as HTMLButtonElement).disabled).toBe(false);
  expect(router.push).not.toHaveBeenCalled();
});

it("keeps what was typed while signing in, except a day that has passed", async () => {
  me.user = null;
  home();
  openForm();
  fireEvent.click(await screen.findByText("Đăng nhập để lập lịch"));
  expect(me.signIn).not.toHaveBeenCalled();
  fill("Điểm đến", "Đà Lạt");
  fill("Nhịp đi", "packed");
  fill("Hạ cánh lúc", "10:30");
  fill("Bay về lúc", "15:00");
  fireEvent.submit(planForm());
  await waitFor(() => expect(me.signIn).toHaveBeenCalled());
  expect(sent).toEqual([]);
  cleanup();
  home("2027-01-09");
  expect((screen.getByLabelText("Điểm đến") as HTMLInputElement).value).toBe("Đà Lạt");
  expect((screen.getByLabelText("Nhịp đi") as HTMLSelectElement).value).toBe("packed");
  expect((screen.getByLabelText("Hạ cánh lúc") as HTMLInputElement).value).toBe("10:30");
  expect((screen.getByLabelText("Bay về lúc") as HTMLInputElement).value).toBe("15:00");
  expect(screen.getByText("Có giờ bay?").closest("details")!.open).toBe(true);
  expect((screen.getAllByLabelText("Ngày đi")[0] as HTMLInputElement).value).toBe("2027-01-09");
});

it("sends a tour picture with its text", async () => {
  answers["POST /api/jobs/tour"] = [{ status: 201, body: { id: "j2" } }];
  home();
  fireEvent.click(screen.getByRole("button", { name: "Gửi ảnh lịch trình" }));
  const picker = await screen.findByLabelText("Ảnh lịch trình");
  const choose = (file: File) => fireEvent.change(picker, { target: { files: [file] } });
  choose(new File(["x"], "a.pdf", { type: "application/pdf" }));
  expect(screen.getByText("Chỉ nhận ảnh png, jpg hoặc webp.")).toBeTruthy();
  choose(new File([new Uint8Array(4 * 1024 * 1024 + 1)], "to.png", { type: "image/png" }));
  expect(screen.getByText(/lớn hơn 4 MB/)).toBeTruthy();
  fireEvent.click(screen.getByText("Dựng lịch"));
  expect(screen.getByText("Hãy chọn ảnh hoặc dán chữ của lịch trình.")).toBeTruthy();
  choose(new File(["x"], "tour.png", { type: "image/png" }));
  fill("Chữ của lịch trình", "Đà Nẵng");
  fireEvent.click(screen.getByText("Dựng lịch"));
  await waitFor(() => expect(router.push).toHaveBeenCalledWith("/new/j2"));
  const { body, type } = sentTo("POST /api/jobs/tour")[0];
  // The browser has to add the separator itself.
  expect(type).toBeNull();
  const form = body as FormData;
  expect([(form.get("image") as File).name, form.get("text")]).toEqual(["tour.png", "Đà Nẵng"]);
});

it("takes a pasted picture and keeps it while signing in", async () => {
  me.user = null;
  home();
  const image = new File(["abc"], "tiktok.png", { type: "image/png" });
  fireEvent.paste(document.body, { clipboardData: { files: [image] } });
  expect(screen.getByRole("button", { name: "Gửi ảnh lịch trình" }).getAttribute("aria-expanded")).toBe("true");
  expect(screen.getByText("tiktok.png")).toBeTruthy();
  fireEvent.change(document.querySelector(".tour-form [name=transport]")!, { target: { value: "car" } });
  fireEvent.click(await screen.findByText("Đăng nhập để dựng lịch"));
  await waitFor(() => expect(me.signIn).toHaveBeenCalled());
  expect(sent).toEqual([]);

  cleanup();
  me.user = { id: "u", email: "me@x.com", name: "Minh" };
  answers["POST /api/jobs/tour"] = [{ status: 201, body: { id: "j3" } }];
  home();
  expect(await screen.findByText("tiktok.png")).toBeTruthy();
  fireEvent.click(await screen.findByText("Dựng lịch"));
  await waitFor(() => expect(router.push).toHaveBeenCalledWith("/new/j3"));
  const form = sentTo("POST /api/jobs/tour")[0].body as FormData;
  expect(await (form.get("image") as File).text()).toBe("abc");
  expect(form.get("transport")).toBe("car");
});

it("leaves pasted words to the field they are for", () => {
  home();
  fireEvent.paste(screen.getByLabelText("Bạn muốn đi đâu, mấy ngày?"), { clipboardData: { files: [] } });
  expect(screen.getByRole("button", { name: "Gửi ảnh lịch trình" }).getAttribute("aria-expanded")).toBe("false");
});

it("shows what the check changes in the example", () => {
  const { container } = render(<TourExample day={parseTrip(demoTrip).days[1]} />);
  expect(screen.getByText("Ví dụ ảnh bạn chụp lại")).toBeTruthy();
  expect(screen.getByText(/^Ví dụ lịch bạn nhận lại/)).toBeTruthy();
  const [before, after] = [".shot li", ".tour-result li"].map((query) =>
    [...container.querySelectorAll(query)].map((item) => item.textContent),
  );
  expect(before[2]).toBe("09:00 Tượng Chúa Kitô Vua");
  expect(after[2]).toBe("309:35Tượng Chúa Kitô Vua2,7 km, 8 phút tới điểm sau");
  expect(before).toHaveLength(5);
  expect(screen.getByText("Đã lùi Tượng Chúa Kitô Vua từ 09:00 sang 09:35 để kịp đường đi")).toBeTruthy();
});

const job = (step: string, more = {}) => ({
  body: { id: "j1", kind: "plan", destination: "Huế", step, busy: false, trip_id: null, error: null, ...more },
});

it("runs one step after another and opens the trip", async () => {
  answers["GET /api/jobs/j1"] = [job("research")];
  answers["POST /api/jobs/j1/run"] = [job("places"), job("plan"), job("routes"), job("done", { trip_id: "t9" })];
  sessionStorage.setItem("plan-form", "{}");
  render(<JobProgress id="j1" />);
  await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/trip/t9"));
  expect(sentTo("POST /api/jobs/j1/run")).toHaveLength(4);
  expect(sessionStorage.getItem("plan-form")).toBeNull();
});

it("waits while another page works on it and after a lost connection", async () => {
  vi.useFakeTimers();
  answers["GET /api/jobs/j1"] = [job("plan")];
  answers["POST /api/jobs/j1/run"] = [job("plan", { busy: true }), { status: 504, body: {} }, job("done", { trip_id: "t9" })];
  render(<JobProgress id="j1" />);
  await act(async () => void (await vi.advanceTimersByTimeAsync(100)));
  expect(screen.getByText("Đang lập lịch Huế")).toBeTruthy();
  expect(screen.getAllByText("Xong")).toHaveLength(2);
  expect(screen.getByRole("status").textContent).toBe("Đang làm: Xếp lịch từng ngày");
  expect(sentTo("POST /api/jobs/j1/run")).toHaveLength(1);
  await act(async () => void (await vi.advanceTimersByTimeAsync(4000)));
  expect(sentTo("POST /api/jobs/j1/run")).toHaveLength(2);
  await act(async () => void (await vi.advanceTimersByTimeAsync(4000)));
  expect(router.replace).toHaveBeenCalledWith("/trip/t9");
});

it("stops asking when the page is closed", async () => {
  vi.useFakeTimers();
  answers["GET /api/jobs/j1"] = answers["POST /api/jobs/j1/run"] = [job("plan", { busy: true })];
  const page = render(<JobProgress id="j1" />);
  await act(async () => void (await vi.advanceTimersByTimeAsync(100)));
  page.unmount();
  await vi.advanceTimersByTimeAsync(30000);
  expect(sentTo("POST /api/jobs/j1/run")).toHaveLength(1);
});

it("shows why a trip failed, and gives up when the job is not theirs", async () => {
  answers["GET /api/jobs/j1"] = [job("research")];
  answers["POST /api/jobs/j1/run"] = [job("failed", { error: "Gemini đang quá tải." })];
  render(<JobProgress id="j1" />);
  await screen.findByText("Gemini đang quá tải.");
  expect(screen.getByText("Lượt này không bị trừ.")).toBeTruthy();
  expect(screen.getByText("Về trang chủ").getAttribute("href")).toBe("/");
  cleanup();
  answers["POST /api/jobs/j2/run"] = [{ status: 404, body: { detail: "Không tìm thấy lịch đang lập này." } }];
  render(<JobProgress id="j2" />);
  await screen.findByText("Không tìm thấy lịch đang lập này.");
  expect(sentTo("POST /api/jobs/j2/run")).toHaveLength(1);
});

const summary = (id: string, more = {}) => ({
  id,
  destination: `Nơi ${id}`,
  num_days: 3,
  start_date: "2027-01-05",
  created_at: "2026-12-23T00:54:32+00:00",
  updated_at: "",
  role: "owner",
  ...more,
});

it("lists trips and deletes only after asking", async () => {
  answers["GET /api/trips"] = [{ body: { trips: [summary("a"), summary("b", { role: "edit", owner: "ban@x.com" })] } }];
  answers["GET /api/jobs"] = [{ body: { jobs: [job("plan").body] } }];
  answers["DELETE /api/trips/a"] = [{ status: 503, body: { detail: "Chưa lưu được." } }, { body: {} }];
  render(<MyTrips />);
  await screen.findByText("Nơi a");
  // Saved places have a page of their own.
  expect(screen.queryByRole("heading", { name: "Địa điểm yêu thích" })).toBeNull();
  expect(screen.getByRole("link", { name: "Địa điểm yêu thích" }).getAttribute("href")).toBe("/favourites");
  expect(screen.getByText("ban@x.com mời bạn cùng sửa")).toBeTruthy();
  expect(await screen.findByText("Làm tiếp")).toBeTruthy();
  // Somebody else's trip cannot be deleted.
  expect(screen.getAllByText("Xóa")).toHaveLength(1);
  fireEvent.click(screen.getByText("Xóa"));
  expect(sentTo("DELETE /api/trips/a")).toHaveLength(0);
  fireEvent.click(screen.getByText("Xóa chuyến"));
  await screen.findByText("Chưa lưu được.");
  fireEvent.click(screen.getByText("Xóa chuyến"));
  await waitFor(() => expect(screen.queryByText("Nơi a")).toBeNull());
  expect(screen.getByText("Nơi b")).toBeTruthy();
  // The keyboard does not start over at the top of the page.
  await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("heading", { level: 1 })));
});

it("says so when the sign-in page does not open", async () => {
  me.user = null;
  me.signIn.mockResolvedValueOnce(false);
  render(<MyTrips />);
  const button = await screen.findByText("Đăng nhập");
  fireEvent.click(button);
  expect((await screen.findByRole("alert")).textContent).toContain("Chưa mở được trang đăng nhập");
  fireEvent.click(button);
  await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
});

it("shows the way to a first trip when there is none, and asks again after a failure", async () => {
  answers["GET /api/trips"] = [{ status: 503, body: { detail: "Máy chủ đang bận." } }, { body: { trips: [] } }];
  answers["GET /api/jobs"] = [{ body: { jobs: [] } }];
  render(<MyTrips />);
  expect((await screen.findByRole("alert")).textContent).toContain("Máy chủ đang bận.");
  fireEvent.click(screen.getByText("Thử lại"));
  expect((await screen.findByText("Lập chuyến đầu tiên")).getAttribute("href")).toBe("/");
  expect(screen.getByText("Xem chuyến mẫu").getAttribute("href")).toBe("/demo");
  expect(screen.queryByRole("alert")).toBeNull();
});

it("offers a way on from a missing page and from a broken one", () => {
  render(<NotFound />);
  expect(screen.getByText("Về trang chủ").getAttribute("href")).toBe("/");
  cleanup();
  const reset = vi.fn();
  render(<ErrorPage error={new Error("x")} reset={reset} />);
  fireEvent.click(screen.getByText("Thử lại"));
  expect(reset).toHaveBeenCalledOnce();
});

it("saves the sample trip as an own trip, after signing in", async () => {
  answers["POST /api/trips"] = [{ status: 201, body: { id: "t5" } }];
  const { rerender } = render(<KeepTrip data={demoTrip} me={null} onProblem={vi.fn()} />);
  fireEvent.click(await screen.findByText("Đăng nhập để lưu"));
  await waitFor(() => expect(me.signIn).toHaveBeenCalled());
  expect(sent).toEqual([]);
  const user = { id: "u", email: "me@x.com", name: "Minh" };
  await waitFor(() => expect(screen.getByRole<HTMLButtonElement>("button").disabled).toBe(false));
  rerender(<KeepTrip data={demoTrip} me={user} onProblem={vi.fn()} />);
  fireEvent.click(screen.getByText("Lưu chuyến này"));
  await waitFor(() => expect(router.push).toHaveBeenCalledWith("/trip/t5"));
  expect(sentTo("POST /api/trips")[0].body).toEqual({ request: demoTrip.request, itinerary: demoTrip.itinerary });
});

it("never offers to fetch from Google on the sample trip", async () => {
  const info = { place: { place_id: "p", address: "Số 4", hours: "" }, details: null, can_load: true };
  answers["GET /api/places/p"] = [{ body: info }];
  render(<PlaceDetails activity={{ id: "a", title: "A", place_id: "p" }} savedOnly />);
  await screen.findByText("Số 4");
  expect(screen.queryByText("Tải ảnh và đánh giá")).toBeNull();
  cleanup();
  render(<PlaceDetails activity={{ id: "a", title: "A", place_id: "p" }} />);
  expect(screen.getByText("Tải ảnh và đánh giá")).toBeTruthy();
});

it("has a sample trip with stops on every day", () => {
  const trip = parseTrip(demoTrip);
  expect(demoTrip.access).toBeUndefined();
  expect(trip.days.map((day) => day.activities.length)).toEqual([7, 7, 7]);
});

it("opens an empty trip to plan by hand", async () => {
  answers["POST /api/trips/empty"] = [{ status: 201, body: { id: "t9" } }];
  home();
  openForm();
  await screen.findByText("Lập lịch");
  fill("Điểm đến", "Singapore");
  fireEvent.click(screen.getByText("Tự xếp lịch"));
  await waitFor(() => expect(router.push).toHaveBeenCalledWith("/trip/t9"));
  expect(sentTo("POST /api/trips/empty")[0].body).toEqual({
    destination: "Singapore",
    num_days: 3,
    start_date: "2027-01-05",
    pace: "balanced",
    transport: null,
    country: "SG",
  });
  expect(sentTo("POST /api/jobs")).toEqual([]);
  // The next trip starts with an empty form.
  expect(sessionStorage.getItem("plan-form")).toBeNull();
});

it("still plans by hand after choosing a city of a big country", async () => {
  answers["POST /api/trips/empty"] = [
    { body: { country: "Nhật Bản", choose: ["Tokyo", "Osaka"] } },
    { status: 201, body: { id: "t9" } },
  ];
  home();
  openForm();
  await screen.findByText("Lập lịch");
  fill("Điểm đến", "Nhật Bản");
  fireEvent.click(screen.getByText("Tự xếp lịch"));
  fireEvent.click(await screen.findByText("Tokyo"));
  await waitFor(() => expect(router.push).toHaveBeenCalledWith("/trip/t9"));
  expect(sentTo("POST /api/jobs")).toEqual([]);
});

it("numbers trips to the same place in the order they were made, and says when", async () => {
  const made = (id: string, destination: string, created_at: string) => summary(id, { destination, created_at });
  const trips = [
    made("new", "phú yên ", "2026-12-23T09:05:00+07:00"),
    made("hue", "Huế", "2026-12-22T10:00:00+07:00"),
    made("old", "Phú Yên", "2026-12-21T08:00:00+07:00"),
    made("mid", "Phú Yên", "2026-12-22T08:00:00+07:00"),
  ];
  answers["GET /api/trips"] = [{ body: { trips } }];
  answers["GET /api/jobs"] = [{ body: { jobs: [] } }];
  render(<MyTrips />);
  await screen.findByText("Huế");
  const names = [...document.querySelectorAll(".trips-list strong")].map((name) => name.textContent);
  expect(names).toEqual(["phú yên (2)", "Huế", "Phú Yên", "Phú Yên (1)"]);
  const time = new Date("2026-12-23T09:05:00+07:00");
  expect(screen.getByText(`Tạo lúc ${String(time.getHours()).padStart(2, "0")}:05 ngày ${time.getDate()}/12/2026`)).toBeTruthy();
  fireEvent.click(screen.getByLabelText(/^Xóa chuyến phú yên \(2\)/));
  expect(screen.getByText("Xóa chuyến phú yên (2)?")).toBeTruthy();
});
