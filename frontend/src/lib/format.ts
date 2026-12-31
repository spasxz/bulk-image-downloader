import type { Category } from "@/types";

const units = ["B", "KB", "MB", "GB", "TB"];

export function bytes(value: number): string {
  if (!value) return "0 B";
  const power = Math.min(Math.floor(Math.log(value) / Math.log(1024)), units.length - 1);
  const scaled = value / 1024 ** power;
  return `${scaled.toFixed(power === 0 || scaled >= 100 ? 0 : 1)} ${units[power]}`;
}

export const count = (value: number) => value.toLocaleString("en-US");

export const plural = (value: number, one: string, many = `${one}s`) =>
  `${count(value)} ${value === 1 ? one : many}`;

export const dateTime = (iso: string) =>
  new Date(iso).toLocaleString("en-GB", {
    day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit",
  });

export function displayUrl(url: string): string {
  try {
    const { host, pathname, search } = new URL(url);
    let path = pathname + search;
    try {
      path = decodeURI(path);
    } catch {
      // keep the encoded form
    }
    return host.replace(/^www\./, "") + (path === "/" ? "" : path);
  } catch {
    return url;
  }
}

export const categories: { value: Category; label: string }[] = [
  { value: "product", label: "Product" },
  { value: "banner", label: "Banner" },
  { value: "gallery", label: "Gallery" },
  { value: "logo", label: "Logo" },
  { value: "background", label: "Background" },
  { value: "blog", label: "Blog" },
  { value: "other", label: "Other" },
];

export const categoryLabel = (value: Category) =>
  categories.find((c) => c.value === value)?.label ?? value;

export const formats = ["jpg", "png", "webp", "gif", "svg", "avif"];
