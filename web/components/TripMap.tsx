"use client";

import "maplibre-gl/dist/maplibre-gl.css";
import type { Map as MapLibreMap, Marker } from "maplibre-gl";
import { useEffect, useEffectEvent, useMemo, useRef, useState } from "react";
import { pinsForDay, runDayTransition, showPins, type MapLike } from "@/lib/mapCamera";
import type { DaySelection, Trip } from "@/lib/trip";

const STYLE_URL = "https://tiles.openfreemap.org/styles/positron";

export type Point = { lat: number; lon: number };

type Props = {
  trip: Trip;
  selected: DaySelection;
  activeKey: string | null;
  onActivate: (key: string) => void;
  /** While true, a click on the map chooses a point. */
  picking: boolean;
  picked: Point | null;
  onPick: (point: Point) => void;
};

type Loaded = { map: MapLibreMap; Marker: typeof Marker; markers: Map<string, Marker> };

const reducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

function createPin(): HTMLButtonElement {
  const element = document.createElement("button");
  element.type = "button";
  element.className = "pin";
  element.append(document.createElement("span"));
  return element;
}

export default function TripMap({ trip, selected, activeKey, onActivate, picking, picked, onPick }: Props) {
  const boxRef = useRef<HTMLDivElement>(null);
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [failed, setFailed] = useState(false);
  // The day the pins on the map show now. It lags behind `selected` during a transition.
  const shownDay = useRef<DaySelection | null>(null);
  const cancelMove = useRef<() => void>(() => {});
  const allPins = useMemo(() => pinsForDay(trip, "all"), [trip]);
  const pinsOf = useEffectEvent((day: DaySelection) => pinsForDay(trip, day));
  const activate = useEffectEvent((key: string) => {
    if (!picking) onActivate(key);
  });
  const pick = useEffectEvent(onPick);

  useEffect(() => {
    let disposed = false;
    let map: MapLibreMap | undefined;
    (async () => {
      const maplibre = await import("maplibre-gl");
      if (disposed || !boxRef.current) return;
      map = new maplibre.Map({
        container: boxRef.current,
        style: STYLE_URL,
        center: [107.5, 16],
        zoom: 4.5,
        attributionControl: false,
      });
      // The bottom right corner belongs to the assistant.
      map.addControl(new maplibre.AttributionControl({ compact: true }), "bottom-left");
      map.addControl(new maplibre.NavigationControl({ showCompass: false }), "top-right");
      setLoaded({ map, Marker: maplibre.Marker, markers: new Map() });
    })().catch(() => {
      if (!disposed) setFailed(true);
    });
    return () => {
      disposed = true;
      cancelMove.current();
      shownDay.current = null;
      map?.remove();
      setLoaded(null);
    };
  }, []);

  // Edits only touch the pins, so the map itself stays where it is.
  useEffect(() => {
    if (!loaded) return;
    const { map, markers } = loaded;
    const gone = new Set(markers.keys());
    for (const pin of allPins) {
      gone.delete(pin.key);
      let marker = markers.get(pin.key);
      if (!marker) {
        const element = createPin();
        element.dataset.pin = pin.key;
        element.addEventListener("click", () => activate(pin.key));
        marker = new loaded.Marker({ element }).setLngLat([pin.lon, pin.lat]).addTo(map);
        markers.set(pin.key, marker);
      }
      marker.setLngLat([pin.lon, pin.lat]);
      const element = marker.getElement();
      element.style.setProperty("--day", pin.color);
      element.setAttribute("aria-label", `${pin.title}, ngày ${pin.day}`);
      element.firstElementChild!.textContent = String(pin.order);
      element.classList.toggle("is-hidden", shownDay.current !== "all" && shownDay.current !== pin.day);
    }
    for (const key of gone) {
      markers.get(key)?.remove();
      markers.delete(key);
    }
  }, [loaded, allPins]);

  useEffect(() => {
    if (!loaded) return;
    const map = loaded.map as unknown as MapLike;
    const pins = pinsOf(selected);
    const reveal = () => {
      shownDay.current = selected;
      // Asked again here, because an edit may have changed the day during the move.
      const visible = new Set(pinsOf(selected).map((pin) => pin.key));
      for (const [key, marker] of loaded.markers) {
        marker.getElement().classList.toggle("is-hidden", !visible.has(key));
      }
    };
    if (shownDay.current === null) {
      reveal();
      showPins(map, pins);
      return;
    }
    const cancel = runDayTransition(map, pinsOf(shownDay.current), pins, {
      reducedMotion: reducedMotion(),
      onReveal: reveal,
    });
    cancelMove.current = cancel;
    return cancel;
  }, [loaded, selected]);

  useEffect(() => {
    if (!loaded) return;
    for (const [key, marker] of loaded.markers) {
      marker.getElement().classList.toggle("is-active", key === activeKey);
    }
    const pin = pinsOf("all").find((candidate) => candidate.key === activeKey);
    if (!pin) return;
    // Reveal the day first if its transition is cut short here.
    if (shownDay.current !== selected) return;
    cancelMove.current();
    loaded.map.easeTo({
      center: [pin.lon, pin.lat],
      zoom: Math.max(loaded.map.getZoom(), 14),
      pitch: 0,
      duration: reducedMotion() ? 0 : 600,
    });
  }, [loaded, activeKey, selected]);

  useEffect(() => {
    if (!loaded || !picking) return;
    const { map } = loaded;
    const choose = (event: { lngLat: { lat: number; lng: number } }) =>
      pick({ lat: event.lngLat.lat, lon: event.lngLat.lng });
    map.getCanvas().style.cursor = "crosshair";
    map.on("click", choose);
    return () => {
      map.getCanvas().style.cursor = "";
      map.off("click", choose);
    };
  }, [loaded, picking]);

  useEffect(() => {
    if (!loaded || !picked) return;
    const element = document.createElement("div");
    element.className = "pin-new";
    const marker = new loaded.Marker({ element }).setLngLat([picked.lon, picked.lat]).addTo(loaded.map);
    return () => {
      marker.remove();
    };
  }, [loaded, picked]);

  return (
    <div className="map">
      <div ref={boxRef} className="map-canvas" />
      {picking && <p className="map-hint">Bấm lên bản đồ để đặt vị trí</p>}
      {failed && <p className="map-message">Không tải được bản đồ.</p>}
    </div>
  );
}
