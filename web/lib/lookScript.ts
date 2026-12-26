// Apart from look.ts, because the layout runs on the server and hooks may not.
/** Runs in <head>, so the page is never drawn the usual way first. */
export const LOOK_SCRIPT = `{const d=document.documentElement;try{for(const k of["size","font","theme"]){const v=localStorage.getItem(k);if(v)d.dataset[k]=v}}catch{}if(d.dataset.theme?d.dataset.theme=="dark":window.matchMedia?.("(prefers-color-scheme: dark)").matches)d.dataset.dark=""}`;
/** Chrome offers to install the app before React is there, so the offer is kept for the button of InstallApp. */
export const INSTALL_SCRIPT = `addEventListener("beforeinstallprompt",e=>{e.preventDefault();window.installOffer=e})`;
