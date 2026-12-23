"use client";

import { useRef } from "react";
import { allowed, LIMITS, usual, type Side } from "@/lib/useWidths";

type Props = {
  side: Side;
  /** Of what it makes wider: "lịch". */
  of: string;
  width: number | undefined;
  onWidth: (width: number | undefined) => void;
};

const STEP = 20;
/** Set on the page while dragging, so that not everything on it is drawn anew for each pixel. */
export const WIDTH_NAME: Record<Side, string> = { left: "--side-w", right: "--extras-w" };

/** The edge of a panel, to drag it wider or narrower. Two clicks make it as it was. */
export default function PanelEdge({ side, of, width, onWidth }: Props) {
  const drag = useRef<{ x: number; from: number; now: number } | null>(null);
  const now = width ?? usual(side);
  const outwards = side === "left" ? 1 : -1;
  return (
    <div
      role="separator"
      aria-orientation="vertical"
      aria-label={`Chỉnh độ rộng ${of}`}
      aria-valuemin={LIMITS[side][0]}
      aria-valuemax={LIMITS[side][1]}
      aria-valuenow={now}
      tabIndex={0}
      title="Kéo để chỉnh độ rộng, bấm đúp để về như cũ"
      className={`panel-edge is-${side}`}
      onPointerDown={(event) => {
        if (event.button) return;
        event.currentTarget.setPointerCapture?.(event.pointerId);
        drag.current = { x: event.clientX, from: now, now };
      }}
      onPointerMove={(event) => {
        if (!drag.current) return;
        drag.current.now = allowed(side, drag.current.from + (event.clientX - drag.current.x) * outwards);
        event.currentTarget.closest<HTMLElement>(".trip")?.style.setProperty(WIDTH_NAME[side], `${drag.current.now}px`);
      }}
      onLostPointerCapture={() => {
        const done = drag.current;
        drag.current = null;
        if (done && done.now !== done.from) onWidth(done.now);
      }}
      onDoubleClick={() => onWidth(undefined)}
      onKeyDown={(event) => {
        const by = { ArrowRight: STEP, ArrowLeft: -STEP }[event.key];
        if (by === undefined) return;
        event.preventDefault();
        onWidth(allowed(side, now + by * outwards));
      }}
    />
  );
}
