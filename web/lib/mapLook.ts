import type { Map as MapLibreMap, StyleSpecification } from "maplibre-gl";
import { useEffect, useRef } from "react";
import { isDark, useDark } from "./look";

type Paint = Record<string, unknown>;

/** From the far-out colour to the close one, at the zooms of mapStyle.json. */
const between = (far: string, near: string) => ["interpolate", ["linear"], ["zoom"], 6.6, far, 9, near];
const ROAD = "#51616D";
const EDGE = "#1B242C";
const RAIL = { "line-color": "#46545F" };
const words = (color: string) => ({ "text-color": color, "text-halo-color": "#1B242C" });

/** What is painted otherwise in the dark, by layer of mapStyle.json. Việt Nam stays yellow in both. */
export const DARK_PAINT: Record<string, Paint> = {
  background: { "background-color": between("#323F4A", "#26313A") },
  park: { "fill-color": "#263D36" },
  water: { "fill-color": between("#151E26", "#14293B") },
  landuse_residential: { "fill-color": "#2C3842" },
  landcover_wood: { "fill-color": "#263D36" },
  waterway: { "line-color": "#1D3A52" },
  building: { "fill-color": "#303D48", "fill-outline-color": "#3B4955" },
  tunnel_motorway_casing: { "line-color": EDGE },
  tunnel_motorway_inner: { "line-color": "#3F4D58" },
  "aeroway-taxiway": { "line-color": "#3F4D58" },
  "aeroway-runway-casing": { "line-color": "#3F4D58" },
  "aeroway-area": { "fill-color": "#33414C" },
  "aeroway-runway": { "line-color": "#4A5964" },
  road_area_pier: { "fill-color": "#26313A" },
  road_pier: { "line-color": "#26313A" },
  highway_path: { "line-color": "#3F4D58" },
  highway_minor: { "line-color": "#3F4D58" },
  highway_major_casing: { "line-color": EDGE },
  highway_major_inner: { "line-color": ROAD },
  highway_major_subtle: { "line-color": "#46545F" },
  highway_motorway_casing: { "line-color": EDGE },
  highway_motorway_inner: { "line-color": "#5E6F7C" },
  highway_motorway_subtle: { "line-color": "#46545F" },
  railway_transit: RAIL,
  railway_transit_dashline: { "line-color": "#26313A" },
  railway_service: RAIL,
  railway_service_dashline: { "line-color": "#26313A" },
  railway: RAIL,
  railway_dashline: { "line-color": "#26313A" },
  highway_motorway_bridge_casing: { "line-color": EDGE },
  highway_motorway_bridge_inner: { "line-color": "#5E6F7C" },
  boundary_3: { "line-color": "#62727E" },
  boundary_2: { "line-color": "#62727E" },
  waterway_line_label: words("#8FBFE6"),
  water_name_point_label: words("#8FBFE6"),
  water_name_line_label: words("#8FBFE6"),
  "highway-name-path": words("#93A3AF"),
  "highway-name-minor": words("#B4C1CA"),
  "highway-name-major": words("#B4C1CA"),
  airport: words("#B4C1CA"),
  label_other: words("#C9D4DB"),
  label_village: words("#DCE4E9"),
  label_town: words("#EEF3F6"),
  label_state: words("#C9D4DB"),
  label_city: words("#EEF3F6"),
  label_city_capital: words("#EEF3F6"),
  island_dots: { "circle-color": "#EEF3F6" },
  island_names: { "text-color": "#EEF3F6", "text-halo-color": "#151E26" },
  sea_name: { "text-color": "#A9B8C3", "text-halo-color": "#151E26" },
};

type Drawn = { id: string; paint?: Paint };

/** The style a new map starts with. */
export function styleNow(light: unknown): StyleSpecification {
  const style = light as StyleSpecification;
  if (!isDark()) return style;
  const layers = (style.layers as Drawn[]).map((layer) => ({ ...layer, paint: { ...layer.paint, ...DARK_PAINT[layer.id] } }));
  return { ...style, layers: layers as StyleSpecification["layers"] };
}

/** Repaints an open map when the look changes. The camera and the signs on it stay. */
export function useMapLook(map: MapLibreMap | undefined): void {
  const dark = useDark();
  const painted = useRef<{ map: MapLibreMap; dark: boolean } | null>(null);
  useEffect(() => {
    if (!map) return;
    if (painted.current?.map !== map) painted.current = { map, dark: isDark() };
    if (painted.current.dark === dark) return;
    let stale = false;
    import("@/lib/mapStyle.json").then(({ default: style }) => {
      const paint = () => {
        if (stale) return;
        painted.current = { map, dark };
        for (const { id, paint: light } of style.layers as Drawn[]) {
          for (const [name, value] of Object.entries(DARK_PAINT[id] ?? {})) {
            map.setPaintProperty(id, name as never, (dark ? value : light?.[name]) as never);
          }
        }
      };
      if (map.getLayer("water")) paint();
      else map.once("load", paint);
    });
    return () => {
      stale = true;
    };
  }, [map, dark]);
}
