// Kept in this browser only. The server uses them for one request at a time and does not store them.
export type OwnKeys = { gemini?: string; tavily?: string; serpapi?: string };
export type KeyName = keyof OwnKeys;

const KEPT = "own-keys";
const HEADERS: Record<KeyName, string> = {
  gemini: "X-Gemini-Key",
  tavily: "X-Tavily-Key",
  serpapi: "X-SerpApi-Key",
};
export const KEY_NAMES = Object.keys(HEADERS) as KeyName[];

export function readKeys(): OwnKeys {
  try {
    const kept = JSON.parse(localStorage.getItem(KEPT) ?? "{}");
    return Object.fromEntries(KEY_NAMES.filter((name) => typeof kept?.[name] === "string").map((name) => [name, kept[name]]));
  } catch {
    return {};
  }
}

/** False when this browser does not allow storing. */
export function saveKeys(keys: OwnKeys): boolean {
  try {
    if (KEY_NAMES.some((name) => keys[name])) localStorage.setItem(KEPT, JSON.stringify(keys));
    else localStorage.removeItem(KEPT);
    return true;
  } catch {
    return false;
  }
}

/** Enough to make trips without using free runs. Same rule as OwnKeys.complete on the server. */
export const makesTripsFree = (keys: OwnKeys) => Boolean(keys.gemini && keys.tavily);

export const keyHeaders = (keys: OwnKeys = readKeys()): Record<string, string> =>
  Object.fromEntries(KEY_NAMES.filter((name) => keys[name]).map((name) => [HEADERS[name], keys[name]!]));
