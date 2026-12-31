"use client";

import clsx from "clsx";
import { Monitor, Moon, Sun } from "lucide-react";
import { useState } from "react";
import useSWR from "swr";
import { ScanControls } from "@/components/scanner/ScanForm";
import { Button, Card, ErrorNote, NumberField, PageHeader, Skeleton, Toggle } from "@/components/ui";
import { useSettings } from "@/hooks/useApi";
import { useToast } from "@/hooks/useToast";
import { bytes } from "@/lib/format";
import { api } from "@/services/api";
import type { Settings, Storage, Theme } from "@/types";

const themes: { value: Theme; label: string; icon: typeof Sun }[] = [
  { value: "dark", label: "Dark", icon: Moon },
  { value: "light", label: "Light", icon: Sun },
  { value: "system", label: "System", icon: Monitor },
];

export default function SettingsPage() {
  const toast = useToast();
  const { data: saved, error, mutate } = useSettings();
  const { data: storage, mutate: mutateStorage } = useSWR<Storage>("/storage");
  const [changes, setChanges] = useState<Partial<Settings>>({});
  const [busy, setBusy] = useState(false);
  const [cleaning, setCleaning] = useState(false);

  if (error && !saved) return <ErrorNote error={error} onRetry={() => mutate()} />;
  if (!saved) return <Skeleton className="h-96 rounded-2xl" />;

  const value = { ...saved, ...changes };
  const set = (patch: Partial<Settings>) => setChanges((current) => ({ ...current, ...patch }));
  const dirty = (Object.keys(changes) as (keyof Settings)[]).some((key) => changes[key] !== saved[key]);

  const save = async () => {
    setBusy(true);
    const result = await toast.attempt(() => api.saveSettings(changes), "Settings saved.");
    if (result) { await mutate(result, { revalidate: false }); setChanges({}); }
    setBusy(false);
  };
  const setTheme = async (theme: Theme) => {
    const result = await toast.attempt(() => api.saveSettings({ theme }));
    if (result) await mutate(result, { revalidate: false });
  };
  const clean = async () => {
    setCleaning(true);
    await toast.attempt(api.cleanStorage, (r) => `Freed ${bytes(r.freed_bytes)}.`);
    await mutateStorage();
    setCleaning(false);
  };

  return (
    <>
      <PageHeader title="Settings" />
      <div className="max-w-5xl space-y-5">
        <Section title="Theme">
          <div role="radiogroup" aria-label="Theme" className="grid grid-cols-3 gap-2 sm:max-w-md">
            {themes.map(({ value: theme, label, icon: Icon }) => (
              <button
                key={theme} type="button" role="radio" aria-checked={saved.theme === theme} onClick={() => setTheme(theme)}
                className={clsx("flex min-h-12 items-center justify-center gap-2 rounded-[0.625rem] border transition-colors", saved.theme === theme ? "border-accent bg-accent-soft" : "border-line hover:bg-raised")}
              >
                <Icon className="size-4" /> {label}
              </button>
            ))}
          </div>
        </Section>

        <Section title="Scanning"><ScanControls value={value} onChange={set} /></Section>

        <Section title="Downloads">
          <div className="grid gap-x-5 gap-y-4 sm:grid-cols-2">
            <div>
              <label htmlFor="zip" className="mb-1.5 block text-sm font-medium">Default ZIP filename</label>
              <input id="zip" className="field font-mono" maxLength={120} value={value.zip_filename} onChange={(e) => set({ zip_filename: e.target.value })} />
            </div>
            <NumberField label="Keep archives for" unit="days" hint="0 keeps them until you delete them" value={value.archive_retention_days} min={0} max={365} onChange={(archive_retention_days) => set({ archive_retention_days })} />
            <Toggle label="Include duplicates" checked={value.include_duplicates} onChange={(include_duplicates) => set({ include_duplicates })} />
            <Toggle label="Organize by category" checked={value.organize_by_category} onChange={(organize_by_category) => set({ organize_by_category })} />
          </div>
        </Section>

        <Section title="Storage">
          <div className="grid gap-x-5 gap-y-4 sm:grid-cols-2">
            <NumberField label="Maximum archive size" unit="MB" value={value.max_archive_mb} min={10} max={200000} onChange={(max_archive_mb) => set({ max_archive_mb })} />
            <NumberField label="Image cache limit" unit="MB" hint="Originals kept after a scan so ZIPs are quick to build" value={value.max_cache_mb} min={0} max={1000000} onChange={(max_cache_mb) => set({ max_cache_mb })} />
            <Toggle label="Automatic cleanup" hint="Deletes expired archives and old temporary files" checked={value.auto_cleanup} onChange={(auto_cleanup) => set({ auto_cleanup })} />
          </div>
          {storage && (
            <div className="mt-5 flex flex-wrap items-end justify-between gap-4 border-t border-line pt-5">
              <dl className="flex flex-wrap gap-x-8 gap-y-3">
                {([["Image cache", storage.cache_bytes], ["ZIP archives", storage.archive_bytes], ["Temporary files", storage.tmp_bytes], ["Free on disk", storage.disk_free_bytes]] as const).map(([label, size]) => (
                  <div key={label}><dt className="text-sm text-muted">{label}</dt><dd className="font-mono text-lg">{bytes(size)}</dd></div>
                ))}
              </dl>
              <Button busy={cleaning} onClick={clean} title="Empties the image cache and removes expired files. Results and valid archives stay.">Clean up now</Button>
            </div>
          )}
        </Section>

        {dirty && (
          <div className="sticky bottom-[calc(4.75rem+env(safe-area-inset-bottom))] z-20 flex items-center justify-between gap-3 rounded-2xl border border-line bg-raised p-2.5 pl-5 shadow-2xl lg:bottom-5">
            <span>Unsaved changes</span>
            <div className="flex gap-2">
              <Button tone="ghost" onClick={() => setChanges({})}>Discard</Button>
              <Button tone="primary" busy={busy} onClick={save}>Save settings</Button>
            </div>
          </div>
        )}
      </div>
    </>
  );
}

const Section = ({ title, children }: { title: string; children: React.ReactNode }) => (
  <Card className="p-5">
    <h2 className="mb-4 text-lg font-semibold">{title}</h2>
    {children}
  </Card>
);
