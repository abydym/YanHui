import type { CSSProperties } from "react";

const base = {
  paper: "#ffffff",
  rail: "#f6f7fb",
  ink: "#1b253c",
  quiet: "#636f86",
  line: "#e7ebf3",
  accent: "#4156bf",
  selected: "#eaf0ff",
  wash: "#f5f7ff",
  primary: "#455bd0",
  onPrimary: "#ffffff",
  star: "#b5740d",
  veil: "rgba(18,28,54,.30)",
  shadow: "rgba(38,53,102,.12)",
  heading: "#233668",
  sky: "#f1f6ff",
  mountain: "#4964ac",
  sun: "#ffcca1",
  font: '"Segoe UI","PingFang SC","Microsoft YaHei UI",sans-serif',
  radius: "10px",
};
type Palette = typeof base;
type Theme = { id: string; name: string; light: Palette; dark: Palette };
export const themes: Theme[] = [
  {
    id: "indigo",
    name: "青岚",
    light: base,
    dark: {
      ...base,
      paper: "#191d28",
      rail: "#131722",
      ink: "#e6ebfa",
      quiet: "#a4b1cc",
      line: "#303749",
      accent: "#a8b9ff",
      selected: "#2b375b",
      wash: "#202a42",
      primary: "#485fd1",
      star: "#ffca71",
      heading: "#d5e0ff",
      sky: "#111a32",
      mountain: "#839ff3",
      sun: "#f6c3aa",
      veil: "rgba(0,0,0,.55)",
    },
  },
];
export const modes = { system: "跟随系统", light: "浅色", dark: "深色" };
export type Appearance = { theme: string; mode: keyof typeof modes };
export const defaults: Appearance = { theme: themes[0].id, mode: "system" };
export function variables(
  pref: Appearance,
  systemDark: boolean,
): CSSProperties {
  const theme = themes.find((t) => t.id === pref.theme) ?? themes[0];
  const scheme =
    pref.mode === "system" ? (systemDark ? "dark" : "light") : pref.mode;
  return {
    colorScheme: scheme,
    ...Object.fromEntries(
      Object.entries(theme[scheme]).map(([key, value]) => ["--" + key, value]),
    ),
  };
}
