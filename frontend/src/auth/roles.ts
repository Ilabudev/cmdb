import { useQuery } from "@tanstack/react-query";
import { useAuth } from "react-oidc-context";
import { api } from "../api/client";

export type Role = "viewer" | "editor" | "admin";
type CurrentUser = { username: string; role: Role };

export function useCurrentUser() {
  const auth = useAuth();
  return useQuery({
    queryKey: ["current-user", auth.user?.profile.sub, auth.user?.expires_at],
    queryFn: ({ signal }) => api<CurrentUser>("/me", { signal }),
    enabled: auth.isAuthenticated,
    retry: false,
  });
}

export function useRole(): Role {
  const { data } = useCurrentUser();
  return data?.role === "admin" || data?.role === "editor" ? data.role : "viewer";
}
