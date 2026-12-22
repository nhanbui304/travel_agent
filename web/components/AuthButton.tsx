"use client";

import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { browserSupabase } from "@/lib/supabase/client";

const ERROR = "Đăng nhập chưa thành công, thử lại.";

export default function AuthButton() {
  const [supabase] = useState(browserSupabase);
  // undefined: not known yet; null: signed out.
  const [email, setEmail] = useState<string | null | undefined>(undefined);
  const [startFailed, setStartFailed] = useState(false);
  const failed = useSearchParams().has("auth_error") || startFailed;

  useEffect(() => {
    if (!supabase) return;
    const { data } = supabase.auth.onAuthStateChange((_event, session) => {
      setEmail(session?.user.email ?? null);
    });
    return () => data.subscription.unsubscribe();
  }, [supabase]);

  if (!supabase || email === undefined) return null;

  if (email) {
    return (
      <div className="auth">
        <span className="auth-email">{email}</span>
        <button type="button" onClick={() => supabase.auth.signOut({ scope: "local" })}>
          Đăng xuất
        </button>
      </div>
    );
  }

  const signIn = async () => {
    const here = new URL(window.location.href);
    here.searchParams.delete("auth_error");
    const callback = new URL("/auth/callback", here.origin);
    callback.searchParams.set("next", here.pathname + here.search);
    const { error } = await supabase.auth.signInWithOAuth({
      provider: "google",
      options: { redirectTo: callback.toString() },
    });
    setStartFailed(Boolean(error));
  };

  return (
    <div className="auth">
      {failed && <span role="alert">{ERROR}</span>}
      <button type="button" onClick={signIn}>
        Đăng nhập
      </button>
    </div>
  );
}
