"use client";

import clsx from "clsx";
import { Check, Eye } from "lucide-react";
import { memo } from "react";
import { bytes, categoryLabel, displayUrl } from "@/lib/format";
import type { ImageAsset } from "@/types";
import { ImageThumb } from "./ImageThumb";

interface Props {
  image: ImageAsset;
  number: number;
  view: "grid" | "list";
  selected: boolean;
  onToggle: (id: number) => void;
  onPreview: (id: number) => void;
}

function SelectBox({ image, selected, onToggle, className }: Pick<Props, "image" | "selected" | "onToggle"> & { className?: string }) {
  return (
    <label className={clsx("flex size-11 cursor-pointer items-center justify-center", className)}>
      <input
        type="checkbox" checked={selected} onChange={() => onToggle(image.id)} className="peer sr-only"
        aria-label={`Select ${image.filename}`}
      />
      <span className="flex size-6 items-center justify-center rounded-md border-2 border-white/80 bg-black/45 text-transparent transition-colors peer-checked:border-accent peer-checked:bg-accent peer-checked:text-accent-ink peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-accent">
        <Check className="size-4" strokeWidth={3} />
      </span>
    </label>
  );
}

const facts = (image: ImageAsset) => ({
  format: (image.format ?? "?").toUpperCase(),
  dimensions: image.width && image.height ? `${image.width}×${image.height}` : "Size unknown",
  size: image.size_bytes ? bytes(image.size_bytes) : "",
});

export const ImageItem = memo(function ImageItem({ image, number, view, selected, onToggle, onPreview }: Props) {
  const { format, dimensions, size } = facts(image);
  const duplicate = image.is_duplicate && (
    <span className="rounded bg-raised px-1.5 py-0.5 text-xs text-warn">
      {image.duplicate_type === "similar" ? "Similar" : "Duplicate"}
    </span>
  );
  const source = (
    <a
      href={image.source_page} target="_blank" rel="noreferrer" title={image.source_page}
      className="block truncate text-sm text-muted hover:text-ink"
    >
      {displayUrl(image.source_page)}
    </a>
  );

  if (view === "list") {
    return (
      <li className={clsx("flex items-center gap-2 border-b border-line pr-3 transition-colors [contain-intrinsic-size:auto_76px] [content-visibility:auto] sm:gap-4", selected && "bg-accent-soft")}>
        <SelectBox image={image} selected={selected} onToggle={onToggle} />
        <button type="button" onClick={() => onPreview(image.id)} aria-label={`Preview ${image.filename}`} className="my-2 shrink-0">
          <ImageThumb image={image} className="size-15 rounded-lg" />
        </button>
        <div className="min-w-0 flex-1">
          <p className="truncate font-medium" title={image.filename}>{image.filename}</p>
          <p className="truncate font-mono text-xs text-muted sm:hidden">{format} {dimensions} {size}</p>
          {image.error ? <p className="truncate text-sm text-bad">{image.error}</p> : source}
        </div>
        {duplicate}
        <span className="hidden w-24 text-sm text-muted md:block">{categoryLabel(image.category)}</span>
        <span className="hidden w-12 font-mono text-sm sm:block">{format}</span>
        <span className="hidden w-28 text-right font-mono text-sm sm:block">{dimensions}</span>
        <span className="hidden w-20 text-right font-mono text-sm sm:block">{size}</span>
      </li>
    );
  }

  return (
    <li
      className={clsx(
        "group relative overflow-hidden rounded-xl border bg-surface transition-[border-color,box-shadow] duration-150 [contain-intrinsic-size:auto_260px] [content-visibility:auto]",
        selected ? "border-accent shadow-[0_0_0_1px_var(--accent)]" : "border-line hover:border-muted",
      )}
    >
      <button type="button" onClick={() => onPreview(image.id)} aria-label={`Preview ${image.filename}`} className="relative block w-full">
        <ImageThumb image={image} className="aspect-[4/3] w-full" />
        <span className="absolute inset-0 flex items-center justify-center bg-black/40 opacity-0 transition-opacity group-hover:opacity-100">
          <Eye className="size-6 text-white" />
        </span>
      </button>
      <SelectBox image={image} selected={selected} onToggle={onToggle} className="absolute left-0 top-0" />
      {/* Frame number, as printed along the edge of a contact sheet */}
      <span aria-hidden className="absolute right-2 top-2 rounded bg-black/60 px-1.5 py-0.5 font-mono text-xs text-white">{number}</span>
      <div className="p-3">
        <p className="truncate text-[0.9375rem] font-medium" title={image.filename}>{image.filename}</p>
        <p className="mt-0.5 flex flex-wrap gap-x-2 font-mono text-xs leading-5 text-muted">
          <span className="text-ink">{format}</span><span>{dimensions}</span><span>{size}</span>
        </p>
        {image.error ? <p className="truncate text-sm text-bad" title={image.error}>{image.error}</p> : source}
        <p className="mt-1.5 flex items-center justify-between gap-2 text-xs text-muted">{categoryLabel(image.category)}{duplicate}</p>
      </div>
    </li>
  );
});
