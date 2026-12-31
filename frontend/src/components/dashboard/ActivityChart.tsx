"use client";

import { useState } from "react";
import { count, plural } from "@/lib/format";
import type { Dashboard } from "@/types";

const day = (iso: string, options: Intl.DateTimeFormatOptions) =>
  new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-GB", { ...options, timeZone: "UTC" });

/** Round up to 1, 2 or 5 times a power of ten. */
function niceMax(value: number): number {
  const power = 10 ** Math.floor(Math.log10(Math.max(value, 1)));
  return [1, 2, 5, 10].map((n) => n * power).find((n) => n >= value) ?? value;
}

export function ActivityChart({ data }: { data: Dashboard["activity"] }) {
  const [active, setActive] = useState<number | null>(null);
  const max = niceMax(Math.max(...data.map((d) => d.images)));
  const shown = active === null ? null : data[active];
  return (
    <figure>
      <figcaption className="mb-3 flex min-h-6 items-baseline justify-between gap-3 text-sm text-muted">
        <span>Images found per day</span>
        {shown && (
          <span className="text-ink">
            {day(shown.date, { day: "numeric", month: "short" })}: {plural(shown.images, "image")}, {plural(shown.scans, "scan")}
          </span>
        )}
      </figcaption>
      <div aria-hidden className="relative h-44" onMouseLeave={() => setActive(null)}>
        {[1, 0.5, 0].map((line) => (
          <div key={line} className="absolute inset-x-0 border-t border-line" style={{ bottom: `${line * 100}%` }}>
            {line > 0 && max * line >= 1 && <span className="absolute left-0 top-1 font-mono text-xs text-muted">{count(max * line)}</span>}
          </div>
        ))}
        <div className="absolute inset-y-0 left-10 right-0 flex">
          {data.map((d, i) => (
            <div key={d.date} className="flex h-full flex-1 items-end justify-center px-px" onMouseEnter={() => setActive(i)} onClick={() => setActive(i)}>
              <div
                className="w-full max-w-6 rounded-t bg-accent transition-[height,opacity] duration-500"
                style={{ height: d.images ? `max(${(100 * d.images) / max}%, 3px)` : 0, opacity: active === null || active === i ? 1 : 0.45 }}
              />
            </div>
          ))}
        </div>
      </div>
      <div aria-hidden className="ml-10 mt-2 flex font-mono text-xs text-muted">
        {data.map((d, i) => <span key={d.date} className="flex-1 text-center">{(data.length - 1 - i) % 3 === 0 ? day(d.date, { day: "numeric" }) : ""}</span>)}
      </div>
      <table className="sr-only">
        <caption>Images found per day</caption>
        <thead><tr><th>Date</th><th>Images</th><th>Scans</th></tr></thead>
        <tbody>{data.map((d) => <tr key={d.date}><td>{d.date}</td><td>{d.images}</td><td>{d.scans}</td></tr>)}</tbody>
      </table>
    </figure>
  );
}
