"use client";

import { useEffect, useRef, useState } from "react";
import { readSharing, saveSharing, type LinkAccess, type Member, type Sharing } from "@/lib/sharing";

const LINK_ACCESS: Record<LinkAccess, string> = {
  none: "Hạn chế, chỉ người được mời",
  view: "Ai có link đều xem được",
  edit: "Ai có link đều chỉnh sửa được",
};

function RoleSelect({ label, value, onChange, disabled }: {
  label: string;
  value: Member["role"];
  onChange: (role: Member["role"]) => void;
  disabled?: boolean;
}) {
  return (
    <select
      aria-label={label}
      value={value}
      disabled={disabled}
      onChange={(event) => onChange(event.target.value as Member["role"])}
    >
      <option value="view">Xem</option>
      <option value="edit">Chỉnh sửa</option>
    </select>
  );
}

export default function ShareDialog({ id, onClose }: { id: string; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [sharing, setSharing] = useState<Sharing | null>(null);
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Member["role"]>("view");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [told, setTold] = useState<string | null>(null);

  useEffect(() => {
    dialog.current?.showModal();
    readSharing(id).then((answer) => (answer.ok ? setSharing(answer.body) : setProblem(answer.message)));
  }, [id]);

  const save = async (next: Sharing): Promise<Sharing | null> => {
    setBusy(true);
    setProblem(null);
    setTold(null);
    const answer = await saveSharing(id, next);
    setBusy(false);
    if (answer.ok) setSharing(answer.body);
    else setProblem(answer.message);
    return answer.ok ? answer.body : null;
  };

  const copyLink = async () => {
    try {
      await navigator.clipboard.writeText(`${window.location.origin}/trip/${id}`);
      setCopied(true);
    } catch {
      setProblem("Trình duyệt không cho sao chép, bạn chép link trên thanh địa chỉ nhé.");
    }
  };

  return (
    <dialog ref={dialog} className="share" aria-labelledby="share-title" onClose={onClose}>
      <h2 id="share-title">Chia sẻ chuyến đi</h2>
      {!sharing && !problem && <p role="status">Đang tải…</p>}
      {sharing && (
        <>
          <form
            className="share-invite"
            onSubmit={async (event) => {
              event.preventDefault();
              const invited = email.trim().toLowerCase();
              const members = sharing.members.filter((member) => member.email !== invited);
              const saved = await save({ ...sharing, members: [...members, { email: invited, role }] });
              if (!saved) return;
              setEmail("");
              if (!saved.mailed) return;
              setTold(
                saved.mailed.includes(invited)
                  ? `Đã gửi thư mời tới ${invited}. Nếu họ không thấy, nhắc họ xem mục Spam.`
                  : `Đã mời ${invited}, nhưng chưa gửi được thư. Bạn sao chép link gửi cho họ nhé.`,
              );
            }}
          >
            <label>
              Mời bằng email Google
              <input
                type="email"
                required
                maxLength={254}
                autoComplete="off"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
              />
            </label>
            <RoleSelect label="Quyền của người được mời" value={role} onChange={setRole} />
            <button type="submit" className="solid" disabled={busy}>
              Mời
            </button>
          </form>
          {told && (
            <p className="share-hint" role="status">
              {told}
            </p>
          )}
          <p className="share-hint">
            {sharing.sends_mail ? "Người được mời nhận thư có link và email của bạn." : "App không gửi thư. Mời xong, bạn gửi link cho họ nhé."} Người chỉnh
            sửa thấy cả mã đặt chỗ và giá.
          </p>
          {sharing.members.length > 0 && (
            <ul className="share-members">
              {sharing.members.map((member) => (
                <li key={member.email}>
                  <span>{member.email}</span>
                  <RoleSelect
                    label={`Quyền của ${member.email}`}
                    value={member.role}
                    disabled={busy}
                    onChange={(next) =>
                      save({
                        ...sharing,
                        members: sharing.members.map((other) =>
                          other.email === member.email ? { ...other, role: next } : other,
                        ),
                      })
                    }
                  />
                  <button
                    type="button"
                    className="quiet danger"
                    aria-label={`Bỏ quyền của ${member.email}`}
                    disabled={busy}
                    onClick={() =>
                      save({ ...sharing, members: sharing.members.filter((other) => other.email !== member.email) })
                    }
                  >
                    Bỏ
                  </button>
                </li>
              ))}
            </ul>
          )}
          <label className="share-link">
            Quyền chung
            <select
              value={sharing.link_access}
              disabled={busy}
              onChange={(event) => save({ ...sharing, link_access: event.target.value as LinkAccess })}
            >
              {Object.entries(LINK_ACCESS).map(([value, text]) => (
                <option key={value} value={value}>
                  {text}
                </option>
              ))}
            </select>
          </label>
          <p className="share-hint">Muốn chỉnh sửa thì luôn phải đăng nhập Google.</p>
        </>
      )}
      {problem && (
        <p className="share-problem" role="alert">
          {problem}
        </p>
      )}
      <div className="form-actions">
        <button type="button" className="quiet" onClick={copyLink}>
          {copied ? "Đã sao chép link" : "Sao chép link"}
        </button>
        <button type="button" className="quiet" onClick={() => dialog.current?.close()}>
          Xong
        </button>
      </div>
    </dialog>
  );
}
