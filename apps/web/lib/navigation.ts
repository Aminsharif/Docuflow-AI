const DEFAULT_AUTHENTICATED_PATH = "/dashboard";
const RETURN_PATH_ORIGIN = "https://docuflow.invalid";

export function loginPathFor(currentPath: string): string {
  if (
    currentPath === "/login" ||
    currentPath.startsWith("/login?") ||
    currentPath.startsWith("/login#") ||
    currentPath.startsWith("/login/")
  ) {
    return "/login";
  }
  return `/login?next=${encodeURIComponent(currentPath)}`;
}

export function safeReturnPath(value: string | null): string {
  if (!value || !value.startsWith("/") || value.startsWith("//")) {
    return DEFAULT_AUTHENTICATED_PATH;
  }
  try {
    const parsed = new URL(value, RETURN_PATH_ORIGIN);
    if (parsed.origin !== RETURN_PATH_ORIGIN) {
      return DEFAULT_AUTHENTICATED_PATH;
    }
    if (parsed.pathname === "/login" || parsed.pathname.startsWith("/login/")) {
      return DEFAULT_AUTHENTICATED_PATH;
    }
    return `${parsed.pathname}${parsed.search}${parsed.hash}`;
  } catch {
    return DEFAULT_AUTHENTICATED_PATH;
  }
}
