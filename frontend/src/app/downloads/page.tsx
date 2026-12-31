"use client";

import { Archive, Download as DownloadIcon, Info, RotateCw, Trash2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import useSWR from "swr";
import { Button, buttonClass, Card, ConfirmDialog, Dialog, EmptyState, ErrorNote, IconButton, PageHeader, Pager, ProgressBar, Skeleton, StatusBadge } from "@/components/ui";
import { isPacking, useDownloads } from "@/hooks/useApi";
import { useToast } from "@/hooks/useToast";
import { bytes, categoryLabel, count, dateTime, displayUrl, plural } from "@/lib/format";
import { api, archiveUrl } from "@/services/api";
import type { Download, DownloadDetail } from "@/types";

const SIZE = 20;

export default function DownloadsPage() {
  const toast = useToast();
  const [page, setPage] = useState(0);
  const { data, error, mutate } = useDownloads(page, SIZE);
  const [details, setDetails] = useState<number | null>(null);
  const [deleting, setDeleting] = useState<Download | null>(null);

  const retry = async (job: Download) => {
    if (await toast.attempt(() => api.retryDownload(job.id), "Retry started.")) await mutate();
  };

  return (
    <>
      <PageHeader title="Downloads" />
      {error && <ErrorNote error={error} onRetry={() => mutate()} />}
      {!data && !error && <Skeleton className="h-64 rounded-2xl" />}
      {data?.total === 0 && (
        <Card>
          <EmptyState icon={<Archive />} title="No downloads yet" text="Scan a website, choose images, and the ZIP files you create are kept here.">
            <Link href="/scanner" className={buttonClass("primary")}>Open Scanner</Link>
          </EmptyState>
        </Card>
      )}
      <ul className="space-y-3">
        {data?.items.map((job) => {
          const canRetry = !isPacking(job.status) && (job.failed_images > 0 || !job.file_available);
          return (
            <Card key={job.id} role="listitem" className="p-4 sm:p-5">
              <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
                <div className="min-w-0">
                  <p className="flex flex-wrap items-center gap-x-3 gap-y-1">
                    <span className="font-mono text-sm text-muted">#{job.id}</span>
                    <span className="min-w-0 truncate font-medium">{job.filename}</span>
                    <StatusBadge status={job.status} />
                  </p>
                  <p className="mt-1 truncate text-sm text-muted">{displayUrl(job.website_url)}</p>
                  <p className="mt-1 text-sm text-muted">
                    {plural(job.total_images, "image")}{job.size_bytes > 0 && `, ${bytes(job.size_bytes)}`}, {dateTime(job.created_at)}
                    {job.failed_images > 0 && <span className="text-warn">, {count(job.failed_images)} failed</span>}
                    {job.status === "completed" && !job.file_available && <span className="text-warn">, archive expired</span>}
                  </p>
                  {job.error && <p className="mt-1 text-sm text-bad">{job.error}</p>}
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  {job.file_available && !isPacking(job.status) && (
                    <a href={archiveUrl(job.id)} download={job.filename} className={buttonClass("primary")}><DownloadIcon /> Download ZIP</a>
                  )}
                  {canRetry && (
                    <Button onClick={() => retry(job)}><RotateCw /> {job.file_available ? "Retry failed" : "Build again"}</Button>
                  )}
                  <IconButton label="View details" onClick={() => setDetails(job.id)}><Info /></IconButton>
                  <IconButton label="Delete archive" onClick={() => setDeleting(job)}><Trash2 /></IconButton>
                </div>
              </div>
              {isPacking(job.status) && (
                <div className="mt-4">
                  <ProgressBar value={(100 * job.processed_images) / Math.max(job.total_images, 1)} label={`Progress of ${job.filename}`} />
                  <p className="mt-2 font-mono text-sm text-muted">{count(job.processed_images)} / {count(job.total_images)}</p>
                </div>
              )}
            </Card>
          );
        })}
      </ul>
      {data && <Pager page={page} size={SIZE} total={data.total} onPage={setPage} />}
      {details && <Details id={details} onClose={() => setDetails(null)} />}
      {deleting && (
        <ConfirmDialog
          title="Delete this archive?" action="Delete archive" onClose={() => setDeleting(null)}
          text={`${deleting.filename} will be deleted from the server. The scan and its images stay in History.`}
          onConfirm={async () => {
            await toast.attempt(() => api.deleteDownload(deleting.id), "Archive deleted.");
            await mutate();
          }}
        />
      )}
    </>
  );
}

const scope = ({ options }: Download) =>
  options.mode === "category" ? `Categories: ${options.categories.map(categoryLabel).join(", ")}`
  : options.mode === "format" ? `Formats: ${options.formats.join(", ").toUpperCase()}`
  : options.mode === "selected" ? "Selected images" : "All images";

function Details({ id, onClose }: { id: number; onClose: () => void }) {
  const { data: job } = useSWR<DownloadDetail>(`/downloads/${id}`);
  const rows: [string, string][] = job ? [
    ["Website", job.website_url],
    ["Contents", scope(job)],
    ["Images", `${count(job.total_images - job.failed_images)} saved, ${count(job.failed_images)} failed`],
    ["Duplicates", job.options.include_duplicates ? "Included" : "Left out"],
    ["Folders", job.options.organize_by_category ? "By category" : "Single folder"],
    ["ZIP size", bytes(job.size_bytes)],
    ["Created", dateTime(job.created_at)],
    ["Kept until", job.expires_at ? dateTime(job.expires_at) : "No expiry"],
  ] : [];
  return (
    <Dialog title={job ? `Download #${job.id}` : "Download"} onClose={onClose}>
      <div className="p-5">
        {!job && <Skeleton className="h-52" />}
        <dl className="divide-y divide-line">
          {rows.map(([label, value]) => (
            <div key={label} className="flex justify-between gap-6 py-2.5"><dt className="text-muted">{label}</dt><dd className="min-w-0 break-words text-right">{value}</dd></div>
          ))}
        </dl>
        {!!job?.failed_items.length && (
          <>
            <h3 className="mb-2 mt-5 font-semibold">Failed images</h3>
            <ul className="space-y-2 text-sm">
              {job.failed_items.map((item) => (
                <li key={item.id}>
                  <a href={item.url} target="_blank" rel="noreferrer" className="block truncate underline underline-offset-2">{item.filename}</a>
                  <span className="text-bad">{item.error}</span>
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
    </Dialog>
  );
}
