// Apart from look.ts, because the layout runs on the server and hooks may not.
/** Runs in <head>, so the page is never drawn the usual way first. */
export const LOOK_SCRIPT = `try{for(const k of["size","font"]){const v=localStorage.getItem(k);if(v)document.documentElement.dataset[k]=v}}catch{}`;
/** Chrome offers to install the app before React is there, so the offer is kept for the button of InstallApp. */
export const INSTALL_SCRIPT = `addEventListener("beforeinstallprompt",e=>{e.preventDefault();window.installOffer=e})`;
