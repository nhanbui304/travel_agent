// Apart from look.ts, because the layout runs on the server and hooks may not.
/** Runs in <head>, so the page is never drawn the usual way first. */
export const LOOK_SCRIPT = `try{for(const k of["size","font"]){const v=localStorage.getItem(k);if(v)document.documentElement.dataset[k]=v}}catch{}`;
