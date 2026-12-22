"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { readJob, runJob, type Job, type Step } from "@/lib/jobs";
import { signIn } from "@/lib/supabase/session";
import { useMe } from "@/lib/supabase/useMe";
import { forgetForm } from "./PlanForm";

const STEPS: Record<Job["kind"], [Step, string][]> = {
  plan: [
    ["research", "Đọc các bài viết du lịch"],
    ["places", "Tìm địa điểm trên Google Maps"],
    ["plan", "Xếp lịch từng ngày"],
    ["routes", "Tính đường đi"],
  ],
  tour: [["stops", "Tìm các điểm dừng và tính đường đi"]],
};
const RETRY_MS = 4000;
const MAX_LOST = 5;

/** Asks the server for one step after another. Opening the page again carries on where it stopped. */
export default function JobProgress({ id }: { id: string }) {
  const router = useRouter();
  const me = useMe();
  const [job, setJob] = useState<Job | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [round, setRound] = useState(0);

  useEffect(() => {
    if (!me) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    const pause = (ms: number) =>
      new Promise<void>((resolve) => {
        timer = setTimeout(resolve, ms);
      });
    const work = async () => {
      let lost = 0;
      // Shows the name of the trip while the first step runs.
      const first = await readJob(id);
      if (stopped) return;
      if (first.ok) setJob(first.body);
      while (!stopped) {
        const answer = await runJob(id);
        if (stopped) return;
        if (answer.ok) {
          lost = 0;
          setJob(answer.body);
          if (answer.body.step === "done") {
            forgetForm();
            return router.replace(`/trip/${answer.body.trip_id}`);
          }
          if (answer.body.step === "failed") return;
          if (answer.body.busy) await pause(RETRY_MS);
        } else if ((answer.status >= 400 && answer.status < 500) || ++lost >= MAX_LOST) {
          return setProblem(answer.message);
        } else {
          // The step may still be running on the server, or it was cut off and can start again.
          await pause(RETRY_MS);
        }
      }
    };
    work();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [id, me, router, round]);

  if (me === null) {
    return (
      <main className="notice">
        <h1>Đăng nhập để xem tiếp</h1>
        <p>Chỉ người lập lịch này mới mở được trang này.</p>
        <button type="button" className="primary" onClick={() => signIn()}>
          Đăng nhập
        </button>
      </main>
    );
  }
  if (problem || job?.step === "failed") {
    return (
      <main className="notice">
        <h1>Chưa lập được lịch</h1>
        <p role="alert">{problem ?? job?.error}</p>
        {job?.step === "failed" && job.kind === "plan" && <p>Lượt này không bị trừ.</p>}
        {problem && (
          <button
            type="button"
            className="primary"
            onClick={() => {
              setProblem(null);
              setRound(round + 1);
            }}
          >
            Thử lại
          </button>
        )}
        <p>
          <Link href="/">Về trang chủ</Link>
          {", "}
          <Link href="/keys">xem Key riêng</Link>
        </p>
      </main>
    );
  }
  const steps = job && STEPS[job.kind];
  const now = steps && job.step === "done" ? steps.length : (steps?.findIndex(([step]) => step === job?.step) ?? 0);
  return (
    <main className="notice" aria-busy="true">
      <h1>{job ? `Đang lập lịch ${job.destination}` : "Đang lập lịch"}</h1>
      <p>Thường mất 1 đến 2 phút. Lỡ đóng trang thì mở lại từ Chuyến của tôi để làm tiếp.</p>
      {steps && (
        <ol className="steps">
          {steps.map(([step, label], index) => (
            <li key={step} className={index < now ? "is-done" : index === now ? "is-now" : undefined}>
              {label}
              {index < now && <span>Xong</span>}
              {index === now && <span role="status">Đang làm…</span>}
            </li>
          ))}
        </ol>
      )}
    </main>
  );
}
