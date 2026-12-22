"use client";

import "maplibre-gl/dist/maplibre-gl.css";
import type { Map as MapLibreMap, Marker, StyleSpecification } from "maplibre-gl";
import { useEffect, useEffectEvent, useMemo, useRef, useState } from "react";
import { iconMarkup, type Shape } from "./icons";
import { findCity } from "@/lib/cities";
import {
  DESCENT_MS,
  descend,
  FLIGHT_MS,
  isSeen,
  isWithin,
  MAP_WORDS,
  pinsForDay,
  returnTo,
  runDayTransition,
  showPins,
  takeView,
  tripArea,
  type Bounds,
  type MapLike,
  type Padding,
  type Pin,
} from "@/lib/mapCamera";
import { pops, whoosh } from "@/lib/sound";
import type { DaySelection, Trip } from "@/lib/trip";
import { reducedMotion } from "@/lib/useFlash";
import { isPhone } from "@/lib/useSheet";

/** A place that is no stop: a room that was found, with its price, one that is kept with the trip, or somewhere to go. */
export type SidePin = { key: string; name: string; lat: number; lon: number; icon: Shape; price?: string };

export type Point = { lat: number; lon: number };

type Props = {
  trip: Trip;
  selected: DaySelection;
  activeKey: string | null;
  /** The stop pointed at in the list. Its pin stands out, but the map does not move. */
  hotKey: string | null;
  onActivate: (key: string) => void;
  onHot: (key: string | null) => void;
  /** Pixels of the map hidden under the list on a phone. */
  covered: () => number;
  /** While true, a click on the map chooses a point. */
  picking: boolean;
  picked: Point | null;
  onPick: (point: Point) => void;
  /** Stops left out while only some kinds of places are shown. */
  filtered: Set<string>;
  sides: SidePin[];
  hotSide: string | null;
  onSide: (key: string) => void;
  onHotSide: (key: string | null) => void;
};

/** How long the way down waits for the country to be drawn. */
const MAX_DRAW_MS = 2000;
/** Degrees around the middle of a city, for a trip without stops. */
const CITY_REACH = 0.08;

type Loaded = {
  map: MapLibreMap;
  Marker: typeof Marker;
  markers: Map<string, Marker>;
  /** Starts where the map of the page before was, so the camera can come down from there. */
  fromAbove: boolean;
};

/** Pixels to keep free around the pins, with room at the top for the photo above one. */
function roomAround(covered: number): Padding {
  if (!isPhone()) return { top: 160, bottom: 70, left: 96, right: 96 };
  return { top: 150, left: 56, right: 56, bottom: Math.min(window.innerHeight * 0.55, covered + 60) };
}

/** A small road sign, with the photo and name that come up when it is pointed at. */
function createPin(): HTMLButtonElement {
  const element = document.createElement("button");
  element.type = "button";
  const see = document.createElement("span");
  see.className = "pin-see";
  see.append(document.createElement("b"));
  const plate = document.createElement("span");
  plate.className = "plate";
  element.append(see, plate);
  return element;
}

function drawPin(element: HTMLElement, pin: Pin): void {
  const see = element.querySelector(".pin-see")!;
  const photo = see.querySelector("img");
  if (!pin.photo) photo?.remove();
  else if (photo?.getAttribute("src") !== pin.photo) {
    const image = document.createElement("img");
    image.alt = "";
    image.loading = "lazy";
    image.referrerPolicy = "no-referrer";
    image.onerror = () => image.remove();
    image.src = pin.photo;
    photo?.remove();
    see.prepend(image);
  }
  see.querySelector("b")!.textContent = pin.title;
  element.querySelector(".plate")!.textContent = String(pin.order);
  element.classList.toggle("is-meal", Boolean(pin.meal));
  element.style.setProperty("--day", pin.color);
  element.style.setProperty("--wait", `${(pin.order - 1) * 55}ms`);
  element.setAttribute("aria-label", `${pin.order}. ${pin.title}, ngày ${pin.day}`);
}

