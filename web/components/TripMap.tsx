"use client";

import "maplibre-gl/dist/maplibre-gl.css";
import type { Map as MapLibreMap, Marker } from "maplibre-gl";
import { useEffect, useEffectEvent, useMemo, useRef, useState, type ReactNode } from "react";
import { iconMarkup, type Shape } from "./icons";
import { middleOf } from "@/lib/airports";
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
import { styleNow, useMapLook } from "@/lib/mapLook";
import { NEAR_LAYER, NEAR_SOURCE, NEAR_ZOOM, readNearby, type Nearby } from "@/lib/nearby";
import { pops, whoosh } from "@/lib/sound";
import type { NearKind } from "@/lib/spots";
import { kmBetween, type DaySelection, type Trip } from "@/lib/trip";
import { reducedMotion } from "@/lib/useFlash";
import { isPhone } from "@/lib/useSheet";

/** A place that is no stop: a room that was found, with its price, one that is kept with the trip, or somewhere to go. */
export type SidePin = { key: string; name: string; lat: number; lon: number; icon: Shape; price?: string; /** A round sign. */ spot?: boolean; /** Just looked for, so the map goes to it. */ found?: boolean };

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
  /** Kinds of places to read from the map around what is seen. The same list until it changes. */
  near: NearKind[];
  onNear: (found: Nearby) => void;
  /** The other place whose details are open. */
  look: { key: string; lat?: number; lon?: number; /** The assistant lies over the right of the map. */ beside?: boolean } | null;
  /** Lies on the map, between the panels. */
  children?: ReactNode;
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

/** Pixels of the map hidden under the panels at its sides. */
type Aside = { left: number; right: number };

