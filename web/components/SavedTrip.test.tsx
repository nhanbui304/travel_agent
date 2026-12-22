import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { TripData } from "@/lib/trip";
import TripEditor from "./TripEditor";
import TripView from "./TripView";

const push = vi.hoisted(() => vi.fn());
const live = vi.hoisted(() => ({ news: (() => {}) as (version: number | null) => void, others: [] as object[] }));
const me = vi.hoisted(() => ({ user: null as object | null, signIn: vi.fn(async () => true) }));
vi.mock("./TripMap", () => ({ default: () => null }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
vi.mock("@/lib/useTripLive", () => ({
  useTripLive: (_id: string, enabled: boolean, onNews: typeof live.news) => {
    if (enabled) live.news = onNews;
    return live.others;
  },
}));
vi.mock("@/lib/supabase/session", () => ({
  authHeaders: async () => ({ Authorization: "Bearer t" }),
  currentUser: async () => me.user,
  signIn: me.signIn,
}));

type Role = "owner" | "edit" | "view";
const trip = (version: number, stops: string[], role: Role = "owner", signIn = false): TripData => ({
  id: "t1",
  version,
  access: { role, sign_in_to_edit: signIn },
  request: { destination: "Vũng Tàu" },
  itinerary: { days: [{ day_number: 1, activities: stops.map((id) => ({ id, title: `Điểm ${id}` })) }] },
});

// "METHOD path" -> answers, the last one is kept.
let answers: Record<string, { status?: number; body: object }[]>;
let sent: { call: string; body: Record<string, unknown> | undefined; auth: string | null }[];
const sentTo = (call: string) => sent.filter((request) => request.call === call);

beforeEach(() => {
  answers = {};
  sent = [];
  live.others = [];
  me.user = { id: "u1", email: "me@x.com", name: "Minh" };
  push.mockClear();
  me.signIn.mockClear();
  localStorage.clear();
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const call = `${init?.method ?? "GET"} ${url.replace("/api/trips/t1", "")}`;
      sent.push({
        call,
        body: init?.body ? JSON.parse(String(init.body)) : undefined,
        auth: new Headers(init?.headers).get("Authorization"),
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

const saved = (data: TripData) => ({ body: { itinerary: data.itinerary, version: data.version, advice: null } });
const removeStop = (id: string) => {
  fireEvent.click(screen.getByText(`Điểm ${id}`));
  fireEvent.click(screen.getByText("Bỏ khỏi lịch"));
};

it("saves an edit to the server and undoes it there", async () => {
  answers["POST /edit"] = [saved(trip(5, ["b"]))];
  answers["POST /undo"] = [saved(trip(6, ["a", "b"]))];
  localStorage.setItem("trip-draft:t1", JSON.stringify(trip(1, ["old"])));
  render(<TripEditor original={trip(4, ["a", "b"])} />);
  removeStop("a");
  expect(screen.getByText("Đang lưu…")).toBeTruthy();
  await screen.findByText("Đã bỏ Điểm a");
  expect(screen.getByText("Đã lưu")).toBeTruthy();
  expect(sentTo("POST /edit")[0]).toMatchObject({ auth: "Bearer t", body: { version: 4, op: { type: "remove", id: "a" } } });
  fireEvent.click(screen.getAllByText("Hoàn tác")[0]);
  await screen.findByText("Điểm a");
  expect(sentTo("POST /undo")[0].body).toEqual({ version: 5, to: 4 });
  await waitFor(() => expect(screen.queryByText("Hoàn tác")).toBeNull());
});

it("undoes only its own change when the edit landed on a newer version", async () => {
  answers["POST /edit"] = [saved(trip(5, ["b"])), saved(trip(8, ["x"]))];
  answers["POST /undo"] = [saved(trip(9, ["b", "x"]))];
  render(<TripEditor original={trip(4, ["a", "b"])} />);
  removeStop("a");
  await screen.findByText("Đã bỏ Điểm a");
  removeStop("b");
  await screen.findByText("Điểm x");
  fireEvent.click(screen.getAllByText("Hoàn tác")[0]);
  await screen.findByText("Điểm b");
  expect(sentTo("POST /undo")[0].body).toEqual({ version: 8, to: 7 });
  await waitFor(() => expect(screen.queryByText("Hoàn tác")).toBeNull());
});

it("shows someone else's change and drops undo", async () => {
  answers["POST /edit"] = [saved(trip(5, ["b"]))];
  answers["GET "] = [{ body: trip(6, ["b", "c"]) }];
  render(<TripEditor original={trip(4, ["a", "b"])} />);
  removeStop("a");
  await screen.findByText("Đã bỏ Điểm a");
  await act(async () => live.news(5)); // its own save
  expect(sentTo("GET ")).toHaveLength(0);
  await act(async () => live.news(6));
  await screen.findByText("Điểm c");
  expect(screen.getByText("Vừa cập nhật thay đổi của người khác.")).toBeTruthy();
  expect(screen.queryByText("Hoàn tác")).toBeNull();
});

it("loads a change that arrived while it was saving", async () => {
  answers["POST /edit"] = [saved(trip(5, ["b"]))];
  answers["GET "] = [{ body: trip(6, ["b", "c"]) }];
  render(<TripEditor original={trip(4, ["a", "b"])} />);
  removeStop("a");
  await act(async () => live.news(6));
  await screen.findByText("Điểm c");
});

it("says why an edit was refused and loads the newest trip", async () => {
  answers["POST /edit"] = [{ status: 409, body: { detail: "Điểm này không còn trong lịch." } }];
  answers["GET "] = [{ body: trip(6, ["b"]) }];
  render(<TripEditor original={trip(4, ["a", "b"])} />);
  removeStop("a");
  expect((await screen.findByRole("alert")).textContent).toContain("không còn trong lịch");
  await waitFor(() => expect(screen.queryByText("Điểm a")).toBeNull());
});

it("keeps a form open during someone else's change and sends only what was typed", async () => {
  const theirs = trip(5, ["a"]);
  theirs.itinerary.days![0].activities![0].title = "Tên mới";
  answers["GET "] = [{ body: theirs }];
  answers["POST /edit"] = [saved(theirs)];
  render(<TripEditor original={trip(4, ["a"])} />);
  fireEvent.click(screen.getByText("Điểm a"));
  fireEvent.click(screen.getByText("Sửa"));
  fireEvent.change(screen.getByLabelText("Ghi chú"), { target: { value: "Mang áo" } });
  await act(async () => live.news(5));
  await screen.findByText("Tên mới");
  fireEvent.click(screen.getByText("Lưu"));
  await waitFor(() => expect(sentTo("POST /edit")).toHaveLength(1));
  expect(sentTo("POST /edit")[0].body!.op).toEqual({ type: "update", id: "a", note: "Mang áo" });
});

it("turns view-only when the right to edit is taken away", async () => {
  answers["GET "] = [{ body: trip(4, ["a"], "view") }];
  render(<TripEditor original={trip(4, ["a"], "edit")} />);
  expect(screen.getByText("Thêm điểm")).toBeTruthy();
  expect(screen.queryByText("Chia sẻ")).toBeNull();
  await act(async () => live.news(null));
  await screen.findByText("Tạo bản sao để sửa");
  expect(screen.queryByText("Thêm điểm")).toBeNull();
});

it("closes the trip when it is no longer shared", async () => {
  answers["GET "] = [{ body: trip(4, ["a"], "view") }, { status: 403, body: {} }];
  render(<TripView id="t1" />);
  await screen.findByText("Điểm a");
  await act(async () => live.news(null));
  await screen.findByText("Chuyến này chỉ dành cho người được mời");
  expect(await screen.findByText(/me@x\.com/)).toBeTruthy();
  expect(screen.queryByText("Điểm a")).toBeNull();
});

it("lets a viewer look and make a copy, but not change anything", async () => {
  answers["POST /copy"] = [{ status: 201, body: { id: "t2" } }];
  render(<TripEditor original={trip(1, ["a"], "view")} />);
  fireEvent.click(screen.getByText("Điểm a"));
  for (const name of ["Thêm điểm", "Sửa", "Bỏ khỏi lịch", "Chia sẻ"]) expect(screen.queryByText(name)).toBeNull();
  expect(screen.queryByLabelText("Kéo để dời Điểm a")).toBeNull();
  fireEvent.click(await screen.findByText("Tạo bản sao để sửa"));
  await waitFor(() => expect(push).toHaveBeenCalledWith("/trip/t2"));
});

it.each([
  [false, "Đăng nhập để tạo bản sao"],
  [true, "Đăng nhập để sửa"],
])("asks a visitor to sign in (link allows editing: %s)", async (canEdit, label) => {
  me.user = null;
  render(<TripEditor original={trip(1, ["a"], "view", canEdit)} />);
  fireEvent.click(await screen.findByText(label));
  await waitFor(() => expect(me.signIn).toHaveBeenCalled());
  expect(sentTo("POST /copy")).toHaveLength(0);
});

it("shows who else is looking", () => {
  live.others = [{ id: "u2", name: "lan" }];
  render(<TripEditor original={trip(1, ["a"])} />);
  expect(screen.getByTitle("lan").textContent).toContain("L");
});

it("invites, changes and removes people, and changes link access", async () => {
  const lan = { email: "lan@x.com", role: "view" };
  const body = (link_access: string, ...members: object[]) => ({ body: { link_access, members } });
  answers["GET /sharing"] = [body("view")];
  answers["PUT /sharing"] = [
    body("view", lan),
    body("view", { ...lan, role: "edit" }),
    body("none", { ...lan, role: "edit" }),
    body("none"),
  ];
  render(<TripEditor original={trip(1, ["a"])} />);
  fireEvent.click(screen.getByText("Chia sẻ"));
  fireEvent.change(await screen.findByLabelText("Mời bằng email Google"), { target: { value: "Lan@x.com" } });
  fireEvent.click(screen.getByText("Mời"));
  fireEvent.change(await screen.findByLabelText("Quyền của lan@x.com"), { target: { value: "edit" } });
  await waitFor(() => expect((screen.getByLabelText("Quyền của lan@x.com") as HTMLSelectElement).value).toBe("edit"));
  await waitFor(() => expect((screen.getByLabelText("Quyền chung") as HTMLSelectElement).disabled).toBe(false));
  fireEvent.change(screen.getByLabelText("Quyền chung"), { target: { value: "none" } });
  await waitFor(() => expect((screen.getByLabelText("Quyền chung") as HTMLSelectElement).value).toBe("none"));
  fireEvent.click(screen.getByLabelText("Bỏ quyền của lan@x.com"));
  await waitFor(() => expect(screen.queryByText("lan@x.com")).toBeNull());
  expect(sentTo("PUT /sharing").map((request) => request.body)).toEqual([
    { link_access: "view", members: [lan] },
    { link_access: "view", members: [{ ...lan, role: "edit" }] },
    { link_access: "none", members: [{ ...lan, role: "edit" }] },
    { link_access: "none", members: [] },
  ]);
});
