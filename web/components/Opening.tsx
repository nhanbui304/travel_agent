import { Mark } from "./icons";

/** Fills the screen while a trip opens. */
export default function Opening({ children }: { children: string }) {
  return (
    <main className="trip-loading" aria-busy="true">
      <Mark size={56} />
      {children}
    </main>
  );
}
