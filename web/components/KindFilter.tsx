import { KINDS, type Kind } from "@/lib/spots";
import { Icon } from "./icons";

type Props = {
  /** Those there are here. With one there is nothing to choose. */
  kinds: Kind[];
  /** None chosen shows all of them. */
  chosen: Kind[];
  onChange: (chosen: Kind[]) => void;
  className: string;
};

export default function KindFilter({ kinds, chosen, onChange, className }: Props) {
  if (kinds.length < 2) return null;
  return (
    <div className={`kind-filter ${className}`} role="group" aria-label="Chỉ hiện">
      {kinds.map((kind) => {
        const on = chosen.includes(kind);
        return (
          <button
            key={kind}
            type="button"
            aria-pressed={on}
            title={on ? "Bấm lần nữa để bỏ lọc" : `Chỉ hiện ${KINDS[kind].toLowerCase()}`}
            onClick={() => onChange(on ? chosen.filter((other) => other !== kind) : [...chosen, kind])}
          >
            <Icon of={kind} />
            <span>{KINDS[kind]}</span>
          </button>
        );
      })}
    </div>
  );
}
