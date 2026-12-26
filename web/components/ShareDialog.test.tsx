import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { readSharing, saveSharing } from "@/lib/sharing";
import ShareDialog from "./ShareDialog";

vi.mock("@/lib/sharing", () => ({ readSharing: vi.fn(), saveSharing: vi.fn() }));

beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

const start = { link_access: "view" as const, members: [] };
async function invite(sends_mail: boolean, mailed?: string[]) {
  vi.mocked(readSharing).mockResolvedValue({ ok: true, body: { ...start, sends_mail } } as never);
  vi.mocked(saveSharing).mockResolvedValue({ ok: true, body: { ...start, members: [{ email: "ban@x.com", role: "view" }], sends_mail, mailed } } as never);
  render(<ShareDialog id="t" onClose={() => {}} />);
  fireEvent.change(await screen.findByLabelText("Mời bằng email Google"), { target: { value: " Ban@x.com" } });
  fireEvent.click(screen.getByRole("button", { name: "Mời" }));
  await screen.findByText("ban@x.com");
}

it("says that the mail went out", async () => {
  await invite(true, ["ban@x.com"]);
  expect(screen.getByText(/Đã gửi thư mời tới ban@x.com/)).toBeTruthy();
  expect(screen.queryByText(/App không gửi thư/)).toBeNull();
});

it("asks to send the link when no mail went out", async () => {
  await invite(true, []);
  expect(screen.getByText(/chưa gửi được thư/)).toBeTruthy();
});

it("promises no mail while the app cannot send any", async () => {
  await invite(false);
  expect(screen.getByText(/App không gửi thư/)).toBeTruthy();
  expect(screen.queryByText(/Đã gửi thư/)).toBeNull();
});
