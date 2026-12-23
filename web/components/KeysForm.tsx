"use client";

import { useEffect, useState, type SubmitEvent } from "react";
import { call, forgetPlaces } from "@/lib/api";
import { KEY_NAMES, keyHeaders, makesTripsFree, readKeys, saveKeys, type KeyName, type OwnKeys } from "@/lib/ownKeys";
import { useMe } from "@/lib/supabase/useMe";
import { Check as CheckMark } from "./icons";
import SignInButton from "./SignInButton";

const ABOUT: Record<KeyName, { label: string; use: string; url: string }> = {
  gemini: { label: "Gemini", use: "Lập lịch và trả lời chat.", url: "https://aistudio.google.com/apikey" },
  tavily: { label: "Tavily", use: "Tìm bài viết du lịch khi lập lịch.", url: "https://app.tavily.com" },
  serpapi: {
    label: "SerpAPI (không bắt buộc)",
    use: "Tra địa điểm mới, ảnh và đánh giá trên Google Maps, tìm phòng và vé máy bay.",
    url: "https://serpapi.com/manage-api-key",
  },
};
type Check = "ok" | "wrong" | "unknown";

export default function KeysForm() {
  const me = useMe();
  const [keys, setKeys] = useState<OwnKeys>({});
  const [checks, setChecks] = useState<Partial<Record<KeyName, Check>>>({});
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  // eslint-disable-next-line react-hooks/set-state-in-effect -- the server does not know what this browser keeps
  useEffect(() => setKeys(readKeys()), []);

  const keep = (next: OwnKeys) => {
    if (!saveKeys(next)) return setProblem("Trình duyệt này không cho lưu key.");
    // Whether photos can be loaded depends on the keys.
    forgetPlaces();
    setKeys(next);
  };

  const submit = async (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    const typed: OwnKeys = {};
    for (const name of KEY_NAMES) {
      const value = String(new FormData(form).get(name) ?? "").trim();
      if (value) typed[name] = value;
    }
    setProblem(null);
    if (!Object.keys(typed).length) return setProblem("Bạn chưa nhập key nào.");
    if (Object.values(typed).some((key) => !/^[\w.-]{10,200}$/.test(key))) {
      return setProblem("Key chỉ gồm chữ không dấu, số và các dấu . _ -. Bạn chép lại nhé.");
    }
    setBusy(true);
    const answer = await call<Partial<Record<KeyName, Check>>>("POST", "/api/keys/check", undefined, keyHeaders(typed));
    setBusy(false);
    if (!answer.ok) return setProblem(answer.message);
    setChecks({ ...checks, ...answer.body });
    const good = KEY_NAMES.filter((name) => typed[name] && answer.body[name] !== "wrong");
    keep({ ...readKeys(), ...Object.fromEntries(good.map((name) => [name, typed[name]])) });
    for (const name of good) (form.elements.namedItem(name) as HTMLInputElement).value = "";
  };

  const status = (name: KeyName) => {
    if (checks[name] === "wrong") return "Key này không dùng được, chưa lưu.";
    if (!keys[name]) return "Chưa có key.";
    return checks[name] === "unknown" ? "Đã lưu, nhưng chưa kiểm tra được." : "Đã lưu key.";
  };

  return (
    <main className="mine keys">
      <div className="keys-about">
        <h1>Key riêng</h1>
        <p>
          Có key Gemini thì hỏi trợ lý không giới hạn. Thêm key Tavily thì AI lập lịch cũng không tính vào lượt miễn phí. Khi
          đó app không dùng SerpAPI chung nữa: thiếu key SerpAPI thì lịch chỉ lấy địa điểm app đã lưu, và chưa xem được
          giá phòng, giá vé máy bay ngay trong app.
        </p>
        <p className="place-muted">
          Key chỉ lưu trong trình duyệt này. App dùng key khi bạn lập lịch, chat hoặc tải ảnh địa điểm, không lưu trên máy chủ.
          Đăng xuất thì key cũng bị xóa.
        </p>
        {me === null && (
          <SignInButton>Đăng nhập để dùng key riêng</SignInButton>
        )}
      </div>
      {me && (
        <form className="form" onSubmit={submit} autoComplete="off">
          {KEY_NAMES.map((name) => (
            <div key={name} className="wide key">
              <label>
                {ABOUT[name].label}
                <input
                  type="password"
                  name={name}
                  autoComplete="off"
                  spellCheck={false}
                  placeholder={keys[name] ? "Nhập key mới để thay" : "Dán key vào đây"}
                  aria-describedby={`${name}-about`}
                />
              </label>
              <p id={`${name}-about`} className="place-muted">
                {ABOUT[name].use}{" "}
                <a href={ABOUT[name].url} target="_blank" rel="noreferrer">
                  Lấy key
                </a>
              </p>
              <p className={checks[name] === "wrong" ? "key-state problem" : "key-state"}>
                {keys[name] && checks[name] !== "wrong" && (
                  <span className="plate" aria-hidden="true">
                    <CheckMark />
                  </span>
                )}
                <span role="status">{status(name)}</span>
                {keys[name] && (
                  <button
                    type="button"
                    className="link danger"
                    aria-label={`Xóa key ${ABOUT[name].label}`}
                    onClick={() => {
                      setChecks({ ...checks, [name]: undefined });
                      keep({ ...keys, [name]: undefined });
                    }}
                  >
                    Xóa
                  </button>
                )}
              </p>
            </div>
          ))}
          {problem && (
            <p className="problem wide" role="alert">
              {problem}
            </p>
          )}
          <div className="form-actions wide">
            <button type="submit" className="solid" disabled={busy}>
              {busy ? "Đang kiểm tra…" : "Kiểm tra và lưu"}
            </button>
          </div>
          <p className="wide key-free" role="status">
            {makesTripsFree(keys) && "Lập lịch đang dùng key riêng của bạn."}
          </p>
        </form>
      )}
    </main>
  );
}