/** Pixels to keep free around the pins, with room at the top for the photo above one. */
function roomAround(covered: number, { left, right }: Aside): Padding {
  // At the bottom lies the forecast.
  if (!isPhone()) return { top: 150, bottom: Math.min(245, window.innerHeight * 0.35), left: left + 70, right: right + 70 };
  return { top: 130, left: 56, right: 56, bottom: Math.min(window.innerHeight * 0.55, covered + 60) };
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
  const { trip, selected, activeKey, hotKey, onActivate, onHot, covered, picking, picked, onPick, filtered, sides, hotSide, onSide, onHotSide, near, onNear, look, children } = props;
  const boxRef = useRef<HTMLDivElement>(null);
  /** The part of the map between the panels. */
  const viewRef = useRef<HTMLDivElement>(null);
  const aside = (): Aside => {
    const [view, box] = [viewRef.current, boxRef.current];
    if (!view || !box) return { left: 0, right: 0 };
    return { left: view.offsetLeft, right: box.clientWidth - view.offsetLeft - view.offsetWidth };
  };
  /** How far the middle of what is seen lies from the middle of the map, now and when the camera last moved. */
  const shift = () => (aside().left - aside().right) / 2;
  const shifted = useRef(0);
  const room = () => {
    shifted.current = shift();
    return roomAround(covered(), aside());
  };
  const middle = () => {
    shifted.current = shift();
    return shift();
  };
  /** Whether a place can be seen, neither off the screen nor under a panel. */
  const inSight = (map: MapLibreMap, { lat, lon }: Point, moved = 0) => {
    const { left, right } = aside();
    const { clientWidth, clientHeight } = map.getContainer();
    const { x, y } = map.project([lon, lat]);
    return isSeen({ x: x - moved - left, y }, { width: clientWidth - left - right, height: clientHeight - covered() });
  };
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  useMapLook(loaded?.map);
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
  const city = useEffectEvent(() => (allPins.length ? undefined : middleOf(trip)));
  const padding = useEffectEvent(room);
  const coveredNow = useEffectEvent(covered);
  const asideNow = useEffectEvent(aside);
  const middleNow = useEffectEvent(middle);

  // The map moves by itself between two days or down from the country. It is not held in its area meanwhile.
  const guided = useRef(false);
  const returning = useRef(false);
  const [away, setAway] = useState(false);
  // A day without any place on the map goes back to the whole trip.
  const homePins = () => {
    const pins = pinsForDay(trip, selected);
    return pins.length ? pins : allPins;
  };
  const back = (map: MapLibreMap) => returnTo(map as unknown as MapLike, homePins(), room(), reducedMotion());

  /** Whether every stop of the day could be seen when the map last lay still. */
  const whole = useRef(false);
  /** A panel came, went or was made wider: the map moves along, so what was in the middle stays there. */
  const follow = (map: MapLibreMap) => {
    const by = shift() - shifted.current;
    // Somebody who saw the whole day still does.
    if (by && whole.current && !homePins().every((pin) => inSight(map, pin, -by))) {
      map.setMaxBounds(null);
      back(map);
      return true;
    }
    shifted.current += by;
    if (by) map.panBy([-by, 0], { duration: Math.abs(by) > 30 && !reducedMotion() ? 300 : 0 });
    return by !== 0;
  };

  /** Once the map lies still: hold it around the trip, and see whether the way back is needed. */
  const settle = useEffectEvent((map: MapLibreMap) => {
    if (guided.current || map.isMoving() || follow(map)) return;
    const { clientWidth: width, clientHeight: height } = map.getContainer();
    // The most the list can cover, so the area does not change with the sheet.
    const area = tripArea(map as unknown as MapLike, trip, roomAround(Infinity, aside()), { width, height });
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
    const pins = homePins();
    whole.current = pins.length > 0 && pins.every((pin) => inSight(map, pin));
    setAway(pins.length > 0 && !pins.some((pin) => inSight(map, pin)));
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
        style: styleNow(style.default),
        // The whole country with both archipelagos, until the pins are known.
        ...((!start && before) || {
          bounds: start
            ? [[start.lon - CITY_REACH, start.lat - CITY_REACH], [start.lon + CITY_REACH, start.lat + CITY_REACH]]
            : [[102.1, 7.6], [114.8, 23.4]],
          fitBoundsOptions: { padding: { top: 24, left: 16 + asideNow().left, right: 16 + asideNow().right, bottom: 24 + coveredNow() } },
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
      // The buttons zoom into the middle of what is seen.
      const zoomBy = (by: number) => (options?: object, event?: object) => {
        const { clientWidth, clientHeight } = made.getContainer();
        const { left, right } = asideNow();
        const around = made.unproject([(clientWidth + left - right) / 2, (clientHeight - coveredNow()) / 2]);
        return made.easeTo({ zoom: made.getZoom() + by, around, ...options }, event);
      };
      made.zoomIn = zoomBy(1);
      made.zoomOut = zoomBy(-1);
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
      offset: [middleNow(), 60 - coveredNow() / 2],
      duration: reducedMotion() ? 0 : 700,
      essential: true,
    });
  }, [loaded, activeKey, selected]);

  // One of the other places is looked at: go there unless it is on the screen already.
  const goLook = useEffectEvent((map: MapLibreMap) => {
    if (look?.lat === undefined || look.lon === undefined || shownDay.current !== selected) return;
    const place = { lat: look.lat, lon: look.lon };
    // What the assistant hides of the map: its width and the gap at its side.
    const hidden = look.beside ? Math.max(0, (document.querySelector<HTMLElement>(".chat")?.offsetWidth ?? 0) + 20 - aside().right) : 0;
    if (inSight(map, place) && map.project([place.lon, place.lat]).x < map.getContainer().clientWidth - aside().right - hidden - 30) return;
    cancelMove.current();
    cancelMove.current = () => {};
    map.easeTo({
      center: place,
      zoom: Math.max(map.getZoom(), 13),
      pitch: 0,
      offset: [middle() - hidden / 2, 40 - covered() / 2],
      duration: reducedMotion() ? 0 : 700,
      essential: true,
    });
  });
  useEffect(() => {
    if (loaded && look?.key) goLook(loaded.map);
  }, [loaded, look?.key]);

  const [tooHigh, setTooHigh] = useState(false);
  /** Reads the kinds of places that only the map knows, once it is close enough to have them. */
  const readNear = useEffectEvent((map: MapLibreMap) => {
    const high = map.getZoom() < NEAR_ZOOM;
    setTooHigh(high);
    if (high) return;
    const { clientWidth, clientHeight } = map.getContainer();
    const { left, right } = aside();
    const [from, to] = [map.unproject([left, clientHeight - covered()]), map.unproject([clientWidth - right, 0])];
    onNear({
      spots: readNearby(map.querySourceFeatures(NEAR_SOURCE, { sourceLayer: NEAR_LAYER }), near, [[from.lng, from.lat], [to.lng, to.lat]], trip.money.currency === "VND"),
      center: { lat: (from.lat + to.lat) / 2, lon: (from.lng + to.lng) / 2 },
    });
  });
  /** Down to the stop that is closest to the middle of the map. */
  const comeNear = (map: MapLibreMap) => {
    const { clientWidth, clientHeight } = map.getContainer();
    const { lat, lng } = map.unproject([clientWidth / 2 + shift(), (clientHeight - covered()) / 2]);
    const far = (pin: Pin) => kmBetween(pin, { lat, lon: lng }) ?? Infinity;
    const [pin] = homePins().sort((a, b) => far(a) - far(b));
    map.easeTo({
      // Dragged away from the trip, somebody wants to look right there.
      center: away || !pin ? [lng, lat] : [pin.lon, pin.lat],
      zoom: NEAR_ZOOM + 0.2,
      pitch: 0,
      offset: [middle(), -covered() / 2],
      duration: reducedMotion() ? 0 : 900,
      essential: true,
    });
  };
  const startNear = useEffectEvent((map: MapLibreMap) => {
    // While the camera flies to a day it is told again when that ends.
    if (map.getZoom() < NEAR_ZOOM && !guided.current) comeNear(map);
    // Drawn once more, it says that it is ready.
    else map.triggerRepaint();
  });
  useEffect(() => {
    if (!loaded || !near.length) return;
    const { map } = loaded;
    const read = () => readNear(map);
    map.on("idle", read);
    startNear(map);
    return () => {
      map.off("idle", read);
      setTooHigh(false);
    };
  }, [loaded, near]);

  const followNow = useEffectEvent((map: MapLibreMap) => {
    // A move that is under way ends where it should; what is missing is made up for then.
    if (!guided.current && !map.isMoving()) follow(map);
  });
  useEffect(() => {
    if (!loaded || !viewRef.current) return;
    const watch = new ResizeObserver(() => followNow(loaded.map));
    watch.observe(viewRef.current);
    return () => watch.disconnect();
  }, [loaded]);

  const sideMarkers = useRef(new Map<string, HTMLElement>());
  /** Shows what was found together with the stops, to see how far apart they are. */
  const lookAtStays = useEffectEvent((map: MapLibreMap) => {
    const pins = [...allPins, ...sides.map(({ lat, lon }) => ({ lat, lon }) as Pin)];
    cancelMove.current();
    cancelMove.current = () => {};
    returnTo(map as unknown as MapLike, pins, room(), reducedMotion());
  });
  /** Goes to the chosen kinds of places, unless one of them is on the screen already. */
  const lookAtKinds = useEffectEvent((map: MapLibreMap) => {
    const pins = [...allPins.filter((pin) => !filtered.has(pin.key)), ...sides.map(({ lat, lon }) => ({ lat, lon }) as Pin)];
    if (!pins.length || pins.some((pin) => inSight(map, pin))) return;
    cancelMove.current();
    cancelMove.current = () => {};
    returnTo(map as unknown as MapLike, pins, room(), reducedMotion());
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
      element.className = side.spot ? "pin-side is-spot" : "pin-side";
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
    if (sides.some(({ found }) => found)) lookAtStays(loaded.map);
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
      <div ref={viewRef} className="map-view">
        {children}
        {tooHigh && loaded && (
          <button type="button" className="map-near" onClick={() => comeNear(loaded.map)}>
            Phóng gần để tìm quanh đây
          </button>
        )}
      </div>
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
