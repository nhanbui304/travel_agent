"use client";

import "@/app/favourites.css";
import { useState } from "react";
import { toggleFavourite, useFavourites } from "@/lib/favourites";
import { signIn } from "@/lib/supabase/session";
import type { PlaceOption } from "@/lib/trip";
import { HeartShape } from "./icons";

type Props = {
  place: PlaceOption;
  /** Beside other buttons with words. The small one is left out for people who are signed out. */
  words?: boolean;
};

/** Saves a place for the next trip. Only places known to the catalog have one. */
export default function Heart({ place, words }: Props) {
  const { me, places } = useFavourites();
  const [failed, setFailed] = useState(false);
  const { place_id } = place;
  if (!place_id || me === undefined || (!me && !words)) return null;
  // Until the list is here, a heart could be shown the wrong way round.
  if (me && !places) return null;
  const on = Boolean(places?.some((other) => other.place_id === place_id));
  const label = !me ? "Đăng nhập để lưu chỗ này" : failed ? "Chưa lưu được, thử lại" : on ? "Đã yêu thích" : "Yêu thích";
  return (
    <button
      type="button"
      className={`quiet heart${words ? "" : " square"}`}
      aria-pressed={me ? on : undefined}
      aria-label={words ? undefined : `${failed ? "Chưa lưu được, thử lại: " : "Yêu thích "}${place.name}`}
      title={words ? undefined : label}
      onClick={async () => {
        if (!me) return void signIn();
        setFailed(false);
        setFailed(!(await toggleFavourite({ ...place, place_id })));
      }}
    >
      <HeartShape />
      {words && label}
    </button>
  );
}
