"use client";

import { CircleStop, Eraser, Info, TriangleAlert } from "lucide-react";
import { useState } from "react";
import { Button, Card, Dialog, Pager, Skeleton, StatusBadge } from "@/components/ui";
import { isScanning } from "@/hooks/useApi";
import { count, displayUrl } from "@/lib/format";
import type { Page, ScannedPage, ScanProgress } from "@/types";
import useSWR from "swr";

export function ScanPanel({ url, progress, onStop, onClear }: {
  url: string; progress: ScanProgress; onStop: () => Promise<unknown>; onClear: () => void;
}) {
  const [stopping, setStopping] = useState(false);
  const [showPages, setShowPages] = useState(false);
  const active = isScanning(progress.status);
  const stats: [string, number][] = [
    ["Pages discovered", progress.pages_discovered],
    ["Pages scanned", progress.pages_scanned],
    ["Images found", progress.images_found],
    ["Duplicates", progress.duplicate_images],
    ["Failed requests", progress.failed_requests],
  ];

  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 p-4 sm:px-5">
        <div className="min-w-0">
          <h2 className="truncate text-xl font-semibold">{displayUrl(url)}</h2>
          <div className="mt-1 flex items-center gap-3">
            <StatusBadge status={progress.status} />
            {active && <span className="inline-block text-sm text-muted first-letter:uppercase">{progress.phase}</span>}
          </div>
        </div>
        <div className="flex gap-2">
          {active && (
            <Button
              tone="danger" busy={stopping}
              onClick={async () => { setStopping(true); await onStop(); setStopping(false); }}
            >
              {!stopping && <CircleStop />} Stop scan
            </Button>
          )}
          <Button onClick={onClear} title="Clears this screen. The scan stays in History.">
            <Eraser /> Clear results
          </Button>
        </div>
      </div>

      {active && (
        <div className="px-4 pb-4 sm:px-5">
          {/* A strip of film, exposed from left to right as the scan advances */}
          <div
            role="progressbar" aria-label="Scan progress" aria-valuenow={Math.round(progress.percent)} aria-valuemin={0} aria-valuemax={100}
            className="relative h-11 overflow-hidden rounded-md bg-raised"
          >
            <div className="absolute inset-y-0 left-0 bg-accent transition-[width] duration-1000 ease-out" style={{ width: `${progress.percent}%` }} />
            <div className="perforated absolute inset-x-0 top-0 h-2.5" />
            <div className="perforated absolute inset-x-0 bottom-0 h-2.5" />
          </div>
          <div className="mt-2 flex items-baseline justify-between gap-4 font-mono text-sm">
            <span className="min-w-0 truncate text-muted">
              {progress.current_url ? displayUrl(progress.current_url) : "Waiting for a free slot"}
            </span>
            <span aria-hidden>{Math.round(progress.percent)}%</span>
          </div>
        </div>
      )}

      <dl className="grid grid-cols-2 gap-px border-t border-line bg-line sm:grid-cols-5">
        {stats.map(([label, value], i) => (
          <div key={label} className={`bg-surface px-4 py-3 sm:px-5 ${i === 4 ? "col-span-2 sm:col-span-1" : ""}`}>
            <dt className="text-sm text-muted">{label}</dt>
            <dd className="mt-0.5 font-mono text-xl tabular-nums">{count(value)}</dd>
          </div>
        ))}
      </dl>

      {(progress.error || progress.notes.length > 0 || !active) && (
        <div className="space-y-2 border-t border-line px-4 py-3 text-sm sm:px-5">
          {progress.error && (
            <p role="alert" className="flex gap-2 text-bad"><TriangleAlert className="mt-0.5 size-4 shrink-0" />{progress.error}</p>
          )}
          {progress.notes.map((note) => (
            <p key={note} className="flex gap-2 text-muted"><Info className="mt-0.5 size-4 shrink-0" />{note}</p>
          ))}
          <div className="flex flex-wrap items-center justify-between gap-2 text-muted">
            <span>
              {count(progress.blocked_by_robots)} blocked by robots.txt, {count(progress.skipped_images)} skipped (tiny or not an image)
            </span>
            <Button size="sm" tone="ghost" className="-mr-3" onClick={() => setShowPages(true)}>View scanned pages</Button>
          </div>
        </div>
      )}
      {showPages && <PagesDialog scanId={progress.id} onClose={() => setShowPages(false)} />}
    </Card>
  );
}

function PagesDialog({ scanId, onClose }: { scanId: number; onClose: () => void }) {
  const [page, setPage] = useState(0);
  const { data } = useSWR<Page<ScannedPage>>(`/scans/${scanId}/pages?limit=50&offset=${page * 50}`, { keepPreviousData: true });
  return (
    <Dialog title="Scanned pages" onClose={onClose} wide>
      <div className="p-5">
        {!data && <Skeleton className="h-40" />}
        <ul className="divide-y divide-line">
          {data?.items.map((item) => (
            <li key={item.id} className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1 py-2.5">
              <a href={item.url} target="_blank" rel="noreferrer" className="min-w-0 max-w-full truncate hover:text-accent">
                {item.title || displayUrl(item.url)}
                <span className="block truncate font-mono text-sm text-muted">{displayUrl(item.url)}</span>
              </a>
              <span className={`text-sm ${item.status === "failed" ? "text-bad" : "text-muted"}`}>
                {item.status === "scanned"
                  ? `${count(item.image_count)} new images${item.rendered ? ", rendered" : ""}`
                  : item.error}
              </span>
            </li>
          ))}
        </ul>
        {data && <Pager page={page} size={50} total={data.total} onPage={setPage} />}
      </div>
    </Dialog>
  );
}
