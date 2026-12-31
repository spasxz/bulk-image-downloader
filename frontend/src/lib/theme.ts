import type { Theme } from "@/types";

const KEY = "theme";

/** Runs before first paint. The database is the source of truth; this copy avoids a flash. */
export const themeScript = `(function(){try{var t=localStorage.getItem("${KEY}")||"dark";
if(t==="system")t=matchMedia("(prefers-color-scheme: light)").matches?"light":"dark";
document.documentElement.dataset.theme=t}catch(e){}})()`;

export function applyTheme(theme: Theme) {
  try {
    localStorage.setItem(KEY, theme);
  } catch {
    // private mode: the theme still applies to this page
  }
  const light = matchMedia("(prefers-color-scheme: light)").matches;
  document.documentElement.dataset.theme = theme === "system" ? (light ? "light" : "dark") : theme;
}
