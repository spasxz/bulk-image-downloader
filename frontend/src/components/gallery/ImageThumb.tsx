"use client";

import clsx from "clsx";
import { ImageOff } from "lucide-react";
import { useState } from "react";
import { thumbnailUrl } from "@/services/api";
import type { ImageAsset } from "@/types";

export function ImageThumb({ image, className }: { image: ImageAsset; className?: string }) {
  const [broken, setBroken] = useState(false);
  const missing = image.status !== "ok" || broken;
  return (
    <span className={clsx("flex items-center justify-center overflow-hidden", missing ? "bg-raised" : "checker", className)}>
      {missing ? (
        <span className="flex flex-col items-center gap-1.5 px-2 text-center text-xs text-muted">
          <ImageOff className="size-5" />
          {image.status === "failed" ? "Failed" : image.status === "pending" ? "Not fetched yet" : "No preview"}
        </span>
      ) : (
        <img
          src={thumbnailUrl(image.id)} alt={image.alt ?? ""} loading="lazy" decoding="async"
          onError={() => setBroken(true)} className="size-full object-contain"
        />
      )}
    </span>
  );
}
