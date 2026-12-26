import { call, type Answer } from "./api";
import { keyHeaders } from "./ownKeys";
import type { PlaceOption, TripData } from "./trip";

/** A change the assistant proposes. Nothing happens to the trip until it is applied. */
export type Change = {
  status: "pending" | "applied" | "dismissed";
  items: { label: string; stops: string[] }[];
};

export type ChatPlace = PlaceOption & {
  reason?: string;
  day?: number;
  unsaved?: true;
  missing?: true;
};

export type ChatMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  /** Written by the person looking at it, and not by someone else who edits this trip. */
  mine: boolean;
  /** True when the user sent a picture with this message. The picture itself is never kept. */
  picture?: boolean;
  change: Change | null;
  /** Places to choose from. */
  places?: ChatPlace[];
};

const path = (trip: string, rest = "") => `/api/trips/${encodeURIComponent(trip)}/messages${rest}`;
const ofMessage = (id: string, action: string) => `/${encodeURIComponent(id)}/${action}`;

/** `left`: free questions for today. Missing with a key of one's own. */
export type Conversation = { messages: ChatMessage[]; left?: number };

export const readChat = (trip: string): Promise<Answer<Conversation>> => call("GET", path(trip));
/** With a day, the assistant suggests stops for what is still free of it. */
export const askChat = (trip: string, text: string, day?: number): Promise<Answer<Conversation>> =>
  call("POST", path(trip), { text, day }, keyHeaders());
export const askChatPicture = (trip: string, image: File, text = ""): Promise<Answer<Conversation>> => {
  const form = new FormData();
  form.append("image", image);
  if (text) form.append("text", text);
  return call("POST", path(trip, "/picture"), form, keyHeaders());
};
export const findChatPlace = (trip: string, id: string, index: number): Promise<Answer<{ message: ChatMessage }>> =>
  call("POST", path(trip, ofMessage(id, `places/${index}/find`)), undefined, keyHeaders());
export const applyChange = (
  trip: string,
  id: string,
): Promise<Answer<Pick<TripData, "itinerary" | "version"> & { message: ChatMessage }>> =>
  call("POST", path(trip, ofMessage(id, "apply")));
export const dismissChange = (trip: string, id: string): Promise<Answer<{ message: ChatMessage }>> =>
  call("POST", path(trip, ofMessage(id, "dismiss")));
