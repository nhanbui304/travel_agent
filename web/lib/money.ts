import { formatPrice } from "./trip";

/** What the prices of a trip are in, and what one unit of it was worth in dong on `rateDate`. */
export type Money = { currency: string; rate?: number; rateDate?: string };

const whole = new Intl.NumberFormat("vi-VN");

/** The prices are guesses, so their value in dong is not shown to the last dong. */
function toDong(amount: number, rate: number): string {
  const dong = amount * rate;
  const step = dong >= 100_000 ? 10_000 : 1_000;
  return whole.format(amount ? Math.max(step, Math.round(dong / step) * step) : 0);
}

const range = (low: string, high: string) => (low === high ? low : `${low}–${high}`);

/** "5–8 SGD", and "khoảng 100.000–160.000đ" to go under it. */
export function priceLines(
  min: number | undefined,
  max: number | undefined,
  { currency, rate }: Money,
): { main: string; vnd?: string } | undefined {
  const plain = formatPrice(min, max);
  if (!plain) return undefined;
  if (currency === "VND" || (!min && !max)) return { main: plain };
  const low = min ?? max!;
  const high = max ?? min!;
  const main = `${range(whole.format(low), whole.format(high))} ${currency}`;
  if (!rate || !(rate > 0)) return { main };
  return { main, vnd: `khoảng ${range(toDong(low, rate), toDong(high, rate))}đ` };
}