export default function TripMap(props: Props) {
  const { trip, selected, activeKey, hotKey, onActivate, onHot, covered, picking, picked, onPick, filtered, sides, hotSide, onSide, onHotSide } = props;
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
  const point = useEffectEvent((key: string | null) => onHot(key));
  const pick = useEffectEvent(onPick);
  const chooseSide = useEffectEvent(onSide);
  const pointSide = useEffectEvent(onHotSide);
  // An empty trip has no pins to look at yet.
  const city = useEffectEvent(() => (allPins.length ? null : findCity(trip.destination)));
  const padding = useEffectEvent(() => roomAround(covered()));
  const coveredNow = useEffectEvent(covered);

  // The map moves by itself between two days or down from the country. It is not held in its area meanwhile.
  const guided = useRef(false);
  const returning = useRef(false);
  const [away, setAway] = useState(false);
  // A day without any place on the map goes back to the whole trip.
  const homePins = () => {
    const pins = pinsForDay(trip, selected);
    return pins.length ? pins : allPins;
  };
  const back = (map: MapLibreMap) => returnTo(map as unknown as MapLike, homePins(), roomAround(covered()), reducedMotion());

  /** Once the map lies still: hold it around the trip, and see whether the way back is needed. */
  const settle = useEffectEvent((map: MapLibreMap) => {
    if (guided.current || map.isMoving()) return;
    const { clientWidth: width, clientHeight: height } = map.getContainer();
    // The most the list can cover, so the area does not change with the sheet.
    const area = tripArea(map as unknown as MapLike, trip, roomAround(Infinity), { width, height });
    const view = map.getBounds().toArray() as Bounds;
    // Stopped far away on its way down, or the far stop it looked at is gone: go back first, not in one jump.
    if (area && !returning.current && !reducedMotion() && !isWithin(view, area)) {
      returning.current = true;
      map.setMaxBounds(null);
      back(map);
      return;
    }
    returning.current = false;
    map.setMaxBounds(area);
    const seen = { width, height: height - covered() };
    const pins = homePins();
    setAway(pins.length > 0 && !pins.some((pin) => isSeen(map.project([pin.lon, pin.lat]), seen)));
  });

  useEffect(() => {
    let disposed = false;
    let map: MapLibreMap | undefined;
    (async () => {
      // The plan is painted first: starting the map keeps a slow phone busy for a second or more.
      await new Promise((resolve) => requestAnimationFrame(() => setTimeout(resolve)));
      if (disposed) return;
      const [maplibre, style] = await Promise.all([import("maplibre-gl"), import("@/lib/mapStyle.json")]);
      if (disposed || !boxRef.current) return;
      const before = takeView();
      const start = city();
      map = new maplibre.Map({
        container: boxRef.current,
        style: style.default as unknown as StyleSpecification,
        // The whole country with both archipelagos, until the pins are known.
        ...((!start && before) || {
          bounds: start
            ? [[start.lon - CITY_REACH, start.lat - CITY_REACH], [start.lon + CITY_REACH, start.lat + CITY_REACH]]
            : [[102.1, 7.6], [114.8, 23.4]],
          fitBoundsOptions: { padding: { top: 24, left: 16, right: 16, bottom: 24 + coveredNow() } },
        }),
        maxPitch: 60,
        renderWorldCopies: false,
        attributionControl: false,
        locale: MAP_WORDS,
      });
      // The bottom right corner belongs to the assistant.
      map.addControl(new maplibre.AttributionControl({ compact: true }), "bottom-left");
      map.addControl(new maplibre.NavigationControl({ showCompass: false }), "top-right");
      // Starts folded on a phone, where it would lie across the whole map; a tap opens it.
      if (isPhone()) {
        map.once("load", () => {
          const credit = boxRef.current?.querySelector(".maplibregl-ctrl-attrib");
          credit?.classList.remove("maplibregl-compact-show");
          credit?.removeAttribute("open");
        });
      }
      const made = map;
      made.on("moveend", () => settle(made));
      setLoaded({ map, Marker: maplibre.Marker, markers: new Map(), fromAbove: before !== null });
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
        element.className = "pin";
        element.dataset.pin = pin.key;
        element.addEventListener("click", (event) => {
          event.stopPropagation();
          activate(pin.key);
        });
        element.addEventListener("pointerenter", (event) => event.pointerType === "mouse" && point(pin.key));
        element.addEventListener("pointerleave", () => point(null));
        element.addEventListener("focus", () => point(pin.key));
        element.addEventListener("blur", () => point(null));
        marker = new loaded.Marker({ element, anchor: "bottom" }).setLngLat([pin.lon, pin.lat]).addTo(map);
        markers.set(pin.key, marker);
      }
      marker.setLngLat([pin.lon, pin.lat]);
      drawPin(marker.getElement(), pin);
      marker
        .getElement()
        .classList.toggle("is-hidden", shownDay.current !== "all" && shownDay.current !== pin.day);
    }
    for (const key of gone) {
      markers.get(key)?.remove();
      markers.delete(key);
    }
  }, [loaded, allPins]);

  // The sheet came up or down, or a stop was added, moved or removed. Before the first look there is nothing to hold.
  const wasEmpty = useRef(false);
  const comeDown = useEffectEvent(back);
  useEffect(() => {
    const first = wasEmpty.current && allPins.length > 0;
    wasEmpty.current = allPins.length === 0;
    if (!loaded || shownDay.current === null) return;
    // The first stops of an empty trip: nobody has seen yet where they are.
    if (first) comeDown(loaded.map);
    else settle(loaded.map);
  }, [loaded, allPins, covered]);

  useEffect(() => {
    if (!loaded) return;
    const map = loaded.map as unknown as MapLike;
    const pins = pinsOf(selected);
    const reveal = () => {
      shownDay.current = selected;
      // Asked again here, because an edit may have changed the day during the move.
      const visible = new Set(pinsOf(selected).map((pin) => pin.key));
      for (const [key, marker] of loaded.markers) {
        const { classList } = marker.getElement();
        classList.toggle("is-hidden", !visible.has(key));
        classList.toggle("is-rising", visible.has(key));
      }
    };
    const free = () => {
      guided.current = true;
      returning.current = false;
      loaded.map.setMaxBounds(null);
      setAway(false);
    };
    const arrive = () => {
      guided.current = false;
      settle(loaded.map);
    };
    if (shownDay.current === null && loaded.fromAbove && pins.length && !reducedMotion()) {
      free();
      let halt = () => {};
      const fall = () => {
        clearTimeout(late);
        loaded.map.off("idle", fall);
        const quiet = whoosh(DESCENT_MS / 1000);
        const stop = descend(map, pins, {
          padding: padding(),
          onReveal: () => {
            reveal();
            pops(pins.length);
          },
          onEnd: arrive,
        });
        halt = () => {
          stop();
          quiet();
        };
      };
      // Coming down before the country is drawn would show nothing but bare ground.
      const late = setTimeout(fall, MAX_DRAW_MS);
      loaded.map.on("idle", fall);
      const cancel = () => {
        clearTimeout(late);
        loaded.map.off("idle", fall);
        halt();
        guided.current = false;
      };
      cancelMove.current = cancel;
      return cancel;
    }
    if (shownDay.current === null) {
      reveal();
      // Without a place on this day, the area of the whole trip.
      showPins(map, pins.length ? pins : pinsOf("all"), padding());
      settle(loaded.map);
      return;
    }
    const calm = reducedMotion();
    free();
    const quiet = calm || !pins.length ? () => {} : whoosh(FLIGHT_MS / 1000);
    const stop = runDayTransition(map, pinsOf(shownDay.current), pins, {
      reducedMotion: calm,
      padding: padding(),
      onReveal: () => {
        reveal();
        if (!calm) pops(pins.length);
      },
      onEnd: arrive,
    });
    const cancel = () => {
      stop();
      quiet();
      guided.current = false;
    };
    cancelMove.current = cancel;
    return cancel;
  }, [loaded, selected]);

  useEffect(() => {
    if (!loaded) return;
    for (const [key, marker] of loaded.markers) {
      marker.getElement().classList.toggle("is-hot", key === (hotKey ?? activeKey));
    }
  }, [loaded, allPins, hotKey, activeKey]);

  useEffect(() => {
    if (!loaded) return;
    for (const [key, marker] of loaded.markers) marker.getElement().classList.toggle("is-filtered", filtered.has(key));
  }, [loaded, allPins, filtered]);

  useEffect(() => {
    if (!loaded) return;
    const pin = pinsOf("all").find((candidate) => candidate.key === activeKey);
    if (!pin) return;
    // Reveal the day first if its transition is cut short here.
    if (shownDay.current !== selected) return;
    cancelMove.current();
    cancelMove.current = () => {};
    loaded.map.easeTo({
      center: [pin.lon, pin.lat],
      zoom: Math.max(loaded.map.getZoom(), 14.6),
      pitch: 0,
      // Below the middle of what is visible, so the photo above the pin fits as well.
      offset: [0, 60 - coveredNow() / 2],
      duration: reducedMotion() ? 0 : 700,
      essential: true,
    });
  }, [loaded, activeKey, selected]);

  const sideMarkers = useRef(new Map<string, HTMLElement>());
  /** Shows what was found together with the stops, to see how far apart they are. */
  const lookAtStays = useEffectEvent((map: MapLibreMap) => {
    const pins = [...allPins, ...sides.map(({ lat, lon }) => ({ lat, lon }) as Pin)];
    cancelMove.current();
    cancelMove.current = () => {};
    returnTo(map as unknown as MapLike, pins, roomAround(covered()), reducedMotion());
  });
  /** Goes to the chosen kinds of places, unless one of them is on the screen already. */
  const lookAtKinds = useEffectEvent((map: MapLibreMap) => {
    const pins = [...allPins.filter((pin) => !filtered.has(pin.key)), ...sides.map(({ lat, lon }) => ({ lat, lon }) as Pin)];
    const { clientWidth: width, clientHeight } = map.getContainer();
    const seen = { width, height: clientHeight - covered() };
    if (!pins.length || pins.some((pin) => isSeen(map.project([pin.lon, pin.lat]), seen))) return;
    cancelMove.current();
    cancelMove.current = () => {};
    returnTo(map as unknown as MapLike, pins, roomAround(covered()), reducedMotion());
  });
  useEffect(() => {
    if (loaded && filtered.size) lookAtKinds(loaded.map);
  }, [loaded, filtered]);
  useEffect(() => {
    if (!loaded) return;
    const made = sideMarkers.current;
    const markers = sides.map((side) => {
      const element = document.createElement("button");
      element.type = "button";
      element.className = side.icon === "stay" ? "pin-side" : "pin-side is-spot";
      element.setAttribute("aria-label", [side.name, side.price].filter(Boolean).join(", "));
      const sign = document.createElement("span");
      if (side.price) sign.textContent = side.price;
      else sign.innerHTML = iconMarkup(side.icon);
      const name = document.createElement("b");
      name.textContent = side.name;
      element.append(name, sign);
      element.addEventListener("click", (event) => {
        event.stopPropagation();
        chooseSide(side.key);
      });
      element.addEventListener("pointerenter", (event) => event.pointerType === "mouse" && pointSide(side.key));
      element.addEventListener("pointerleave", () => pointSide(null));
      made.set(side.key, element);
      return new loaded.Marker({ element, anchor: "bottom" }).setLngLat([side.lon, side.lat]).addTo(loaded.map);
    });
    if (sides.some(({ price }) => price)) lookAtStays(loaded.map);
    return () => {
      for (const marker of markers) marker.remove();
      made.clear();
    };
  }, [loaded, sides]);
  useEffect(() => {
    for (const [key, element] of sideMarkers.current) element.classList.toggle("is-hot", key === hotSide);
  }, [loaded, sides, hotSide]);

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
    <div className={loaded?.fromAbove ? "map is-above" : "map"}>
      <div ref={boxRef} className="map-canvas" />
      {away && loaded && (
        <button
          type="button"
          className="map-back"
          onClick={() => {
            // The button goes away when the pins are back.
            loaded.map.getCanvas().focus({ preventScroll: true });
            back(loaded.map);
          }}
        >
          Về chuyến đi
        </button>
      )}
      {picking && <p className="map-hint">Bấm lên bản đồ để đặt vị trí</p>}
      {failed && <p className="map-message">Chưa tải được bản đồ. Lịch vẫn xem và sửa được.</p>}
    </div>
  );
}
