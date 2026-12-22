/** Only allow going back to a page of this app after signing in. */
export function safeNextPath(value: string | null): string {
  if (!value || !/^\/(?![/\\])[^\\\s\p{Cc}]*$/u.test(value)) return "/";
  return value;
}

export const withAuthError = (path: string) =>
  `${path}${path.includes("?") ? "&" : "?"}auth_error=1`;
