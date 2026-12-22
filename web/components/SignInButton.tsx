"use client";

import { useState } from "react";
import { signIn } from "@/lib/supabase/session";

/** The main button of a page that needs an account. Says so when Google's page does not open. */
export default function SignInButton({ children = "Đăng nhập" }: { children?: string }) {
  const [failed, setFailed] = useState(false);
  return (
    <>
      <button type="button" className="solid" onClick={async () => setFailed(!(await signIn()))}>
        {children}
      </button>
      {failed && (
        <p className="problem sign-in-failed" role="alert">
          Chưa mở được trang đăng nhập, thử lại nhé.
        </p>
      )}
    </>
  );
}
