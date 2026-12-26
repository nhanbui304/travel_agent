import { call, type Answer } from "./api";
import type { EditOp, EditResult } from "./edit";
import type { TripData } from "./trip";

export type LinkAccess = "none" | "view" | "edit";
export type Member = { email: string; role: "view" | "edit" };
export type Sharing = {
  link_access: LinkAccess;
  members: Member[];
  /** Whether the app mails the people who are invited. */
  sends_mail?: boolean;
  /** Only after new people were invited: who got a mail. */
  mailed?: string[];
};

const path = (id: string, action: string) => `/api/trips/${encodeURIComponent(id)}/${action}`;

/** `base`: apply the edit to that earlier version, to replace the last change. */
export async function saveEdit(data: TripData, op: EditOp, base?: number): Promise<EditResult> {
  const answer = await call<Pick<TripData, "itinerary" | "version"> & { advice: never }>(
    "POST",
    path(data.id, "edit"),
    { version: data.version, op, base },
  );
  if (!answer.ok) return answer;
  const { itinerary, version, advice } = answer.body;
  return { ok: true, data: { ...data, itinerary, version }, advice };
}

export async function saveUndo(data: TripData, to: number): Promise<EditResult> {
  const answer = await call<Pick<TripData, "itinerary" | "version">>("POST", path(data.id, "undo"), {
    version: data.version,
    to,
  });
  return answer.ok ? { ok: true, data: { ...data, ...answer.body }, advice: null } : answer;
}

export const copyTrip = (id: string): Promise<Answer<{ id: string }>> => call("POST", path(id, "copy"));
export const readSharing = (id: string): Promise<Answer<Sharing>> => call("GET", path(id, "sharing"));
export const saveSharing = (id: string, sharing: Sharing): Promise<Answer<Sharing>> =>
  call("PUT", path(id, "sharing"), sharing);
