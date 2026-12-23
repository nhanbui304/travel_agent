import type { Metadata } from "next";
import Favourites from "@/components/Favourites";

export const metadata: Metadata = { title: "Địa điểm yêu thích" };

export default function FavouritesPage() {
  return <Favourites />;
}
