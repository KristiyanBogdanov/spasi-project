/**
 * Data hooks. TanStack Query gives caching by key, cancellation of superseded requests and
 * distinguishable loading / error states. While new parameters load, the previous result is kept
 * and flagged as stale (`isPlaceholderData`) so it never looks like the new answer.
 */
import { keepPreviousData, useQuery, type UseQueryResult } from "@tanstack/react-query";
import { apiGet, ApiError, type Params } from "./client";
import { keys } from "./keys";
import type * as T from "./types";

const STATIC = 5 * 60 * 1000;

function retry(count: number, error: unknown): boolean {
  // client errors are final; network and server errors get one more try
  if (error instanceof ApiError && error.status >= 400 && error.status < 500) return false;
  if (error instanceof ApiError && error.status === 503) return false;
  return count < 1;
}

function useReport<TData>(
  name: string,
  path: string,
  params: Params,
  enabled = true,
  keep = true,
): UseQueryResult<TData, ApiError> {
  return useQuery<TData, ApiError>({
    queryKey: keys.report(name, params),
    queryFn: ({ signal }) => apiGet<TData>(path, params, signal),
    enabled,
    staleTime: STATIC,
    retry,
    placeholderData: keep ? keepPreviousData : undefined,
  });
}

export function useCapabilities(): UseQueryResult<T.Capabilities, ApiError> {
  return useQuery<T.Capabilities, ApiError>({
    queryKey: keys.capabilities,
    queryFn: ({ signal }) => apiGet<T.Capabilities>("/capabilities", {}, signal),
    // while the initial load is running the page follows its progress
    refetchInterval: (q) => (q.state.data && q.state.data.current_revision ? 60_000 : 2_500),
    retry,
  });
}

export function useStatus(poll = false): UseQueryResult<T.StatusOut, ApiError> {
  return useQuery<T.StatusOut, ApiError>({
    queryKey: keys.status,
    queryFn: ({ signal }) => apiGet<T.StatusOut>("/status", {}, signal),
    refetchInterval: poll ? 2_500 : false,
    retry,
  });
}

export const useMetadata = (revision: string | null) =>
  useReport<T.MetadataOut>("metadata", "/metadata", { revision }, true, false);

export const useSnapshots = (revision: string | null) =>
  useReport<T.SnapshotsOut>("snapshots", "/snapshots", { revision });

export const useDimensions = (revision: string | null, snapshot: string | null) =>
  useReport<T.DimensionsOut>("dimensions", "/dimensions", { revision, snapshot });

export const useOverview = (revision: string | null, snapshot: string | null) =>
  useReport<T.OverviewOut>("overview", "/overview", { revision, snapshot });

export const useRegions = (params: Params, enabled = true) =>
  useReport<T.RegionsOut>("regions", "/regions", params, enabled);

export const useRegionProfile = (level: string | null, code: string | null, params: Params) =>
  useReport<T.RegionProfileOut>("region_profile", `/regions/${level}/${code}`, params, !!level && !!code);

export const useHistory = (params: Params, enabled = true) =>
  useReport<T.HistoryOut>("history", "/history", params, enabled);

export const useTransition = (params: Params, enabled = true) =>
  useReport<T.TransitionOut>("transitions", "/transitions", params, enabled);

export const useTransitionsConsecutive = (params: Params, enabled = true) =>
  useReport<T.TransitionsConsecutiveOut>("transitions_consecutive", "/transitions/consecutive", params, enabled);

export const useEvents = (params: Params, enabled = true) =>
  useReport<T.EventsOut>("events", "/events", params, enabled);

export const useCompare = (params: Params, enabled = true) =>
  useReport<T.CompareOut>("compare", "/compare", params, enabled);

export const useCategoryList = (kind: "sport" | "federation", params: Params) =>
  useReport<T.CategoryListOut>(
    kind === "sport" ? "sports" : "federations",
    kind === "sport" ? "/sports" : "/federations",
    params,
  );

export const useCategoryProfile = (kind: "sport" | "federation", id: string | undefined, params: Params) =>
  useReport<T.CategoryProfileOut>(
    kind === "sport" ? "sport_profile" : "federation_profile",
    `/${kind === "sport" ? "sports" : "federations"}/${id}`,
    params,
    !!id,
  );

/** The search text is sent to the server but never written to the URL of the page. */
export const useClubs = (params: Params, enabled: boolean) => useReport<T.ClubsOut>("clubs", "/clubs", params, enabled);

export function useGeometry(level: T.Level, revision: string | null): UseQueryResult<T.GeoCollection, ApiError> {
  return useQuery<T.GeoCollection, ApiError>({
    queryKey: keys.report("geometry", { level, revision }),
    queryFn: ({ signal }) => apiGet<T.GeoCollection>(`/geometry/${level}`, { revision }, signal),
    staleTime: Infinity,
    gcTime: Infinity,
    retry,
  });
}
