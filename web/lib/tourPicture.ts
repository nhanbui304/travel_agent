/** The picture of a schedule: what may be sent, and keeping it while the visitor signs in. */

const MAX_BYTES = 4 * 1024 * 1024;
export const PICTURE_TYPES = ["image/png", "image/jpeg", "image/webp"];
const KEPT = "tour-form";

export function pictureProblem(file: File): string | null {
  if (!PICTURE_TYPES.includes(file.type)) return "Chỉ nhận ảnh png, jpg hoặc webp.";
  if (file.size > MAX_BYTES) return "Ảnh lớn hơn 4 MB. Bạn thu nhỏ hoặc chụp màn hình lại nhé.";
  return null;
}

export type KeptTour = { image: File | null; fields: Record<string, string> };

const readUrl = (file: File) =>
  new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = reject;
    reader.readAsDataURL(file);
  });

/** Signing in leaves the page. A picture too big for the browser's storage has to be chosen again. */
export async function keepTour(image: File | null, fields: Record<string, string>): Promise<void> {
  try {
    sessionStorage.setItem(KEPT, JSON.stringify({ fields }));
    if (!image) return;
    const kept = { fields, name: image.name, type: image.type, url: await readUrl(image) };
    sessionStorage.setItem(KEPT, JSON.stringify(kept));
  } catch {
    // Then only the words come back, or nothing.
  }
}

/** What was kept, once. */
export function takeTour(): KeptTour | null {
  try {
    const text = sessionStorage.getItem(KEPT);
    if (!text) return null;
    sessionStorage.removeItem(KEPT);
    const { fields = {}, name, type, url } = JSON.parse(text);
    if (!url) return { image: null, fields };
    const bytes = Uint8Array.from(atob(url.split(",")[1]), (letter) => letter.charCodeAt(0));
    return { image: new File([bytes], name, { type }), fields };
  } catch {
    return null;
  }
}
