"use client";

import { useEffect, useRef } from "react";
import { isApple } from "@/lib/install";

/** How to put the app on the home screen, where the browser has no button for that. */
export default function InstallHelp({ onClose }: { onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => dialog.current?.showModal(), []);
  return (
    <dialog ref={dialog} className="share install" aria-labelledby="install-title" onClose={onClose}>
      <h2 id="install-title">Đưa app ra màn hình chính</h2>
      <ol>
        {isApple() ? (
          <>
            <li>Mở trang này bằng Safari.</li>
            <li>Bấm nút Chia sẻ, hình ô vuông có mũi tên lên.</li>
            <li>Chọn “Thêm vào MH chính”, rồi bấm Thêm.</li>
          </>
        ) : (
          <>
            <li>Mở trang này bằng Chrome.</li>
            <li>Bấm ba chấm ở góc trên bên phải.</li>
            <li>Chọn “Cài đặt ứng dụng” hoặc “Thêm vào màn hình chính”.</li>
          </>
        )}
      </ol>
      <p>Mở từ Messenger, Zalo hay TikTok thì không cài được, bạn chuyển sang trình duyệt trước nhé.</p>
      <div className="form-actions">
        <button type="button" className="solid" onClick={() => dialog.current?.close()}>
          Đã hiểu
        </button>
      </div>
    </dialog>
  );
}
