import { useSyncExternalStore } from "react";

export type Theme = "light" | "dark";
const KEY = "fortline-theme";
const listeners = new Set<() => void>();

function read(): Theme {
  // Light is the default; only an explicit saved choice switches to dark.
  try {
    return window.localStorage.getItem(KEY) === "dark" ? "dark" : "light";
  } catch {
    return "light";
  }
}

let current: Theme = typeof window === "undefined" ? "light" : read();

function apply(theme: Theme) {
  document.documentElement.dataset.theme = theme;
}

if (typeof document !== "undefined") apply(current);

export function setTheme(theme: Theme) {
  current = theme;
  apply(theme);
  try {
    window.localStorage.setItem(KEY, theme);
  } catch {
    /* storage blocked: the choice just won't persist */
  }
  listeners.forEach((fn) => fn());
}

export function useTheme() {
  const theme = useSyncExternalStore(
    (fn) => {
      listeners.add(fn);
      return () => listeners.delete(fn);
    },
    () => current,
    () => "light" as Theme,
  );
  return { theme, setTheme, toggle: () => setTheme(theme === "dark" ? "light" : "dark") };
}

/** Colours for SVG charts, which cannot read Tailwind classes. */
export const chartColors = (theme: Theme) =>
  theme === "dark"
    ? { grid: "rgba(255,255,255,.08)", tick: "#718887", tickStrong: "#a8bfba", bar: "#5de68f", warn: "#f2b61b", tipBg: "#102320", tipBorder: "rgba(255,255,255,.12)", tipText: "#e8efed" }
    : { grid: "rgba(15,40,35,.10)", tick: "#5b6f6b", tickStrong: "#3d524e", bar: "#1a9a5a", warn: "#d99a06", tipBg: "#ffffff", tipBorder: "rgba(15,40,35,.15)", tipText: "#0f1f1c" };
