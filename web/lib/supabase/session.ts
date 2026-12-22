import { saveKeys } from "../ownKeys";
import { browserSupabase } from "./client";

export type Me = { id: string; email: string; name: string };

const session = async () => (await browserSupabase()?.auth.getSession())?.data.session ?? null;

/** Who is signed in on this browser. Only for showing things; the server checks for itself. */
export async function currentUser(): Promise<Me | null> {
  const user = (await session())?.user;
  if (!user?.email) return null;
  const name = user.user_metadata?.full_name;
  return { id: user.id, email: user.email, name: typeof name === "string" && name ? name : user.email.split("@")[0] };
}

export async function authHeaders(): Promise<Record<string, string>> {
  const token = (await session())?.access_token;
  return token ? { Authorization: `Bearer ${token}` } : {};
}

/** Goes to Google and comes back to this page. False when it could not start. */
export async function signIn(): Promise<boolean> {
  const supabase = browserSupabase();
  if (!supabase) return false;
  const here = new URL(window.location.href);
  here.searchParams.delete("auth_error");
  const callback = new URL("/auth/callback", here.origin);
  callback.searchParams.set("next", here.pathname + here.search);
  const { error } = await supabase.auth.signInWithOAuth({
    provider: "google",
    options: { redirectTo: callback.toString() },
  });
  return !error;
}

export async function signOut(): Promise<void> {
  await browserSupabase()?.auth.signOut({ scope: "local" });
  // The next person on this computer must not find them.
  saveKeys({});
  // What this page may show depends on who is signed in.
  window.location.reload();
}
