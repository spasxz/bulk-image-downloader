"use client";

import clsx from "clsx";
import { Download as DownloadIcon, PackageOpen } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import useSWR from "swr";
import { Button, buttonClass, Dialog, ProgressBar, Toggle } from "@/components/ui";
import { isPacking, useSettings } from "@/hooks/useApi";
import { useToast } from "@/hooks/useToast";
import { bytes, categories, count, plural } from "@/lib/format";
import { api, archiveUrl } from "@/services/api";
import type { Category, Download, DownloadRequest, ImageFacets } from "@/types";

type Mode = DownloadRequest["mode"];

function Chips<T extends string>({ options, chosen, onChange }: {
  options: { value: T; label: string; count: number }[]; chosen: T[]; onChange: (next: T[]) => void;
}) {
  return (
    <div className="flex flex-wrap gap-2">
      {options.map((o) => {
        const on = chosen.includes(o.value);
        return (
          <button
            key={o.value} type="button" aria-pressed={on}
            onClick={() => onChange(on ? chosen.filter((c) => c !== o.value) : [...chosen, o.value])}
            className={clsx("min-h-10 rounded-full border px-3.5 text-sm transition-colors", on ? "border-accent bg-accent-soft" : "border-line text-muted hover:text-ink")}
          >
            {o.label} <span className="font-mono text-xs opacity-70">{o.count}</span>
          </button>
        );
      })}
    </div>
  );
}

export function DownloadDialog({ scanId, facets, selectedIds, initialMode, onClose }: {
  scanId: number; facets: ImageFacets; selectedIds: number[]; initialMode: Mode; onClose: () => void;
}) {
  const toast = useToast();
  const { data: settings } = useSettings();
  const [mode, setMode] = useState<Mode>(initialMode);
  const [chosenCategories, setCategories] = useState<Category[]>([]);
  const [chosenFormats, setFormats] = useState<string[]>([]);
  const [duplicates, setDuplicates] = useState<boolean>();
  const [organize, setOrganize] = useState<boolean>();
  const [filename, setFilename] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [jobId, setJobId] = useState<number>();

  const start = async () => {
    setBusy(true);
    const job = await toast.attempt(() =>
      api.createDownload({
        scan_id: scanId, mode,
        image_ids: mode === "selected" ? selectedIds : [],
        categories: chosenCategories, formats: chosenFormats,
        include_duplicates: duplicates ?? settings?.include_duplicates ?? false,
        organize_by_category: organize ?? settings?.organize_by_category ?? true,
        filename: filename?.trim() || settings?.zip_filename || "website-images.zip",
      }),
    );
    setBusy(false);
    if (job) setJobId(job.id);
  };

  if (jobId) return <Packing jobId={jobId} onClose={onClose} />;

  const modes: { value: Mode; label: string; disabled?: boolean }[] = [
    { value: "all", label: `All images (${count(facets.total)})` },
    { value: "selected", label: `Selected (${count(selectedIds.length)})`, disabled: !selectedIds.length },
    { value: "category", label: "By category" },
    { value: "format", label: "By format" },
  ];
  const ready = mode === "category" ? chosenCategories.length > 0 : mode === "format" ? chosenFormats.length > 0 : true;

  return (
    <Dialog title="Download as ZIP" onClose={onClose}>
      <div className="space-y-5 p-5">
        <fieldset>
          <legend className="sr-only">Which images</legend>
          <div className="grid grid-cols-2 gap-2">
            {modes.map((m) => (
              <label
                key={m.value}
                className={clsx(
                  "flex min-h-12 items-center rounded-[0.625rem] border px-3.5 text-[0.9375rem] transition-colors has-focus-visible:outline-2 has-focus-visible:outline-accent",
                  m.disabled ? "opacity-45" : "cursor-pointer",
                  mode === m.value ? "border-accent bg-accent-soft" : "border-line",
                )}
              >
                <input type="radio" name="mode" className="sr-only" checked={mode === m.value} disabled={m.disabled} onChange={() => setMode(m.value)} />
                {m.label}
              </label>
            ))}
          </div>
        </fieldset>
        {mode === "category" && (
          <Chips
            chosen={chosenCategories} onChange={setCategories}
            options={categories.filter((c) => facets.categories[c.value]).map((c) => ({ ...c, count: facets.categories[c.value] ?? 0 }))}
          />
        )}
        {mode === "format" && (
          <Chips
            chosen={chosenFormats} onChange={setFormats}
            options={Object.entries(facets.formats).map(([value, n]) => ({ value, label: value.toUpperCase(), count: n }))}
          />
        )}
        <div>
          <label htmlFor="zip-name" className="mb-1.5 block text-sm font-medium">ZIP filename</label>
          <input id="zip-name" className="field font-mono" maxLength={120} value={filename ?? settings?.zip_filename ?? ""} onChange={(e) => setFilename(e.target.value)} />
        </div>
        <div className="divide-y divide-line">
          <Toggle label="Include duplicates" hint={`${plural(facets.duplicates, "duplicate")} in this scan`} checked={duplicates ?? settings?.include_duplicates ?? false} onChange={setDuplicates} />
          <Toggle label="Organize into category folders" checked={organize ?? settings?.organize_by_category ?? true} onChange={setOrganize} />
        </div>
        <Button tone="primary" className="w-full" busy={busy} disabled={!ready || !settings} onClick={start}>
          {!busy && <PackageOpen />} Create ZIP
        </Button>
      </div>
    </Dialog>
  );
}

function Packing({ jobId, onClose }: { jobId: number; onClose: () => void }) {
  const { data: job } = useSWR<Download>(`/downloads/${jobId}`, {
    refreshInterval: (d) => (!d || isPacking(d.status) ? 700 : 0),
  });
  const link = useRef<HTMLAnchorElement>(null);
  const saved = useRef(false);
  const done = job?.status === "completed";

  useEffect(() => {
    if (done && !saved.current) {
      saved.current = true;
      link.current?.click();
    }
  }, [done]);

  const percent = job?.total_images ? (100 * job.processed_images) / job.total_images : 0;
  return (
    <Dialog title={done ? "Your ZIP is ready" : job?.status === "failed" ? "The ZIP could not be created" : "Creating your ZIP"} onClose={onClose}>
      <div className="space-y-4 p-5" aria-live="polite">
        {!done && job?.status !== "failed" && (
          <>
            <ProgressBar value={percent} label="ZIP progress" />
            <p className="text-muted">
              {count(job?.processed_images ?? 0)} of {count(job?.total_images ?? 0)} images. You can close this; it keeps running in Downloads.
            </p>
          </>
        )}
        {done && (
          <>
            <p>
              <span className="font-mono">{job.filename}</span>, {bytes(job.size_bytes)}, {plural(job.total_images - job.failed_images, "image")}.
              {job.failed_images > 0 && <span className="text-warn"> {plural(job.failed_images, "image")} could not be downloaded; you can retry in Downloads.</span>}
            </p>
            <a ref={link} href={archiveUrl(jobId)} download={job.filename} className={buttonClass("primary") + " w-full"}><DownloadIcon /> Download ZIP</a>
          </>
        )}
        {job?.status === "failed" && <p className="text-bad">{job.error}</p>}
        <Link href="/downloads" className={buttonClass("ghost") + " w-full"}>Open Downloads</Link>
      </div>
    </Dialog>
  );
}
