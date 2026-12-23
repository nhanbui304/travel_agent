import type { MetadataRoute } from "next";

/** Lets a phone install the site: an icon on the home screen, and no address bar. */
export default function manifest(): MetadataRoute.Manifest {
  return {
    id: "/",
    name: "Đi đây đi đó",
    short_name: "Đi đây đi đó",
    description: "Lịch trình du lịch theo ngày, có bản đồ.",
    lang: "vi",
    start_url: "/",
    display: "standalone",
    background_color: "#0B4F9E",
    theme_color: "#0B4F9E",
    icons: [
      { src: "/app-192.png", sizes: "192x192", type: "image/png" },
      { src: "/app-512.png", sizes: "512x512", type: "image/png" },
      { src: "/app-maskable.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
    shortcuts: [
      { name: "Chuyến của tôi", url: "/trips" },
      { name: "Địa điểm yêu thích", url: "/favourites" },
    ],
  };
}
