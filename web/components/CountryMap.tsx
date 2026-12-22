"use client";

import "maplibre-gl/dist/maplibre-gl.css";
import type { Map as MapLibreMap, Marker, StyleSpecification } from "maplibre-gl";
import Link from "next/link";
import { useEffect, useEffectEvent, useRef, useState, type RefObject } from "react";
import { createPortal } from "react-dom";
import { CITIES, type City } from "@/lib/cities";
import { keepView, MAP_WORDS, takeView } from "@/lib/mapCamera";
import { pops, whoosh } from "@/lib/sound";
import { reducedMotion } from "@/lib/useFlash";
import { isNarrow } from "@/lib/useSheet";

export type Sample = { city: City; days: number };

type Props = {
  /** The destination, when its place is known. */
  to: City | null;
  /** The part of the page that is left free for the map. */
  gap: RefObject<HTMLElement | null>;
  sample?: Sample | null;
  /** Signs for the places of one's own trips. */
  own?: City[];
  /** The one of them being pointed at in the list. */
  hot?: City | null;
};

type Loaded = {
  map: MapLibreMap;
  Marker: typeof Marker;
  sampleSpot: HTMLElement;
  /** Carries on from the map of the page before. */
  carriesOn: boolean;
};

// The whole country with both archipelagos.
const COUNTRY: [[number, number], [number, number]] = [[102.1, 7.6], [115.2, 23.6]];
/** How much closer a city is than the whole country. */
const CLOSER = 1.2;
const easeOutQuart = (t: number) => 1 - (1 - t) ** 4;

function createSign(city: City, className: string, waitMs: number): HTMLElement {
  const element = document.createElement("div");
  element.className = `city ${className}`;
  // The page says the same in words.
  element.setAttribute("aria-hidden", "true");
  const sign = document.createElement("b");
  sign.textContent = city.name;
  sign.style.setProperty("--wait", `${waitMs}ms`);
  element.append(sign);
  return element;
}

/** The map behind the home page and the waiting page. It only shows things, so it never catches a scroll or a drag. */
export default function CountryMap({ to, gap, sample, own, hot }: Props) {
  const boxRef = useRef<HTMLDivElement>(null);
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const opened = useRef(false);

  const camera = useEffectEvent((map: MapLibreMap) => {
    const box = map.getContainer().getBoundingClientRect();
    const free = gap.current?.getBoundingClientRect() ?? box;
    const padding = {
      top: free.top - box.top,
      left: free.left - box.left,
      right: box.right - free.right,
      bottom: box.bottom - free.bottom,
    };
    const whole = map.cameraForBounds(COUNTRY, { padding });
    const zoom = whole?.zoom ?? 4;
    if (to) {
      return {
        center: [to.lon, to.lat] as [number, number],
        zoom: zoom + CLOSER,
        offset: [(padding.left - padding.right) / 2, (padding.top - padding.bottom) / 2] as [number, number],
      };
    }
    return { center: whole?.center ?? ([108, 16] as [number, number]), zoom };
  });

  useEffect(() => {
    let disposed = false;
    let map: MapLibreMap | undefined;
    (async () => {
      const [maplibre, style] = await Promise.all([import("maplibre-gl"), import("@/lib/mapStyle.json")]);
      if (disposed || !boxRef.current) return;
      const before = takeView();
      map = new maplibre.Map({
        container: boxRef.current,
        style: style.default as unknown as StyleSpecification,
        center: before?.center ?? [108, 16],
        zoom: before?.zoom ?? 3.6,
        interactive: false,
        renderWorldCopies: false,
        attributionControl: false,
        locale: MAP_WORDS,
      });
      const shown = map;
      map.addControl(new maplibre.AttributionControl({ compact: true }), "bottom-left");
      if (isNarrow()) {
        map.once("load", () => {
          const credit = boxRef.current?.querySelector(".maplibregl-ctrl-attrib");
          credit?.classList.remove("maplibregl-compact-show");
          credit?.removeAttribute("open");
        });
      }
      CITIES.filter((city) => city.sign).forEach((city, index) =>
        new maplibre.Marker({
          element: createSign(city, `${city.sign === 2 ? "is-small" : ""} ${before ? "is-still" : ""}`, 1100 + index * 70),
          anchor: "bottom",
        })
          .setLngLat([city.lon, city.lat])
          .addTo(shown),
      );
      map.on("resize", () => shown.easeTo({ ...camera(shown), duration: 0 }));
      setLoaded({ map, Marker: maplibre.Marker, sampleSpot: document.createElement("div"), carriesOn: before !== null });
    })().catch(() => {
      // The page works without the map, over the same blue.
    });
    return () => {
      disposed = true;
      opened.current = false;
      if (map) keepView({ center: map.getCenter().toArray(), zoom: map.getZoom() });
      map?.remove();
      setLoaded(null);
    };
  }, []);

  useEffect(() => {
    if (!loaded || !own) return;
    const markers = own.map((city, index) =>
      new loaded.Marker({ element: createSign(city, "is-own", index * 70), anchor: "bottom" })
        .setLngLat([city.lon, city.lat])
        .addTo(loaded.map),
    );
    return () => markers.forEach((marker) => marker.remove());
  }, [loaded, own]);

  useEffect(() => {
    if (!hot) return;
    const signs = [...(boxRef.current?.querySelectorAll(".is-own") ?? [])];
    const sign = signs.find((element) => element.textContent === hot.name);
    sign?.classList.add("is-hot");
    return () => sign?.classList.remove("is-hot");
  }, [hot]);

  useEffect(() => {
    if (!loaded || !sample) return;
    const { map, Marker, sampleSpot } = loaded;
    const marker = new Marker({ element: sampleSpot, anchor: "bottom" })
      .setLngLat([sample.city.lon, sample.city.lat])
      .addTo(map);
    return () => void marker.remove();
  }, [loaded, sample]);

  useEffect(() => {
    if (!loaded) return;
    const { map, Marker } = loaded;
    const calm = reducedMotion();
    const next = camera(map);
    const opening = !opened.current && !loaded.carriesOn;
    opened.current = true;
    if (calm) map.easeTo({ ...next, duration: 0 });
    else if (opening && !to) {
      map.jumpTo({ center: next.center, zoom: next.zoom - 1.1 });
      map.easeTo({ ...next, duration: 2400, easing: easeOutQuart, essential: true });
    } else map.flyTo({ ...next, duration: to ? 1500 : 1200, essential: true });
    if (!to) return;
    const quiet = calm ? () => {} : whoosh(1.4);
    pops(1);
    const marker = new Marker({ element: createSign(to, "is-to", 0), anchor: "bottom" })
      .setLngLat([to.lon, to.lat])
      .addTo(map);
    return () => {
      quiet();
      marker.remove();
    };
  }, [loaded, to]);

  return (
    <div className="hero-map" data-to={to ? "" : undefined}>
      <div ref={boxRef} />
      {loaded &&
        sample &&
        createPortal(
          <Link href="/demo" className="sample-pin">
            <span className="plate" aria-hidden="true">
              {sample.days}
            </span>
            <span className="sample-text">
              {sample.city.name}, {sample.days} ngày <u>Xem chuyến mẫu</u>
            </span>
          </Link>,
          loaded.sampleSpot,
        )}
    </div>
  );
}
