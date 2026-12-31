"use client";

import { AnimatePresence, motion } from "framer-motion";
import { Globe, ScanSearch, SlidersHorizontal } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button, Card, NumberField, SelectField, Toggle } from "@/components/ui";
import { useSettings } from "@/hooks/useApi";
import { useToast } from "@/hooks/useToast";
import { api } from "@/services/api";
import type { RenderMode, ScanOptions, SrcsetMode } from "@/types";

export function ScanControls({ value, onChange }: {
  value: ScanOptions; onChange: (patch: Partial<ScanOptions>) => void;
}) {
  return (
    <div className="grid gap-x-5 gap-y-4 sm:grid-cols-2 xl:grid-cols-3">
      <NumberField label="Maximum pages" value={value.max_pages} min={1} max={5000} onChange={(max_pages) => onChange({ max_pages })} />
      <NumberField label="Maximum crawl depth" hint="0 scans only the page you enter" value={value.max_depth} min={0} max={20} onChange={(max_depth) => onChange({ max_depth })} />
      <NumberField label="Request timeout" unit="sec" value={value.request_timeout} min={3} max={120} onChange={(request_timeout) => onChange({ request_timeout })} />
      <NumberField label="Concurrent requests" value={value.concurrent_requests} min={1} max={20} onChange={(concurrent_requests) => onChange({ concurrent_requests })} />
      <NumberField label="Crawl delay" unit="sec" step={0.1} hint="Pause between requests to one server" value={value.crawl_delay} min={0} max={30} onChange={(crawl_delay) => onChange({ crawl_delay })} />
      <NumberField label="Skip images smaller than" unit="px" value={value.min_dimension} min={0} max={2000} onChange={(min_dimension) => onChange({ min_dimension })} />
      <SelectField
        label="JavaScript rendering" value={value.render_mode}
        hint="Opens pages in a real browser. Slower, but finds more."
        onChange={(v) => onChange({ render_mode: v as RenderMode })}
        options={[
          { value: "auto", label: "Only when a page needs it" },
          { value: "always", label: "Every page" },
          { value: "never", label: "Off" },
        ]}
      />
      <SelectField
        label="Responsive images" value={value.srcset_mode}
        hint="Sites often publish one picture in many sizes."
        onChange={(v) => onChange({ srcset_mode: v as SrcsetMode })}
        options={[
          { value: "largest", label: "Largest size only" },
          { value: "all", label: "Every size" },
        ]}
      />
      <Toggle
        label="Find similar images" hint="Also marks resized copies as duplicates"
        checked={value.perceptual_detection} onChange={(perceptual_detection) => onChange({ perceptual_detection })}
      />
    </div>
  );
}

export function ScanForm({ compact }: { compact?: boolean }) {
  const router = useRouter();
  const toast = useToast();
  const { data: settings } = useSettings();
  const [url, setUrl] = useState("");
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [changes, setChanges] = useState<Partial<ScanOptions>>({});

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!url.trim() || busy) return;
    setBusy(true);
    const scan = await toast.attempt(() => api.createScan({ url: url.trim(), ...changes }));
    setBusy(false);
    if (scan) router.push(`/scanner?scan=${scan.id}`);
  };

  return (
    <Card className="p-4 sm:p-5">
      <form onSubmit={submit}>
        <label htmlFor="scan-url" className="mb-2 block font-medium">Website URL</label>
        <div className="flex flex-col gap-2.5 sm:flex-row">
          <div className="relative flex-1">
            <Globe className="pointer-events-none absolute left-3.5 top-1/2 size-[1.125rem] -translate-y-1/2 text-muted" />
            <input
              id="scan-url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://example.com"
              type="text" inputMode="url" autoComplete="url" autoCapitalize="none" autoCorrect="off" spellCheck={false}
              className="field min-h-12 pl-11 font-mono"
            />
          </div>
          <Button type="submit" tone="primary" busy={busy} disabled={!url.trim()} className="min-h-12 px-5">
            {!busy && <ScanSearch />} Scan website
          </Button>
        </div>
        {!compact && settings && (
          <>
            <Button tone="ghost" size="sm" className="-ml-3 mt-3" aria-expanded={open} onClick={() => setOpen(!open)}>
              <SlidersHorizontal /> Scan options
            </Button>
            <AnimatePresence initial={false}>
              {open && (
                <motion.div
                  initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }}
                  exit={{ height: 0, opacity: 0 }} className="-mx-1 overflow-hidden px-1"
                >
                  <div className="pb-1 pt-4">
                    <ScanControls value={{ ...settings, ...changes }} onChange={(patch) => setChanges({ ...changes, ...patch })} />
                  </div>
                </motion.div>
              )}
            </AnimatePresence>
          </>
        )}
      </form>
      <p className="mt-3 text-sm text-muted">
        Only scan websites you own or have permission to use. robots.txt is always respected.
      </p>
    </Card>
  );
}
