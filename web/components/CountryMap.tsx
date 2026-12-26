"use client";

import "maplibre-gl/dist/maplibre-gl.css";
import type { Map as MapLibreMap, Marker } from "maplibre-gl";
import { useEffect, useEffectEvent, useRef, useState, type RefObject } from "react";
import { CITIES, type City } from "@/lib/cities";
import { keepView, MAP_WORDS, takeView } from "@/lib/mapCamera";
import { styleNow, useMapLook } from "@/lib/mapLook";
import { pops, whoosh } from "@/lib/sound";
import { reducedMotion } from "@/lib/useFlash";
import { isNarrow } from "@/lib/useSheet";

type Props = {
  /** The destination, when its place is known. */
  to: City | null;
  /** The part of the page that is left free for the map. */
  gap: RefObject<HTMLElement | null>;
  /** Signs for the places of one's own trips. */
  own?: City[];
  /** The one of them being pointed at in the list. */
  hot?: City | null;
  /** Shows the wide-screen direction signs toward Europe. */
  far?: boolean;
};

type Loaded = {
  map: MapLibreMap;
  Marker: typeof Marker;
  /** Carries on from the map of the page before. */
  carriesOn: boolean;
};

// East and Southeast Asia in the clear part of the screen; India extends behind the column on wide screens.
const ASIA: [[number, number], [number, number]] = [[95, -10.5], [143, 41]];
/** How much closer a chosen city is than the Asia view. */
const CLOSER = 1.6;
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
export default function CountryMap({ to, gap, own, hot, far }: Props) {
  const boxRef = useRef<HTMLDivElement>(null);
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const opened = useRef(false);
  useMapLook(loaded?.map);

  const camera = useEffectEvent((map: MapLibreMap) => {
    const box = map.getContainer().getBoundingClientRect();
    const rawFree = gap.current?.getBoundingClientRect();
    // Collapsed when chatting on a phone; avoid passing padding larger than the canvas.
    const free = rawFree && rawFree.width >= 40 && rawFree.height >= 40 ? rawFree : box;
    const padding = {
      top: Math.max(0, free.top - box.top),
      left: Math.max(0, free.left - box.left),
      right: Math.max(0, box.right - free.right),
      bottom: Math.max(0, box.bottom - free.bottom),
    };
    const whole = map.cameraForBounds(ASIA, { padding });
    const zoom = whole?.zoom ?? 3;
    if (to) {
      return {
        center: [to.lon, to.lat] as [number, number],
        zoom: zoom + CLOSER,
        offset: [(padding.left - padding.right) / 2, (padding.top - padding.bottom) / 2] as [number, number],
      };
    }
    return { center: whole?.center ?? ([116, 17] as [number, number]), zoom };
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
        style: styleNow(style.default),
        center: before?.center ?? [116, 17],
        zoom: before?.zoom ?? 2.8,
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
      setLoaded({ map, Marker: maplibre.Marker, carriesOn: before !== null });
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
    if (!loaded) return;
    const { map, Marker } = loaded;
    const calm = reducedMotion();
    const next = camera(map);
    const opening = !opened.current && !loaded.carriesOn;
    opened.current = true;
    if (calm) map.easeTo({ ...next, duration: 0 });
    else if (opening && !to) {
      map.jumpTo({ center: next.center, zoom: Math.max(0.5, next.zoom - 0.8) });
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
      {far && (
        <>
          <span className="far" aria-hidden="true">London 9.200 km</span>
          <span className="far" aria-hidden="true">Paris 9.200 km</span>
        </>
      )}
    </div>
  );
}
