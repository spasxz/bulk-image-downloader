"use client";

import { useRouter, useSearchParams } from "next/navigation";
import useSWR from "swr";
import { Gallery } from "@/components/gallery/Gallery";
import { ErrorNote, PageHeader, Skeleton } from "@/components/ui";
import { isScanning, useScanProgress } from "@/hooks/useApi";
import { useToast } from "@/hooks/useToast";
import { api } from "@/services/api";
import type { Scan } from "@/types";
import { ScanForm } from "./ScanForm";
import { ScanPanel } from "./ScanPanel";

export function ScannerView() {
  const router = useRouter();
  const toast = useToast();
  const id = Number(useSearchParams().get("scan")) || null;
  const { data: scan, error } = useSWR<Scan>(id ? `/scans/${id}` : null);
  const { data: progress, mutate } = useScanProgress(id);

  return (
    <>
      <PageHeader title="Scanner" />
      <div className="space-y-6">
        {/* A new scan starts with a fresh form */}
        <ScanForm key={id ?? "new"} />
        {id && error && <ErrorNote error={error} />}
        {id && !error && !(scan && progress) && <Skeleton className="h-52 rounded-2xl" />}
        {id && scan && progress && (
          <>
            <ScanPanel
              url={scan.url} progress={progress}
              onStop={async () => { await toast.attempt(() => api.stopScan(id)); await mutate(); }}
              onClear={() => router.push("/scanner")}
            />
            <Gallery key={id} scanId={id} scanning={isScanning(progress.status)} />
          </>
        )}
      </div>
    </>
  );
}
