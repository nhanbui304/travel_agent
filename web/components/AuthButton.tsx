"use client";

import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { saveKeys } from "@/lib/ownKeys";
import { browserSupabase } from "@/lib/supabase/client";
import { signIn } from "@/lib/supabase/session";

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
        <button type="button" onClick={async () => {
            await supabase.auth.signOut({ scope: "local" });
            // The next person on this computer must not find them.
            saveKeys({});
            // What this page may show depends on who is signed in.
            window.location.reload();
          }}>
          Đăng xuất
        </button>
      </div>
    );
  }

  return (
    <div className="auth">
      {failed && <span role="alert">{ERROR}</span>}
      <button type="button" onClick={async () => setStartFailed(!(await signIn()))}>
        Đăng nhập
      </button>
    </div>
  );
}
