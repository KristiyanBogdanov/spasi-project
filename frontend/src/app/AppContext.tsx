/** Installation capabilities and the revision named in the URL, shared by every page. */
import { createContext, useContext, useMemo, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import type { ApiError } from "../api/client";
import { useCapabilities } from "../api/queries";
import type { Capabilities } from "../api/types";
import { PATTERNS } from "../state/urlState";

export interface AppState {
  caps: Capabilities | undefined;
  capsError: ApiError | null;
  capsLoading: boolean;
  /** Revision explicitly requested in the URL (null = the current one). */
  revision: string | null;
  revisionInvalid: boolean;
  catalog: boolean;
  fixture: boolean;
  hasData: boolean;
}

const Ctx = createContext<AppState | null>(null);

export function AppProvider({ children }: { children: ReactNode }) {
  const caps = useCapabilities();
  const [sp] = useSearchParams();
  const raw = sp.get("revision");
  const value = useMemo<AppState>(() => {
    const valid = raw !== null && PATTERNS.revision.test(raw);
    return {
      caps: caps.data,
      capsError: caps.error,
      capsLoading: caps.isLoading,
      revision: valid ? raw : null,
      revisionInvalid: raw !== null && raw !== "" && !valid,
      catalog: !!caps.data?.catalog,
      fixture: caps.data?.data_mode === "fixture",
      hasData: !!caps.data?.current_revision,
    };
  }, [caps.data, caps.error, caps.isLoading, raw]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useApp(): AppState {
  const value = useContext(Ctx);
  if (!value) throw new Error("useApp must be used inside AppProvider");
  return value;
}
