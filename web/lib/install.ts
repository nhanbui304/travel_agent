import { isPhone } from "./useSheet";

type Offer = Event & { prompt: () => Promise<unknown> };
declare global {
  interface Window {
    /** Set by INSTALL_SCRIPT, in browsers that can install the app themselves. */
    installOffer?: Offer;
  }
}

/** On a phone, in a browser. Opened from the home screen, there is nothing left to install. */
export const canInstall = () =>
  isPhone() && !window.matchMedia("(display-mode: standalone)").matches && !("standalone" in navigator && navigator.standalone);

/** False when this browser leaves it to the person. */
export async function install(): Promise<boolean> {
  const offer = window.installOffer;
  if (!offer) return false;
  // Each offer works once.
  window.installOffer = undefined;
  try {
    await offer.prompt();
    return true;
  } catch {
    return false;
  }
}

export const isApple = () => /iPhone|iPad|iPod/.test(navigator.userAgent);
