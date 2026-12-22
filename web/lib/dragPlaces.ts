import { pointerWithin, type CollisionDetection, type KeyboardCoordinateGetter } from "@dnd-kit/core";
import { gapAt } from "./edit";
import type { Day } from "./trip";

export const isTab = (id: string | number) => String(id).startsWith("tab-");
/** A place from the list on the right, by its position there. */
export const optionId = (index: number) => `option-${index}`;
export const isOption = (id: string | number) => String(id).startsWith("option-");
const endOf = (id: string | number) => /^end-(\d+)$/.exec(String(id))?.[1];

/**
 * Where the stop would land: a day tab under the pointer, otherwise the nearest gap between stops.
 * A place from the right only gets a day, "tab-<day>" or "end-<day>", as its hour is asked afterwards.
 */
export function findPlace(args: Parameters<CollisionDetection>[0], days: Day[]): ReturnType<CollisionDetection> {
  const { active, pointerCoordinates: pointer, droppableRects, collisionRect } = args;
  if (!pointer) {
    // By keyboard the lifted stop lies exactly on the place it was sent to.
    const nearest = [...droppableRects]
      .filter(([id]) => !isTab(id))
      .map(([id, rect]) => ({ id, distance: Math.abs(rect.top - collisionRect.top) }))
      .sort((a, b) => a.distance - b.distance)[0];
    return nearest ? [{ id: nearest.id }] : [];
  }
  const tab = pointerWithin(args).find(({ id }) => isTab(id));
  if (tab) return [tab];
  if (isOption(active.id)) {
    const near = gapAt(days, String(active.id), pointer.y, (stop) => droppableRects.get(stop));
    const day = days.find(({ day_number, activities }) => near === `end-${day_number}` || activities.some(({ id }) => id === near));
    const rect = day && droppableRects.get(`end-${day.day_number}`);
    return rect && pointer.x >= rect.left - 20 && pointer.x <= rect.right + 20 ? [{ id: `end-${day.day_number}` }] : [];
  }
  const own = droppableRects.get(active.id);
  // Let go over the map, nothing moves.
  if (own && (pointer.x < own.left - 40 || pointer.x > own.right + 40)) return [];
  const id = gapAt(days, String(active.id), pointer.y, (stop) => droppableRects.get(stop));
  return id ? [{ id }] : [];
}

/** Arrow keys go one place up or down the list. */
export const nextPlace: KeyboardCoordinateGetter = (event, { active, context }) => {
  const step = { ArrowDown: 1, ArrowUp: -1 }[event.code];
  if (!step) return;
  event.preventDefault();
  const { droppableRects, droppableContainers, over } = context;
  // The end of its own day is the same place as the last stop there.
  const containers = droppableContainers.getEnabled();
  const ownDay = containers.find(({ id }) => id === active)?.data.current?.sortable?.items as unknown[] | undefined;
  const places = containers
    .flatMap(({ id }) => {
      const rect = droppableRects.get(id);
      return rect && !isTab(id) ? [{ id, rect }] : [];
    })
    .sort((a, b) => a.rect.top - b.rect.top)
    .filter(({ id }, index, all) => !endOf(id) || !ownDay?.includes(all[index - 1]?.id));
  const next = places[places.findIndex(({ id }) => id === (over?.id ?? active)) + step];
  return next && { x: next.rect.left, y: next.rect.top };
};
