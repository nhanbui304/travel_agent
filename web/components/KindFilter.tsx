import { KINDS, type Kind } from "@/lib/spots";
import { Icon } from "./icons";

type Props = {
  kinds: Kind[];
  /** None chosen shows all of the trip. */
  chosen: Kind[];
  onChange: (chosen: Kind[]) => void;
  className: string;
};

/** A small row of icons. Only the chosen ones say in words what they are. */
export default function KindFilter({ kinds, chosen, onChange, className }: Props) {
  return (
    <div className={`kind-filter ${className}`} role="group" aria-label="Chỉ hiện">
      {kinds.map((kind) => {
        const on = chosen.includes(kind);
        return (
          <button
            key={kind}
            type="button"
            aria-pressed={on}
            aria-label={KINDS[kind]}
            title={on ? "Bấm lần nữa để bỏ lọc" : KINDS[kind]}
            onClick={() => onChange(on ? chosen.filter((other) => other !== kind) : [...chosen, kind])}
          >
            <Icon of={kind} />
            {on && <span>{KINDS[kind]}</span>}
          </button>
        );
      })}
    </div>
  );
}
