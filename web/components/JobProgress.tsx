"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { readJob, runJob, type Job, type Step } from "@/lib/jobs";
import { useMe } from "@/lib/supabase/useMe";
import { Check } from "./icons";
import { forgetForm } from "./PlanForm";
import Scene from "./Scene";
import SignInButton from "./SignInButton";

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

  // The map and card stay in place while what they say changes.
  if (me === null) {
    return (
      <Scene title="Đăng nhập để xem tiếp">
        <p>Chỉ người lập lịch này mới mở được trang này.</p>
        <div className="form-actions">
          <SignInButton />
        </div>
      </Scene>
    );
  }
  if (problem || job?.step === "failed") {
    return (
      <Scene title="Chưa lập được lịch" destination={job?.destination}>
        <p className="problem" role="alert">
          {problem ?? job?.error}
        </p>
        {job?.step === "failed" && job.kind === "plan" && <p>Lượt này không bị trừ.</p>}
        <div className="form-actions">
          {problem && (
            <button
              type="button"
              className="solid"
              onClick={() => {
                setProblem(null);
                setRound(round + 1);
              }}
            >
              Thử lại
            </button>
          )}
          <Link href="/" className={problem ? "quiet" : "solid"}>
            Về trang chủ
          </Link>
          <Link href="/keys" className="quiet">
            Xem Key riêng
          </Link>
        </div>
      </Scene>
    );
  }
  const steps = job && STEPS[job.kind];
  const now = steps && job.step === "done" ? steps.length : (steps?.findIndex(([step]) => step === job?.step) ?? 0);
  return (
    <Scene title={job ? `Đang lập lịch ${job.destination}`.trim() : "Đang lập lịch"} destination={job?.destination} busy>
      {steps && (
        <>
          <ol className="steps">
            {steps.map(([step, label], index) => (
              <li key={step} className={index < now ? "is-done" : index === now ? "is-now" : undefined}>
                <span className="plate" aria-hidden="true">
                  {index < now ? <Check /> : index + 1}
                </span>
                <span>{label}</span>
                {index < now && <span className="step-state">Xong</span>}
                {index === now && <span className="step-state">Đang làm…</span>}
              </li>
            ))}
          </ol>
          <p className="sr-only" role="status">
            {steps[now] ? `Đang làm: ${steps[now][1]}` : "Xong, đang mở lịch"}
          </p>
        </>
      )}
      <p>Thường mất 1 đến 2 phút. Lỡ đóng trang thì mở lại từ Chuyến của tôi để làm tiếp.</p>
    </Scene>
  );
}
