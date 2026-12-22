import { useEffect, useRef } from "react";

/** Brings what was found up to the top of the list, because the form fills most of it. Goes on what comes before it. */
export function useResultsInView<T extends HTMLElement>(found: object | null) {
  const start = useRef<T>(null);
  useEffect(() => {
    const box = start.current?.closest(".trip-list");
    if (!found || !start.current || !box?.scrollTo) return;
    // Not scrollIntoView, which would also move the page around the list.
    const top = box.scrollTop + start.current.getBoundingClientRect().top - box.getBoundingClientRect().top;
    box.scrollTo({ top, behavior: "smooth" });
  }, [found]);
  return start;
}
