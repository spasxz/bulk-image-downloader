"use client";

import { ChevronLeft, ChevronRight, Download, ExternalLink, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Button, buttonClass, Dialog, SelectField } from "@/components/ui";
import { bytes, categories, displayUrl } from "@/lib/format";
import { contentUrl, thumbnailUrl } from "@/services/api";
import type { Category, ImageAsset } from "@/types";

export function PreviewDialog({ image, selected, onToggle, onMove, onCategory, onDelete, onClose }: {
  image: ImageAsset; selected: boolean; onToggle: () => void;
  onMove: (step: 1 | -1) => void; onCategory: (category: Category) => void;
  onDelete?: () => void; onClose: () => void;
}) {
  // The original may have left the cache; then the preview is the best there is.
  const [source, setSource] = useState<"original" | "thumbnail" | "none">("original");
  useEffect(() => setSource("original"), [image.id]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.target as HTMLElement).tagName === "SELECT") return;
      if (event.key === "ArrowRight") onMove(1);
      if (event.key === "ArrowLeft") onMove(-1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onMove]);

  const details: [string, React.ReactNode][] = [
    ["Format", (image.format ?? "Unknown").toUpperCase()],
    ["Dimensions", image.width && image.height ? `${image.width} × ${image.height} px` : "Unknown"],
    ["File size", image.size_bytes ? bytes(image.size_bytes) : "Unknown"],
    ["Source page", <a key="p" href={image.source_page} target="_blank" rel="noreferrer" className="break-all underline underline-offset-2 hover:text-accent">{displayUrl(image.source_page)}</a>],
  ];
  if (image.alt) details.push(["Alt text", image.alt]);
  if (image.is_duplicate) {
    details.push(["Duplicate", image.duplicate_type === "similar" ? "Looks like another image in this scan" : "Same file as another image in this scan"]);
  }
  if (image.error) details.push(["Error", image.error]);

  return (
    <Dialog title={image.filename} onClose={onClose} wide>
      <div className="lg:grid lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="checker relative flex h-[46dvh] items-center justify-center lg:h-[74dvh]">
          {image.status === "ok" && source !== "none" ? (
            <img
              key={`${image.id}-${source}`} alt={image.alt ?? image.filename}
              src={source === "original" ? contentUrl(image.id) : thumbnailUrl(image.id)}
              onError={() => setSource(source === "original" ? "thumbnail" : "none")}
              className="max-h-full max-w-full object-contain"
            />
          ) : (
            <p className="rounded-lg bg-surface px-4 py-2 text-muted">No preview available</p>
          )}
          <Button aria-label="Previous image" onClick={() => onMove(-1)} className="absolute left-3 top-1/2 aspect-square -translate-y-1/2 px-0!"><ChevronLeft /></Button>
          <Button aria-label="Next image" onClick={() => onMove(1)} className="absolute right-3 top-1/2 aspect-square -translate-y-1/2 px-0!"><ChevronRight /></Button>
        </div>
        <div className="flex flex-col gap-4 p-5">
          <dl className="space-y-3">
            {details.map(([label, value]) => (
              <div key={label}><dt className="text-sm text-muted">{label}</dt><dd className="break-words">{value}</dd></div>
            ))}
          </dl>
          <SelectField label="Category" value={image.category} options={categories} onChange={(v) => onCategory(v as Category)} />
          <Button tone={selected ? "plain" : "primary"} onClick={onToggle}>{selected ? "Remove from selection" : "Select image"}</Button>
          <div className="grid grid-cols-2 gap-2">
            {source === "original" && image.status === "ok" ? (
              <a href={contentUrl(image.id)} download={image.filename} className={buttonClass()}><Download /> Save</a>
            ) : (
              <span />
            )}
            <a href={image.url} target="_blank" rel="noreferrer" className={buttonClass()}><ExternalLink /> Original</a>
          </div>
          {onDelete && <Button tone="ghost" onClick={onDelete}><Trash2 /> Remove from results</Button>}
        </div>
      </div>
    </Dialog>
  );
}
