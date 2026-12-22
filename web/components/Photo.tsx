"use client";

import { useState } from "react";

/** A photo in a box whose size is set beforehand. The box goes away only when there is nothing to show. */
export default function Photo({ src, className }: { src: string | undefined; className: string }) {
  const [failed, setFailed] = useState<string | null>(null);
  if (!src || failed === src) return null;
  return (
    <span className={`photo ${className}`}>
      {/* Google serves these in the size asked for. */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={src} alt="" loading="lazy" referrerPolicy="no-referrer" onError={() => setFailed(src)} />
    </span>
  );
}
