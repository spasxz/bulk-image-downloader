"use client";

import clsx from "clsx";
import { Copy, Download, Images, LayoutGrid, List, Search, Tag, Trash2, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import useSWR from "swr";
import useSWRInfinite from "swr/infinite";
import { Button, Card, ConfirmDialog, EmptyState, ErrorNote, IconButton, SelectField, Skeleton } from "@/components/ui";
import { DownloadDialog } from "@/components/downloads/DownloadDialog";
import { useToast } from "@/hooks/useToast";
import { bytes, categories, count, plural } from "@/lib/format";
import { api } from "@/services/api";
import type { Category, ImageAsset, ImageFacets, Page } from "@/types";
import { ImageItem } from "./ImageItem";
import { PreviewDialog } from "./PreviewDialog";

const PAGE = 60;
const sorts = [
  { value: "found:asc", label: "Order found" },
  { value: "size:desc", label: "Largest file" },
  { value: "size:asc", label: "Smallest file" },
  { value: "dimensions:desc", label: "Largest dimensions" },
  { value: "dimensions:asc", label: "Smallest dimensions" },
  { value: "name:asc", label: "Name" },
];
const shows = [
  { value: "all", label: "All images" },
  { value: "unique", label: "Unique only" },
  { value: "duplicates", label: "Duplicates only" },
  { value: "failed", label: "Failed" },
];

export function Gallery({ scanId, scanning }: { scanId: number; scanning: boolean }) {
  const toast = useToast();
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [format, setFormat] = useState("");
  const [category, setCategory] = useState("");
  const [show, setShow] = useState("all");
  const [sort, setSort] = useState("found:asc");
  const [view, setView] = useState<"grid" | "list">("grid");
  const [selected, setSelected] = useState<ReadonlySet<number>>(new Set());
  const [previewId, setPreviewId] = useState<number | null>(null);
  const [dialog, setDialog] = useState<"all" | "selected" | null>(null);
  const [confirm, setConfirm] = useState<"duplicates" | "selected" | null>(null);
  const [selecting, setSelecting] = useState(false);

  useEffect(() => {
    const timer = setTimeout(() => setQuery(search.trim()), 250);
    return () => clearTimeout(timer);
  }, [search]);

  const filter = useMemo(() => {
    const params = new URLSearchParams();
    if (query) params.set("q", query);
    if (format) params.set("format", format);
    if (category) params.set("category", category);
    if (show === "unique") params.set("duplicates", "hide");
    if (show === "duplicates") params.set("duplicates", "only");
    if (show === "failed") params.set("status", "failed");
    return params.toString();
  }, [query, format, category, show]);

  const refreshInterval = scanning ? 2500 : 0;
  const { data: facets, mutate: mutateFacets } = useSWR<ImageFacets>(`/scans/${scanId}/facets`, { refreshInterval });
  const [sortBy, order] = sort.split(":");
  const list = useSWRInfinite<Page<ImageAsset>>(
    (index, previous: Page<ImageAsset> | null) =>
      previous && previous.items.length < PAGE
        ? null
        : `/scans/${scanId}/images?${filter}&sort=${sortBy}&order=${order}&limit=${PAGE}&offset=${index * PAGE}`,
    { refreshInterval, revalidateAll: scanning, revalidateFirstPage: scanning, keepPreviousData: true },
  );
  const { data: pages, size, setSize, error, isLoading, isValidating, mutate } = list;

  // A final refresh once the scan ends, so the last images appear.
  const wasScanning = useRef(scanning);
  const refresh = useCallback(
    // No data argument: clearing the cache would unmount this gallery and lose the selection.
    () => Promise.all([mutate(), mutateFacets()]),
    [mutate, mutateFacets],
  );
  useEffect(() => {
    if (wasScanning.current && !scanning) void refresh();
    wasScanning.current = scanning;
  }, [scanning, refresh]);

  const images = useMemo(() => {
    const seen = new Set<number>();
    return (pages ?? []).flatMap((p) => p.items).filter((i) => !seen.has(i.id) && seen.add(i.id));
  }, [pages]);
  const total = pages?.at(-1)?.total ?? 0;
  const hasMore = images.length < total;

  const sentinel = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const node = sentinel.current;
    if (!node || !hasMore) return;
    const observer = new IntersectionObserver(
      ([entry]) => { if (entry.isIntersecting && !isValidating) void setSize(size + 1); },
      { rootMargin: "900px" },
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, [hasMore, isValidating, setSize, size]);

  const toggle = useCallback((id: number) => {
    setSelected((current) => {
      const next = new Set(current);
      if (!next.delete(id)) next.add(id);
      return next;
    });
  }, []);

  const selectAll = async () => {
    setSelecting(true);
    const ids = await toast.attempt(() => api.imageIds(scanId, filter));
    if (ids) setSelected((current) => new Set([...current, ...ids]));
    setSelecting(false);
  };

  const deselect = (ids: Iterable<number>) =>
    setSelected((current) => {
      const gone = new Set(ids);
      return new Set([...current].filter((id) => !gone.has(id)));
    });

  const changeCategory = async (ids: number[], next: Category) => {
    const done = await toast.attempt(
      (): Promise<unknown> => (ids.length === 1 ? api.setCategory(ids[0], next) : api.setCategories(ids, next)),
      ids.length > 1 ? `Moved ${plural(ids.length, "image")}.` : undefined,
    );
    if (done) await refresh();
  };

  const previewIndex = images.findIndex((i) => i.id === previewId);
  const preview = images[previewIndex];
  const move = useCallback((step: 1 | -1) => {
    setPreviewId((id) => {
      const index = images.findIndex((i) => i.id === id);
      return images[(index + step + images.length) % images.length]?.id ?? null;
    });
  }, [images]);

  const removeOne = async (image: ImageAsset) => {
    setPreviewId(images[previewIndex + 1]?.id ?? images[previewIndex - 1]?.id ?? null);
    const ok = await toast.attempt(async () => { await api.deleteImage(image.id); return true; }, "Image removed.");
    if (ok) { deselect([image.id]); await refresh(); }
  };

  const filtered = Boolean(filter);
  if (facets && facets.total === 0 && facets.failed === 0 && !filtered) {
    return scanning ? (
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-5">
        {Array.from({ length: 10 }, (_, i) => <Skeleton key={i} className="aspect-[4/5] rounded-xl" />)}
      </div>
    ) : (
      <Card><EmptyState icon={<Images />} title="No images found" text="Try a deeper crawl, or set JavaScript rendering to every page in Scan options." /></Card>
    );
  }

  return (
    <section aria-label="Images">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-2xl font-semibold">{facets ? plural(facets.total, "image") : "Images"}</h2>
          {facets && (
            <p className="text-sm text-muted">
              {count(facets.unique)} unique, {plural(facets.duplicates, "duplicate")}, {bytes(facets.total_bytes)}
            </p>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          {!!facets?.duplicates && (
            <Button disabled={scanning} onClick={() => setConfirm("duplicates")}><Copy /> Remove duplicates</Button>
          )}
          <Button tone="primary" disabled={!facets?.total} onClick={() => setDialog("all")}><Download /> Download all</Button>
        </div>
      </div>

      <div className="mb-4 grid grid-cols-2 gap-2 md:grid-cols-[minmax(12rem,1fr)_repeat(4,auto)_auto]">
        <div className="relative col-span-2 md:col-span-1">
          <Search className="pointer-events-none absolute left-3.5 top-1/2 size-4 -translate-y-1/2 text-muted" />
          <input type="search" aria-label="Search images" placeholder="Search name, alt text or page" value={search} onChange={(e) => setSearch(e.target.value)} className="field pl-10" />
        </div>
        <SelectField hideLabel label="Format" value={format} onChange={setFormat} options={[
          { value: "", label: "All formats" },
          ...Object.entries(facets?.formats ?? {}).map(([value, n]) => ({ value, label: `${value.toUpperCase()} (${n})` })),
        ]} />
        <SelectField hideLabel label="Category" value={category} onChange={setCategory} options={[
          { value: "", label: "All categories" },
          ...categories.map((c) => ({ value: c.value, label: `${c.label} (${facets?.categories[c.value] ?? 0})` })),
        ]} />
        <SelectField hideLabel label="Show" value={show} onChange={setShow} options={shows.map((s) =>
          s.value === "failed" && facets?.failed ? { ...s, label: `Failed (${facets.failed})` } : s)} />
        <SelectField hideLabel label="Sort by" value={sort} onChange={setSort} options={sorts} />
        <div className="col-span-2 flex justify-between gap-2 md:col-span-1">
          <div className="flex gap-2 md:hidden">
            <Button busy={selecting} onClick={selectAll}>Select all</Button>
            <Button disabled={!selected.size} onClick={() => setSelected(new Set())}>Deselect all</Button>
          </div>
          <div role="group" aria-label="View" className="flex rounded-[0.625rem] border border-line p-0.5">
            <IconButton size="sm" label="Grid view" aria-pressed={view === "grid"} className={clsx(view === "grid" && "bg-raised text-ink!")} onClick={() => setView("grid")}><LayoutGrid /></IconButton>
            <IconButton size="sm" label="List view" aria-pressed={view === "list"} className={clsx(view === "list" && "bg-raised text-ink!")} onClick={() => setView("list")}><List /></IconButton>
          </div>
        </div>
      </div>
      <div className="mb-3 hidden items-center gap-2 md:flex">
        <Button size="sm" busy={selecting} onClick={selectAll}>Select all{filtered && ` ${count(total)} shown`}</Button>
        <Button size="sm" disabled={!selected.size} onClick={() => setSelected(new Set())}>Deselect all</Button>
      </div>

      {error && <ErrorNote error={error} onRetry={() => mutate()} />}
      {!isLoading && !images.length && !error && (
        <Card><EmptyState icon={<Search />} title="Nothing matches" text="Change the search or the filters to see more images." /></Card>
      )}
      <ul className={view === "grid" ? "grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4 2xl:grid-cols-6" : "overflow-hidden rounded-2xl border border-line bg-surface"}>
        {images.map((image, index) => (
          <ImageItem key={image.id} image={image} number={index + 1} view={view} selected={selected.has(image.id)} onToggle={toggle} onPreview={setPreviewId} />
        ))}
      </ul>
      <div ref={sentinel} className="h-px" />
      {hasMore && <p className="py-6 text-center text-sm text-muted">Showing {count(images.length)} of {count(total)}</p>}

      {selected.size > 0 && (
        <div className="sticky bottom-[calc(4.75rem+env(safe-area-inset-bottom))] z-20 mt-4 lg:bottom-5">
          <div className="mx-auto flex max-w-3xl flex-wrap items-center gap-1 sm:gap-2 rounded-2xl border border-line bg-raised p-2.5 shadow-2xl">
            <IconButton label="Deselect all" onClick={() => setSelected(new Set())}><X /></IconButton>
            <span className="mr-auto whitespace-nowrap text-sm font-medium sm:text-base" aria-live="polite">{count(selected.size)} selected</span>
            <div className="relative">
              <Tag className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" />
              <select
                aria-label="Move selected to category" value="" className="field w-32 pl-9 pr-1 sm:w-40"
                onChange={(e) => changeCategory([...selected], e.target.value as Category)}
              >
                <option value="" disabled>Move to</option>
                {categories.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
              </select>
            </div>
            <IconButton label="Remove selected" disabled={scanning} onClick={() => setConfirm("selected")}><Trash2 /></IconButton>
            <Button tone="primary" className="w-full sm:w-auto" onClick={() => setDialog("selected")}><Download /> Download selected</Button>
          </div>
        </div>
      )}

      {preview && (
        <PreviewDialog
          image={preview} selected={selected.has(preview.id)} onToggle={() => toggle(preview.id)} onMove={move}
          onCategory={(c) => changeCategory([preview.id], c)} onDelete={scanning ? undefined : () => removeOne(preview)}
          onClose={() => setPreviewId(null)}
        />
      )}
      {dialog && facets && (
        <DownloadDialog scanId={scanId} facets={facets} selectedIds={[...selected]} initialMode={dialog} onClose={() => setDialog(null)} />
      )}
      {confirm === "duplicates" && (
        <ConfirmDialog
          title="Remove duplicates?" action="Remove duplicates" onClose={() => setConfirm(null)}
          text={`${plural(facets?.duplicates ?? 0, "duplicate image")} will be removed from this scan. One copy of each picture stays.`}
          onConfirm={async () => {
            const done = await toast.attempt(() => api.removeDuplicates(scanId), (r) => `Removed ${plural(r.removed, "duplicate")}.`);
            if (done) { setSelected(new Set()); await refresh(); }
          }}
        />
      )}
      {confirm === "selected" && (
        <ConfirmDialog
          title={`Remove ${plural(selected.size, "image")}?`} action="Remove" onClose={() => setConfirm(null)}
          text="They will be removed from these results. The website itself is not affected."
          onConfirm={async () => {
            const done = await toast.attempt(() => api.deleteImages([...selected]), (r) => `Removed ${plural(r.deleted, "image")}.`);
            if (done) { setSelected(new Set()); await refresh(); }
          }}
        />
      )}
    </section>
  );
}
