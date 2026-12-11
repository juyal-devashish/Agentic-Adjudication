import { useQuery } from "@tanstack/react-query";
import { api, ApiError, type Session } from "./api";

/** The signed-in person, or null when nobody is signed in. */
export function useSession() {
  return useQuery<Session | null>({
    queryKey: ["session"],
    queryFn: async () => {
      try {
        return await api<Session>("/session");
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) return null;
        throw e;
      }
    },
    staleTime: 60_000,
  });
}
