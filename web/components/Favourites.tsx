"use client";

import "@/app/home.css";
import Link from "next/link";
import { byCity, loadFavourites, useFavourites } from "@/lib/favourites";
import { isKind, KINDS } from "@/lib/spots";
import { formatRating, photoUrl } from "@/lib/trip";
import Heart from "./Heart";
import { Star } from "./icons";
import Photo from "./Photo";
import Scene from "./Scene";
import SignInButton from "./SignInButton";

const TITLE = "Địa điểm yêu thích";

/** The page with the places a person saved, by city. */
export default function Favourites() {
  const { me, places, failed } = useFavourites();
  if (me === null) {
    return (
      <Scene title={TITLE}>
        <p>Đăng nhập để xem các quán và chỗ chơi bạn đã lưu.</p>
        <div className="form-actions">
          <SignInButton />
          <Link href="/demo" className="quiet">
            Xem chuyến mẫu
          </Link>
        </div>
      </Scene>
    );
  }
  return (
    <main className="mine loved" aria-busy={!places && !failed}>
      <div className="page-head">
        <h1>{TITLE}</h1>
      </div>
      {failed && (
        <div className="page-problem" role="alert">
          <p>Chưa tải được các chỗ bạn đã lưu.</p>
          <button type="button" className="quiet" onClick={loadFavourites}>
            Thử lại
          </button>
        </div>
      )}
      {!places && !failed && (
        <div className="rows-loading">
          <p className="sr-only">Đang tải…</p>
          <span />
          <span />
          <span />
        </div>
      )}
      {!failed && places?.length === 0 && (
        <div className="page-empty">
          <p>Bấm trái tim ở một chỗ bạn thích trong lịch, nó sẽ nằm ở đây và tự hiện ra khi bạn lập chuyến tới đó.</p>
          <div className="form-actions">
            <Link href="/trips" className="solid">
              Mở chuyến của tôi
            </Link>
          </div>
        </div>
      )}
      {byCity(places ?? []).map(([city, saved]) => (
        <section key={city}>
          <h2>{city}</h2>
          <ul>
            {saved.map((place) => (
              <li key={place.place_id}>
                <Photo className="photo-saved" src={photoUrl(place.thumbnail, 192, 192)} />
                <div>
                  <strong>{place.name}</strong>
                  <p className="saved-facts">
                    {isKind(place.category) && <span>{KINDS[place.category]}</span>}
                    {place.rating !== undefined && (
                      <span>
                        <Star /> {formatRating(place.rating, place.reviews)}
                      </span>
                    )}
                  </p>
                </div>
                <Heart place={place} />
              </li>
            ))}
          </ul>
        </section>
      ))}
    </main>
  );
}
