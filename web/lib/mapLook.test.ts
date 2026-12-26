import { afterEach, expect, it } from "vitest";
import { DARK_PAINT, styleNow } from "./mapLook";
import light from "./mapStyle.json";

afterEach(() => document.documentElement.removeAttribute("data-dark"));

it("gives every colour of the map one for the dark, but leaves Việt Nam yellow", () => {
  const named = light.layers.flatMap(({ id, paint }) =>
    Object.keys(paint ?? {}).filter((name) => name.endsWith("-color")).map((name) => `${id} ${name}`),
  );
  const missing = named.filter((entry) => {
    const [id, name] = entry.split(" ");
    return !(name in (DARK_PAINT[id] ?? {}));
  });
  expect(missing).toEqual(["vietnam fill-color"]);
  expect(Object.keys(DARK_PAINT).filter((id) => !light.layers.some((layer) => layer.id === id))).toEqual([]);
});

it("starts a map in the look of the page, with both archipelagos", () => {
  expect(styleNow(light)).toBe(light);
  document.documentElement.toggleAttribute("data-dark", true);
  const dark = styleNow(light);
  expect(dark.layers.find(({ id }) => id === "island_names")?.paint).toMatchObject({ "text-color": "#EEF3F6" });
  expect(dark.layers.map(({ id }) => id)).toEqual(light.layers.map(({ id }) => id));
  expect(dark.sources).toBe(light.sources);
});
