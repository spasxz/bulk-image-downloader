import type {
  Category, Download, DownloadRequest, ImageAsset, Scan, ScanOptions, Settings,
} from "@/types";

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      ...init,
      headers: init?.body ? { "Content-Type": "application/json" } : undefined,
    });
  } catch {
    throw new ApiError("Can't reach the server. Check that the backend is running.", 0);
  }
  if (response.status === 204) return undefined as T;
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    const message = Array.isArray(detail)
      ? detail.map((d: { loc: string[]; msg: string }) => `${d.loc.at(-1)}: ${d.msg}`).join(". ")
      : detail;
    throw new ApiError(message ?? `The server returned an error (${response.status}).`, response.status);
  }
  return data as T;
}

const send = <T,>(method: string, path: string, body?: unknown) =>
  request<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) });

/** Fetcher for SWR; keys are API paths without the /api prefix. */
export const fetcher = <T,>(path: string) => request<T>(path);

export const api = {
  createScan: (body: Partial<ScanOptions> & { url: string }) => send<Scan>("POST", "/scans", body),
  stopScan: (id: number) => send<Scan>("POST", `/scans/${id}/stop`),
  deleteScan: (id: number) => send<void>("DELETE", `/history/${id}`),
  removeDuplicates: (id: number) => send<{ removed: number }>("DELETE", `/scans/${id}/duplicates`),

  imageIds: (scanId: number, query: string) => request<number[]>(`/scans/${scanId}/image-ids?${query}`),
  setCategory: (id: number, category: Category) =>
    send<ImageAsset>("PATCH", `/images/${id}`, { category }),
  setCategories: (image_ids: number[], category: Category) =>
    send<{ updated: number }>("POST", "/images/bulk-category", { image_ids, category }),
  deleteImage: (id: number) => send<void>("DELETE", `/images/${id}`),
  deleteImages: (image_ids: number[]) =>
    send<{ deleted: number }>("POST", "/images/bulk-delete", { image_ids }),

  createDownload: (body: DownloadRequest) => send<Download>("POST", "/downloads", body),
  retryDownload: (id: number) => send<Download>("POST", `/downloads/${id}/retry`),
  deleteDownload: (id: number) => send<void>("DELETE", `/downloads/${id}`),

  saveSettings: (body: Partial<Settings>) => send<Settings>("PUT", "/settings", body),
  cleanStorage: () => send<{ freed_bytes: number }>("POST", "/storage/cleanup"),
};

export const thumbnailUrl = (id: number) => `/api/images/${id}/thumbnail`;
export const contentUrl = (id: number) => `/api/images/${id}/content`;
export const archiveUrl = (id: number) => `/api/downloads/${id}/file`;
