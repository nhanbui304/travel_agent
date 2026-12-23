import { useEffect, useRef } from "react";

/** Brings the card of the stay pointed at on the map into sight. */
export function useHotCard(hot: string | null) {
  const list = useRef<HTMLUListElement>(null);
  useEffect(() => {
    const card = [...(list.current?.children ?? [])].find((other) => (other as HTMLElement).dataset.stay === hot);
    if (card && !card.matches(":hover, :focus-within")) card.scrollIntoView?.({ block: "nearest", behavior: "smooth" });
  }, [hot]);
  return list;
}
