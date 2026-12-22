"use client";

import "@/app/home.css";
import { useRef, type ReactNode } from "react";
import { findCity } from "@/lib/cities";
import CountryMap from "./CountryMap";

type Props = { title: string; destination?: string; busy?: boolean; children: ReactNode };

/** A page with one thing to say, on the same map and card as the home page. */
export default function Scene({ title, destination, busy, children }: Props) {
  const gap = useRef<HTMLDivElement>(null);
  return (
    <main className="home scene" aria-busy={busy}>
      <section className="hero">
        <div className="hero-text">
          <h1 className={title.length > 32 ? "is-long" : undefined}>{title}</h1>
        </div>
        <div ref={gap} className="hero-gap" />
        <div className="hero-card">{children}</div>
        <CountryMap to={findCity(destination ?? "")} gap={gap} />
      </section>
    </main>
  );
}
