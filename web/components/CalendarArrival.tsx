"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { addToGoogle, arrive, askGoogle, mayWrite, type Added, type Arrival } from "@/lib/googleCalendar";
import { addedText, calendarProblem } from "./CalendarDialog";
import Scene from "./Scene";

/** Google sends the person back here: the trip that was waiting goes into the calendar. */
export default function CalendarArrival() {
  const [arrival, setArrival] = useState<Arrival | null | undefined>(undefined);
  const [added, setAdded] = useState<Added | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const started = useRef(false);

  const add = useCallback(async ({ trip, back }: Arrival) => {
    setProblem(null);
    try {
      if (mayWrite()) setAdded(await addToGoogle(trip));
      else askGoogle(trip, back);
    } catch (error) {
      setProblem(calendarProblem(error));
    }
  }, []);

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    const answer = arrive();
    setArrival(answer);
    // eslint-disable-next-line react-hooks/set-state-in-effect -- only the browser knows what Google answered
    if (answer?.problem) setProblem(answer.problem);
    else if (answer) add(answer);
  }, [add]);

  const title = added ? "Đã vào Google Lịch" : problem ? "Chưa thêm được" : arrival === null ? "Chưa có chuyến nào chờ" : "Đang thêm vào lịch";
  return (
    <Scene title={title}>
      {added ? (
        <p role="status">{addedText(added)}</p>
      ) : problem ? (
        <p role="alert">{problem}</p>
      ) : (
        <p>{arrival === null ? "Mở chuyến rồi bấm Lưu lịch nhé." : "Chờ chút, đừng đóng trang này."}</p>
      )}
      <div className="form-actions">
        {added && (
          <a className="solid" href={added.link} target="_blank" rel="noreferrer">
            Mở Google Lịch
          </a>
        )}
        {problem && arrival && (
          <button type="button" className="solid" onClick={() => add(arrival)}>
            Thử lại
          </button>
        )}
        {(added || problem || arrival === null) && (
          <Link href={arrival?.back ?? "/trips"} className="quiet">
            {arrival ? "Về chuyến đi" : "Chuyến của tôi"}
          </Link>
        )}
      </div>
    </Scene>
  );
}
