import { expect, it } from "vitest";
import type { PlaceSummary } from "./api";
import { chosenPlace } from "./edit";

const place: PlaceSummary = {
  place_id: "p1",
  name: "Bánh Căn Lệ",
  category: "food",
  address: "27 Yersin",
  rating: null,
  reviews: null,
  thumbnail: null,
  hours: "",
};

it("sends the id of a saved place, and where any other place is", () => {
  expect(chosenPlace(place)).toEqual({ place_id: "p1" });
  expect(chosenPlace({ ...place, place_id: "", lat: 11.9, lon: 108.4 })).toEqual({
    title: "Bánh Căn Lệ",
    category: "food",
    lat: 11.9,
    lon: 108.4,
  });
});
