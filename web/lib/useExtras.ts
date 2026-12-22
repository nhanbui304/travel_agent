import { useCallback, useEffect, useRef, useState } from "react";
import type { Answer } from "./api";
import { addExtras, changeExtra, deleteExtra, readExtras, savePeople, type Draft, type Extra } from "./extras";

/** Null when it went well, otherwise what to tell the person. */
type Outcome = Promise<string | null>;

/** Bookings, other costs and packing list of a saved trip, for someone who may edit it. */
export function useExtras(tripId: string, enabled: boolean) {
  const [items, setItems] = useState<Extra[]>([]);
  const [people, setPeople] = useState(2);
  const [status, setStatus] = useState<"loading" | "ready" | "failed">("loading");
  // Goes up with every change made here, so a list loaded before it cannot undo it on the screen.
  const changes = useRef(0);

  const load = useCallback(async () => {
    const started = changes.current;
    const answer = await readExtras(tripId);
    if (started !== changes.current) return;
    if (!answer.ok) return setStatus((known) => (known === "ready" ? known : "failed"));
    setItems(answer.body.items);
    setPeople(answer.body.people);
    setStatus("ready");
  }, [tripId]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- only after the server has answered
    if (enabled) load();
  }, [enabled, load]);

  const settle = async <T>(work: Promise<Answer<T>>, show: (body: T) => void): Outcome => {
    changes.current++;
    const answer = await work;
    changes.current++;
    if (!answer.ok) {
      load();
      return answer.message;
    }
    show(answer.body);
    return null;
  };

  return {
    items,
    people,
    status,
    load,
    add: (drafts: Draft[]) => settle(addExtras(tripId, drafts), ({ items: made }) => setItems((all) => [...all, ...made])),
    /** Shown at once. When it fails the list is loaded again, and put back by hand in case that fails too. */
    change: (item: Extra) => {
      const before = items.find((old) => old.id === item.id);
      const swap = (was: Extra, now: Extra) => setItems((all) => all.map((old) => (old === was ? now : old)));
      if (before) swap(before, item);
      // Changed again meanwhile, the newer one stays.
      return settle(changeExtra(tripId, item), (saved) => swap(item, saved)).then((problem) => {
        if (problem && before) swap(item, before);
        return problem;
      });
    },
    remove: (id: string) => settle(deleteExtra(tripId, id), () => setItems((all) => all.filter((item) => item.id !== id))),
    changePeople: (wanted: number) => {
      const before = people;
      setPeople(wanted);
      return settle(savePeople(tripId, wanted), ({ people: saved }) => setPeople(saved)).then((problem) => {
        if (problem) setPeople(before);
        return problem;
      });
    },
  };
}

export type Extras = ReturnType<typeof useExtras>;
