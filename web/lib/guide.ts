const KEY = "guide-seen";

/** The sample trip with the guide running, whether or not it was seen before. */
export const GUIDE_LINK = "/demo?guide=1";

/** Asked for in the address, or never shown in this browser. */
export function guideWanted(): boolean {
  if (new URLSearchParams(window.location.search).has("guide")) return true;
  try {
    return localStorage.getItem(KEY) === null;
  } catch {
    // It cannot be remembered here, and showing it every time would be a nuisance.
    return false;
  }
}

export function guideDone(): void {
  try {
    localStorage.setItem(KEY, "1");
  } catch {
    // Not shown again anyway, see above.
  }
  // Loading the page again should not start it again.
  if (new URLSearchParams(window.location.search).has("guide")) {
    window.history.replaceState(window.history.state, "", window.location.pathname);
  }
}
