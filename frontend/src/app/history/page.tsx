"use client";

import { FolderOpen, History as HistoryIcon, Search, Trash2 } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Button, buttonClass, Card, ConfirmDialog, EmptyState, ErrorNote, IconButton, PageHeader, Pager, SelectField, Skeleton, StatusBadge } from "@/components/ui";
import { DownloadDialog } from "@/components/downloads/DownloadDialog";
import { isScanning, useHistory } from "@/hooks/useApi";
import { useToast } from "@/hooks/useToast";
import { count, dateTime, displayUrl } from "@/lib/format";
import { api, fetcher } from "@/services/api";
import type { ImageFacets, Scan } from "@/types";

const SIZE = 20;

export default function HistoryPage() {
  const toast = useToast();
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(0);
  const { data, error, mutate } = useHistory(query, status, page, SIZE);
  const [deleting, setDeleting] = useState<Scan | null>(null);
  const [download, setDownload] = useState<{ id: number; facets: ImageFacets } | null>(null);

  useEffect(() => {
    const timer = setTimeout(() => { setQuery(search.trim()); setPage(0); }, 250);
    return () => clearTimeout(timer);
  }, [search]);

  const openDownload = async (scan: Scan) => {
    const facets = await toast.attempt(() => fetcher<ImageFacets>(`/scans/${scan.id}/facets`));
    if (facets) setDownload({ id: scan.id, facets });
  };

  return (
    <>
      <PageHeader title="Scan history" />
      <div className="mb-4 grid grid-cols-[minmax(0,1fr)_auto] gap-2 sm:max-w-xl">
        <div className="relative">
          <Search className="pointer-events-none absolute left-3.5 top-1/2 size-4 -translate-y-1/2 text-muted" />
          <input type="search" aria-label="Search history" placeholder="Search by URL" value={search} onChange={(e) => setSearch(e.target.value)} className="field pl-10" />
        </div>
        <SelectField hideLabel label="Status" value={status} onChange={(v) => { setStatus(v); setPage(0); }} options={[
          { value: "", label: "Any status" }, { value: "completed", label: "Completed" }, { value: "stopped", label: "Stopped" },
          { value: "failed", label: "Failed" }, { value: "running", label: "Scanning" },
        ]} />
      </div>
      {error && <ErrorNote error={error} onRetry={() => mutate()} />}
      {!data && !error && <Skeleton className="h-64 rounded-2xl" />}
      {data?.total === 0 && (
        <Card>
          {query || status ? (
            <EmptyState icon={<Search />} title="Nothing matches" text="Try another URL or status." />
          ) : (
            <EmptyState icon={<HistoryIcon />} title="No scans yet" text="Every scan is saved here so you can reopen it later.">
              <Link href="/scanner" className={buttonClass("primary")}>Open Scanner</Link>
            </EmptyState>
          )}
        </Card>
      )}
      <ul className="space-y-3">
        {data?.items.map((scan) => (
          <Card key={scan.id} role="listitem" className="flex flex-col gap-4 p-4 sm:p-5 xl:flex-row xl:items-center">
            <div className="min-w-0 xl:flex-1">
              <p className="flex items-center gap-3">
                <Link href={`/scanner?scan=${scan.id}`} className="min-w-0 truncate font-medium hover:text-accent">{displayUrl(scan.url)}</Link>
                <StatusBadge status={scan.status} />
              </p>
              <p className="mt-1 text-sm text-muted">{dateTime(scan.created_at)}</p>
              {scan.error && <p className="mt-1 text-sm text-bad">{scan.error}</p>}
            </div>
            <dl className="grid grid-cols-3 gap-6 text-sm xl:w-80">
              {([["Pages", scan.pages_scanned], ["Images", scan.images_found], ["Unique", scan.unique_images]] as const).map(([label, value]) => (
                <div key={label}><dt className="text-muted">{label}</dt><dd className="font-mono text-lg">{count(value)}</dd></div>
              ))}
            </dl>
            <div className="flex items-center gap-2">
              <Link href={`/scanner?scan=${scan.id}`} className={buttonClass()}><FolderOpen /> Open</Link>
              <Button disabled={!scan.images_found || isScanning(scan.status)} onClick={() => openDownload(scan)}>Download images</Button>
              <IconButton label="Delete scan" onClick={() => setDeleting(scan)}><Trash2 /></IconButton>
            </div>
          </Card>
        ))}
      </ul>
      {data && <Pager page={page} size={SIZE} total={data.total} onPage={setPage} />}
      {download && <DownloadDialog scanId={download.id} facets={download.facets} selectedIds={[]} initialMode="all" onClose={() => setDownload(null)} />}
      {deleting && (
        <ConfirmDialog
          title="Delete this scan?" action="Delete scan" onClose={() => setDeleting(null)}
          text={`The results for ${displayUrl(deleting.url)} will be deleted. ZIP files you already created stay in Downloads.`}
          onConfirm={async () => {
            await toast.attempt(() => api.deleteScan(deleting.id), "Scan deleted.");
            await mutate();
          }}
        />
      )}
    </>
  );
}
