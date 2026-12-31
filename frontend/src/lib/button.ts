import clsx from "clsx";

export type ButtonTone = "primary" | "plain" | "ghost" | "danger";
export type ButtonSize = "md" | "sm";

/** Shared by <Button> and by links that look like buttons. */
export const buttonClass = (tone: ButtonTone = "plain", size: ButtonSize = "md") =>
  clsx(
    "inline-flex shrink-0 items-center justify-center gap-2 whitespace-nowrap rounded-[0.625rem] font-medium transition-colors duration-150 disabled:cursor-not-allowed disabled:opacity-45 [&_svg]:size-4 [&_svg]:shrink-0",
    size === "md" ? "min-h-11 px-4 text-[0.9375rem]" : "min-h-9 px-3 text-sm",
    tone === "primary" && "bg-accent text-accent-ink hover:not-disabled:brightness-110",
    tone === "plain" && "border border-line bg-surface hover:not-disabled:bg-raised",
    tone === "ghost" && "text-muted hover:not-disabled:bg-raised hover:not-disabled:text-ink",
    tone === "danger" && "border border-line bg-surface text-bad hover:not-disabled:bg-raised",
  );
