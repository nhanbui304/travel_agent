"use client";

import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState, type SubmitEvent } from "react";
import { startTour } from "@/lib/jobs";
import { signIn, type Me } from "@/lib/supabase/session";
import { keepTour, PICTURE_TYPES } from "@/lib/tourPicture";

type Props = {
  me: Me | null | undefined;
  today: string;
  image: File | null;
  problem: string | null;
  /** What was filled in before signing in. */
  fields: Record<string, string>;
  onImage: (file: File | null) => void;
  onProblem: (problem: string | null) => void;
};

export default function TourForm({ me, today, image, problem, fields, onImage, onProblem }: Props) {
  const router = useRouter();
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);

  const preview = useMemo(() => (image ? URL.createObjectURL?.(image) : undefined), [image]);
  useEffect(() => () => void (preview && URL.revokeObjectURL(preview)), [preview]);

  const submit = async (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    if (!image && !String(form.get("text")).trim()) return onProblem("Hãy chọn ảnh hoặc dán chữ của lịch trình.");
    setBusy(true);
    onProblem(null);
    if (!me) {
      await keepTour(image, Object.fromEntries([...form].map(([name, value]) => [name, String(value)])));
      if (!(await signIn())) onProblem("Chưa mở được trang đăng nhập, thử lại nhé.");
    } else {
      if (image) form.set("image", image);
      const answer = await startTour(form);
      if (answer.ok) return router.push(`/new/${answer.body.id}`);
      onProblem(answer.message);
    }
    setBusy(false);
  };

  return (
    // A new key fills the fields in again once they are known.
    <form key={JSON.stringify(fields)} className="form plan-form tour-form" onSubmit={submit}>
      <div
        className={`drop wide${over ? " is-over" : ""}`}
        onDragEnter={() => setOver(true)}
        onDragOver={() => setOver(true)}
        onDragLeave={() => setOver(false)}
        // The page itself takes the picture.
        onDrop={() => setOver(false)}
      >
        <input
          ref={input}
          type="file"
          hidden
          aria-label="Ảnh lịch trình"
          accept={PICTURE_TYPES.join(",")}
          onChange={(event) => {
            const file = event.target.files?.[0];
            if (file) onImage(file);
            // So that the same picture can be chosen again after it was removed.
            event.target.value = "";
          }}
        />
        {/* eslint-disable-next-line @next/next/no-img-element -- a picture that only this browser has */}
        {preview && <img src={preview} alt="" />}
        <div className="drop-side">
          {image ? (
            <p className="drop-name">{image.name}</p>
          ) : (
            <p>
              <span className="by-mouse">Thả ảnh vào đây hoặc dán bằng Ctrl+V. </span>PNG, JPG hoặc WebP, tối đa 4 MB.
            </p>
          )}
          <button type="button" className="quiet" disabled={busy} onClick={() => input.current?.click()}>
            {image ? "Đổi ảnh" : "Chọn ảnh"}
          </button>
          {image && (
            <button type="button" className="quiet" disabled={busy} onClick={() => onImage(null)}>
              Bỏ ảnh
            </button>
          )}
        </div>
      </div>
      <details className="wide" open={Boolean(fields.text)}>
        <summary>Có chữ thì dán chữ</summary>
        <textarea name="text" rows={4} maxLength={20000} aria-label="Chữ của lịch trình" placeholder="Ngày 1: 08:00 …" defaultValue={fields.text} />
      </details>
      <label>
        Ngày đi
        <input name="start_date" type="date" required defaultValue={fields.start_date ?? today} />
      </label>
      <label>
        Đi bằng
        <select name="transport" defaultValue={fields.transport ?? "motorbike"}>
          <option value="motorbike">Xe máy</option>
          <option value="car">Ô tô</option>
          <option value="transit">Metro, xe buýt + đi bộ</option>
          <option value="taxi">Taxi</option>
          <option value="walk">Đi bộ</option>
        </select>
      </label>
      {problem && (
        <p className="problem wide" role="alert">
          {problem}
        </p>
      )}
      <div className="form-actions wide">
        <button type="submit" className="solid" disabled={busy || me === undefined}>
          {me === null ? "Đăng nhập để dựng lịch" : busy ? "Đang đọc ảnh…" : "Dựng lịch"}
        </button>
        <p className="place-muted" role={busy ? "status" : undefined}>
          {busy && me ? "Có thể mất đến vài phút, giữ trang này mở nhé." : "Đọc ảnh xong là có lịch để sửa."}
        </p>
      </div>
    </form>
  );
}
