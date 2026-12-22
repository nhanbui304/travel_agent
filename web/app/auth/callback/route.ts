import type { NextRequest } from "next/server";
import { safeNextPath, withAuthError } from "@/lib/nextPath";
import { serverSupabase } from "@/lib/supabase/server";

export async function GET(request: NextRequest) {
  const next = safeNextPath(request.nextUrl.searchParams.get("next"));
  const code = request.nextUrl.searchParams.get("code");
  const supabase = await serverSupabase();
  const signedIn =
    supabase && code ? !(await supabase.auth.exchangeCodeForSession(code)).error : false;
  // A relative Location stays on the address the visitor is using.
  return new Response(null, {
    status: 303,
    headers: { Location: signedIn ? next : withAuthError(next) },
  });
}
