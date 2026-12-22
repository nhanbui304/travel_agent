"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { browserSupabase } from "@/lib/supabase/client";
import { signIn, signOut } from "@/lib/supabase/session";
import { Dots } from "./icons";
import Menu from "./Menu";

const ERROR = "Đăng nhập chưa thành công, thử lại.";

export default function AuthButton() {
  const router = useRouter();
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
        <button type="button" className="auth-out" onClick={signOut}>
          Đăng xuất
        </button>
        {/* Instead of the two above on a phone. */}
        <Menu label={`Tài khoản ${email}`} className="auth-menu" items={[{ label: "Chuyến mẫu", onSelect: () => router.push("/demo") }, { label: "Đăng xuất", onSelect: signOut }]}>
          <Dots />
        </Menu>
      </div>
    );
  }

  return (
    <div className="auth is-out">
      {failed && <span role="alert">{ERROR}</span>}
      <button type="button" onClick={async () => setStartFailed(!(await signIn()))}>
        Đăng nhập
      </button>
    </div>
  );
}
