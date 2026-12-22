import type { Advice } from "@/lib/edit";

const VERDICTS = { good: "Nên", ok: "Được", bad: "Không nên" };

type Props = {
  label: string;
  advice: Advice | null;
  busy: boolean;
  onUndo: () => void;
  onApply: () => void;
  /** Missing where the assistant cannot be used. */
  onAsk?: () => void;
  onClose: () => void;
};

export default function AdviceCard({ label, advice, busy, onUndo, onApply, onAsk, onClose }: Props) {
  return (
    <section className={`advice ${advice ? `is-${advice.verdict}` : ""}`} role="status">
      <p className="advice-head">
        {advice && <strong className="verdict">{VERDICTS[advice.verdict]}</strong>}
        <span>{label}</span>
      </p>
      {advice && (
        <ul>
          {advice.reasons.map((reason) => (
            <li key={reason}>{reason}</li>
          ))}
        </ul>
      )}
      {advice?.suggestion && <p className="advice-tip">{advice.suggestion.text}</p>}
      <div className="form-actions">
        {advice?.suggestion && (
          <button type="button" className="solid" disabled={busy} onClick={onApply}>
            Đặt theo gợi ý
          </button>
        )}
        <button type="button" className="quiet" disabled={busy} onClick={onUndo}>
          Hoàn tác
        </button>
        {onAsk && (
          <button type="button" className="quiet" onClick={onAsk}>
            Hỏi trợ lý
          </button>
        )}
        <button type="button" className="quiet" onClick={onClose}>
          Đóng
        </button>
      </div>
    </section>
  );
}
