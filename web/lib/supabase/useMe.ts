import { useEffect, useState } from "react";
import { currentUser, type Me } from "./session";

/** undefined: not known yet; null: signed out. */
export function useMe(): Me | null | undefined {
  const [me, setMe] = useState<Me | null | undefined>(undefined);
  useEffect(() => {
    currentUser().then(setMe, () => setMe(null));
  }, []);
  return me;
}
