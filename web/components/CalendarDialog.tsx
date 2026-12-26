"use client";

import { useEffect, useRef, useState } from "react";
import { addToGoogle, askGoogle, CalendarProblem, mayWrite, type Added } from "@/lib/googleCalendar";
import { downloadCalendar } from "@/lib/plan";
import type { TripData } from "@/lib/trip";

export const calendarProblem = (error: unknown) =>
  error instanceof CalendarProblem ? error.message : "Chưa thêm được vào Google Lịch, thử lại nhé.";

export const addedText = ({ again, name, count }: Added) =>
  `${again ? "Đã cập nhật" : "Đã tạo"} nhóm lịch “${name}” với ${count} mục. Đổi lịch trình thì bấm Lưu lịch lần nữa để cập nhật.`;

/** Puts the trip into Google Calendar, or hands out the file for any other calendar. */
export default function CalendarDialog({ data, email, onClose }: { data: TripData; email?: string; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [busy, setBusy] = useState(false);
  const [added, setAdded] = useState<Added | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => dialog.current?.showModal(), []);

  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    setProblem(null);
    try {
      await work();
    } catch (error) {
      setProblem(calendarProblem(error));
    }
    setBusy(false);
  };

  return (
    <dialog ref={dialog} className="share" aria-labelledby="calendar-title" onClose={onClose}>
      <h2 id="calendar-title">Đưa chuyến vào lịch</h2>
      {added ? (
        <p role="status">{addedText(added)}</p>
      ) : (
        <p>
          App tạo một nhóm lịch riêng cho chuyến này trong Google Lịch, không xem được các lịch khác của bạn. Google sẽ hỏi bạn
          cho phép, xong thì tự quay về đây.{" "}
          <a href="/privacy" target="_blank" className="text-link">
            Quyền riêng tư
          </a>
        </p>
      )}
      {problem && (
        <p className="share-problem" role="alert">
          {problem}
        </p>
      )}
      <div className="form-actions">
        {added ? (
          <a className="solid" href={added.link} target="_blank" rel="noreferrer">
            Mở Google Lịch
          </a>
        ) : (
          <>
            <button
              type="button"
              className="solid"
              disabled={busy}
              onClick={() =>
                run(async () => {
                  if (mayWrite()) setAdded(await addToGoogle(data));
                  else askGoogle(data, location.pathname, email);
                })
              }
            >
              {busy ? "Đang thêm…" : "Thêm vào Google Lịch"}
            </button>
            <button
              type="button"
              className="quiet"
              title="File .ics, mở được bằng Apple Calendar và Outlook"
              disabled={busy}
              onClick={() =>
                run(async () => {
                  if (!(await downloadCalendar(data))) throw new CalendarProblem("Chưa tải được file lịch, thử lại nhé.");
                })
              }
            >
              Tải file cho lịch khác
            </button>
          </>
        )}
        <button type="button" className="quiet" onClick={() => dialog.current?.close()}>
          Đóng
        </button>
      </div>
    </dialog>
  );
}
