"use client";

import { motion } from "framer-motion";
import { ArrowRight, Copy, Download, FileText, Globe, HardDrive, Images } from "lucide-react";
import Link from "next/link";
import { ActivityChart } from "@/components/dashboard/ActivityChart";
import { ScanForm } from "@/components/scanner/ScanForm";
import { Card, ErrorNote, PageHeader, Skeleton, StatusBadge } from "@/components/ui";
import { useDashboard, useHealth } from "@/hooks/useApi";
import { bytes, count, dateTime, displayUrl, plural } from "@/lib/format";

export default function DashboardPage() {
  const { data, error, mutate } = useDashboard();
  const { data: health } = useHealth();
  const stats = data && [
    { label: "Websites scanned", value: count(data.websites), icon: Globe },
    { label: "Pages discovered", value: count(data.pages), icon: FileText },
    { label: "Images found", value: count(data.images), icon: Images },
    { label: "Unique images", value: count(data.unique_images), icon: Copy },
    { label: "Downloads", value: count(data.downloads), icon: Download },
    { label: "Storage used", value: bytes(data.storage_bytes), icon: HardDrive },
  ];
  const system = health && [
    ["Database", health.database ? "Connected" : "Not connected", health.database],
    ["JavaScript rendering", { ready: "Ready", unavailable: "Unavailable", disabled: "Turned off" }[health.rendering], health.rendering !== "unavailable"],
    ["Free disk space", bytes(health.disk_free_bytes), health.disk_free_bytes > 1024 ** 3],
    ["Running now", `${plural(health.active_scans, "scan")}, ${plural(health.active_downloads, "ZIP", "ZIPs")}`, true],
  ] as const;

  return (
    <>
      <PageHeader title="Dashboard" />
      <div className="space-y-5">
        <ScanForm compact />
        {error && <ErrorNote error={error} onRetry={() => mutate()} />}

        <dl className="grid grid-cols-2 gap-3 md:grid-cols-3 2xl:grid-cols-6">
          {stats
            ? stats.map(({ label, value, icon: Icon }, i) => (
                <motion.div key={label} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.04 }}>
                  <Card className="p-4">
                    <dt className="flex items-center justify-between gap-2 text-sm text-muted">{label}<Icon className="size-4 shrink-0" /></dt>
                    <dd className="mt-2 font-display text-2xl font-semibold sm:text-3xl">{value}</dd>
                  </Card>
                </motion.div>
              ))
            : Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="h-24 rounded-2xl" />)}
        </dl>

        <div className="grid gap-5 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
          <Card className="p-5">
            <h2 className="mb-1 text-lg font-semibold">Activity, last 14 days</h2>
            {data ? <ActivityChart data={data.activity} /> : <Skeleton className="h-52" />}
          </Card>
          <Card className="p-5">
            <h2 className="mb-2 text-lg font-semibold">System status</h2>
            {system ? (
              <dl className="divide-y divide-line">
                {system.map(([label, value, ok]) => (
                  <div key={label} className="flex items-center justify-between gap-3 py-3">
                    <dt className="text-muted">{label}</dt>
                    <dd className={ok ? "" : "text-warn"}>{value}</dd>
                  </div>
                ))}
              </dl>
            ) : <Skeleton className="h-44" />}
            {health?.rendering_error && <p className="mt-2 break-words text-sm text-warn">{health.rendering_error}</p>}
          </Card>
        </div>

        <div className="grid gap-5 xl:grid-cols-2">
          <Recent title="Recent scans" href="/history" empty="Your scans will appear here." loading={!data}>
            {data?.recent_scans.map((scan) => (
              <Link key={scan.id} href={`/scanner?scan=${scan.id}`} className="flex items-center justify-between gap-4 px-5 py-3 transition-colors hover:bg-raised">
                <span className="min-w-0">
                  <span className="block truncate font-medium">{displayUrl(scan.url)}</span>
                  <span className="text-sm text-muted">{dateTime(scan.created_at)}, {plural(scan.images_found, "image")}</span>
                </span>
                <StatusBadge status={scan.status} />
              </Link>
            ))}
          </Recent>
          <Recent title="Recent downloads" href="/downloads" empty="ZIP files you create will appear here." loading={!data}>
            {data?.recent_downloads.map((job) => (
              <Link key={job.id} href="/downloads" className="flex items-center justify-between gap-4 px-5 py-3 transition-colors hover:bg-raised">
                <span className="min-w-0">
                  <span className="block truncate font-medium">{job.filename}</span>
                  <span className="block truncate text-sm text-muted">{displayUrl(job.website_url)}, {plural(job.total_images, "image")}{job.size_bytes > 0 && `, ${bytes(job.size_bytes)}`}</span>
                </span>
                <StatusBadge status={job.status} />
              </Link>
            ))}
          </Recent>
        </div>
      </div>
    </>
  );
}

function Recent({ title, href, empty, loading, children }: {
  title: string; href: string; empty: string; loading: boolean; children?: React.ReactNode[];
}) {
  return (
    <Card className="overflow-hidden">
      <div className="flex items-center justify-between px-5 py-3.5">
        <h2 className="text-lg font-semibold">{title}</h2>
        <Link href={href} className="flex min-h-9 items-center gap-1 text-sm text-muted hover:text-ink">View all <ArrowRight className="size-4" /></Link>
      </div>
      <div className="divide-y divide-line border-t border-line">
        {loading ? <Skeleton className="m-5 h-24" /> : children?.length ? children : <p className="px-5 py-8 text-muted">{empty}</p>}
      </div>
    </Card>
  );
}
