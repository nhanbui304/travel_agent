import type { RealtimeChannel } from "@supabase/supabase-js";
import { useEffect, useEffectEvent, useState } from "react";
import { browserSupabase } from "./supabase/client";
import { currentUser } from "./supabase/session";

export type Viewer = { id: string; name: string };

const CHECK_EVERY_MS = 15_000;

/**
 * Tells when the trip changed elsewhere and who else has it open. `onNews` gets the new version,
 * or null when the page should look for itself. The content is always loaded through the API.
 */
export function useTripLive(id: string, enabled: boolean, onNews: (version: number | null) => void): Viewer[] {
  const [others, setOthers] = useState<Viewer[]>([]);
  const news = useEffectEvent(onNews);

  useEffect(() => {
    if (!enabled) return;
    const supabase = browserSupabase();
    let channel: RealtimeChannel | undefined;
    let stopped = false;
    let live = false;
    const look = () => {
      if (document.visibilityState === "visible") news(null);
    };
    // Without a live connection the page checks on its own.
    const timer = setInterval(() => {
      if (!live) look();
    }, CHECK_EVERY_MS);
    document.addEventListener("visibilitychange", look);

    const join = async () => {
      if (!supabase) return;
      const me = await currentUser();
      await supabase.realtime.setAuth();
      if (stopped) return;
      const joined = supabase.channel(`trip:${id}`, { config: { private: true } });
      channel = joined;
      joined
        .on("broadcast", { event: "changed" }, ({ payload }) => {
          news(payload?.access || typeof payload?.version !== "number" ? null : payload.version);
        })
        .on("presence", { event: "sync" }, () => {
          const seen = new Map<string, Viewer>();
          for (const viewer of Object.values(joined.presenceState<Viewer>()).flat()) {
            if (viewer.id && viewer.id !== me?.id) {
              seen.set(viewer.id, { id: viewer.id, name: String(viewer.name || "Khách").slice(0, 60) });
            }
          }
          setOthers([...seen.values()]);
        })
        .subscribe((status) => {
          live = status === "SUBSCRIBED";
          if (!live) return;
          look(); // Something may have changed before the connection was ready.
          if (me) joined.track({ id: me.id, name: me.name });
        });
    };
    join().catch(() => {});

    return () => {
      stopped = true;
      clearInterval(timer);
      document.removeEventListener("visibilitychange", look);
      if (channel) supabase?.removeChannel(channel);
    };
  }, [id, enabled]);

  return others;
}
