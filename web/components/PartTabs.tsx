export type Part = "plan" | "bookings" | "costs" | "packing";

const PARTS: Record<Part, string> = { plan: "Lịch trình", bookings: "Đặt chỗ", costs: "Chi phí", packing: "Đồ mang" };

/** What the side shows. The map stays the same. */
export default function PartTabs({ part, onSelect }: { part: Part; onSelect: (part: Part) => void }) {
  return (
    <nav className="part-tabs" aria-label="Phần của chuyến đi">
      {(Object.keys(PARTS) as Part[]).map((key) => (
        <button key={key} type="button" aria-current={part === key ? "page" : undefined} onClick={() => onSelect(key)}>
          <span>{PARTS[key]}</span>
        </button>
      ))}
    </nav>
  );
}
