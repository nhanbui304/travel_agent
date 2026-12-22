"use client";

import { useRouter } from "next/navigation";
import { useRef, useState, type SubmitEvent } from "react";
import { startTour } from "@/lib/jobs";
import { signIn, type Me } from "@/lib/supabase/session";

const MAX_BYTES = 4 * 1024 * 1024;
const TYPES = ["image/png", "image/jpeg", "image/webp"];

export default function TourForm({ me, today }: { me: Me | null | undefined; today: string }) {
  const router = useRouter();
  const input = useRef<HTMLInputElement>(null);
  const [image, setImage] = useState<File | null>(null);
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const choose = (file: File | undefined) => {
    setOver(false);
    if (!file) return;
    if (!TYPES.includes(file.type)) return setProblem("Chỉ nhận ảnh png, jpg hoặc webp.");
    if (file.size > MAX_BYTES) return setProblem("Ảnh lớn hơn 4 MB. Bạn thu nhỏ hoặc chụp màn hình lại nhé.");
    setProblem(null);
    setImage(file);
  };

  const submit = async (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    if (!image && !String(form.get("text")).trim()) return setProblem("Hãy chọn ảnh hoặc dán chữ của lịch tour.");
    if (image) form.set("image", image);
    setBusy(true);
    setProblem(null);
    const answer = await startTour(form);
    if (answer.ok) return router.push(`/new/${answer.body.id}`);
    setProblem(answer.message);
    setBusy(false);
  };

  return (
    <section className="tour" aria-labelledby="tour-title">
      <div>
        <h2 id="tour-title">Đã có lịch từ công ty tour?</h2>
        <p>
          Gửi ảnh (png, jpg, webp, tối đa 4 MB) hoặc dán chữ, app sẽ dựng thành lịch có bản đồ để bạn sửa.
        </p>
      </div>
      {me === null && (
        <button
          type="button"
          className="quiet"
          onClick={async () => {
            if (!(await signIn())) setProblem("Chưa mở được trang đăng nhập, thử lại nhé.");
          }}
        >
          Đăng nhập để gửi lịch tour
        </button>
      )}
      {me && (
        <form className="form" onSubmit={submit}>
          <div
            className={`drop wide${over ? " is-over" : ""}`}
            onDragOver={(event) => {
              event.preventDefault();
              setOver(true);
            }}
            onDragLeave={() => setOver(false)}
            onDrop={(event) => {
              event.preventDefault();
              if (!busy) choose(event.dataTransfer.files[0]);
            }}
          >
            <input
              ref={input}
              type="file"
              hidden
              aria-label="Ảnh lịch tour"
              accept={TYPES.join(",")}
              onChange={(event) => {
                choose(event.target.files?.[0]);
                // So that the same picture can be chosen again after it was removed.
                event.target.value = "";
              }}
            />
            {image ? <p className="drop-name">{image.name}</p> : <p>Thả ảnh vào đây</p>}
            <button type="button" className="quiet" disabled={busy} onClick={() => input.current?.click()}>
              {image ? "Đổi ảnh" : "Chọn ảnh"}
            </button>
            {image && (
              <button type="button" className="quiet" disabled={busy} onClick={() => setImage(null)}>
                Bỏ ảnh
              </button>
            )}
          </div>
          <label className="wide">
            Hoặc dán chữ của lịch tour
            <textarea name="text" rows={5} maxLength={20000} placeholder="Ngày 1: 08:00 …" />
          </label>
          <label>
            Ngày đi
            <input name="start_date" type="date" required defaultValue={today} />
          </label>
          <div className="form-actions wide">
            <button type="submit" className="solid" disabled={busy}>
              {busy ? "Đang đọc lịch tour…" : "Dựng lịch"}
            </button>
            {busy && (
              <p className="place-muted" role="status">
                Có thể mất đến vài phút, giữ trang này mở nhé.
              </p>
            )}
          </div>
        </form>
      )}
      {problem && (
        <p className="problem" role="alert">
          {problem}
        </p>
      )}
    </section>
  );
}
