import useSWR from "swr";
import type { Dashboard, Download, Health, Page, Scan, ScanProgress, Settings } from "@/types";

export const isScanning = (status?: string) => status === "pending" || status === "running";
export const isPacking = (status?: string) => status === "pending" || status === "processing";

export function useScanProgress(scanId: number | null) {
  return useSWR<ScanProgress>(scanId ? `/scans/${scanId}/progress` : null, {
    refreshInterval: (data) => (!data || isScanning(data.status) ? 1000 : 0),
  });
}

export const useSettings = () => useSWR<Settings>("/settings");

export const useHealth = () => useSWR<Health>("/health", { refreshInterval: 15000 });

export const useDashboard = () =>
  useSWR<Dashboard>("/dashboard", {
    refreshInterval: (data) =>
      data?.recent_scans.some((s) => isScanning(s.status)) ||
      data?.recent_downloads.some((d) => isPacking(d.status))
        ? 2000
        : 30000,
  });

export const useDownloads = (page: number, size: number) =>
  useSWR<Page<Download>>(`/downloads?limit=${size}&offset=${page * size}`, {
    keepPreviousData: true,
    refreshInterval: (data) => (data?.items.some((d) => isPacking(d.status)) ? 1000 : 0),
  });

export const useHistory = (query: string, status: string, page: number, size: number) => {
  const params = new URLSearchParams({ limit: String(size), offset: String(page * size) });
  if (query) params.set("q", query);
  if (status) params.set("status", status);
  return useSWR<Page<Scan>>(`/history?${params}`, {
    keepPreviousData: true,
    refreshInterval: (data) => (data?.items.some((s) => isScanning(s.status)) ? 2000 : 0),
  });
};
