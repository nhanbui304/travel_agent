import { useSyncExternalStore } from "react";

const listen = (changed: () => void) => {
  window.addEventListener("resize", changed);
  return () => window.removeEventListener("resize", changed);
};

/** Room for the plan, the map and the list of other places next to each other. */
export const useRoomy = () => useSyncExternalStore(listen, () => window.innerWidth >= 1200, () => false);
