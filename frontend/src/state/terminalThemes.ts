import type { ITheme } from "@xterm/xterm";
import type { ThemeName } from "../theme";

// Programs that use the terminal's own 16 colours take them from here. Programs that send exact
// colours, such as Neovim with most colour schemes, are not affected.
const DIM_THEME = {
  background: "#1b1b1d",
  foreground: "#b4b6bd",
  cursor: "#c0c2c8",
  cursorAccent: "#1b1b1d",
  selectionBackground: "rgba(255, 255, 255, 0.14)",
  black: "#2a2a2e",
  red: "#d9747c",
  green: "#7fbd96",
  yellow: "#cdb07a",
  blue: "#86a5e8",
  magenta: "#b297da",
  cyan: "#72bac5",
  white: "#b4b6bd",
  brightBlack: "#7d818c",
  brightRed: "#e08d94",
  brightGreen: "#94cba8",
  brightYellow: "#d8c08f",
  brightBlue: "#9ab4ec",
  brightMagenta: "#c1abe2",
  brightCyan: "#8cc8d1",
  brightWhite: "#cbccd1",
} satisfies ITheme;

const DARK_THEME = {
  ...DIM_THEME,
  background: "#0a0a0a",
  foreground: "#a9acb5",
  cursor: "#b8bbc3",
  cursorAccent: "#0a0a0a",
  black: "#1a1b1e",
  white: "#a9acb5",
  brightBlack: "#6f737e",
  brightWhite: "#c2c4cb",
} satisfies ITheme;

const LIGHT_THEME = {
  background: "#ffffff",
  foreground: "#32363e",
  cursor: "#32363e",
  cursorAccent: "#ffffff",
  selectionBackground: "rgba(23, 23, 23, 0.14)",
  black: "#2e3138",
  red: "#c93b47",
  green: "#257a4a",
  yellow: "#a37316",
  blue: "#2e5ec9",
  magenta: "#7e3ec2",
  cyan: "#197c8c",
  white: "#d4d4d8",
  brightBlack: "#717682",
  brightRed: "#dc4c58",
  brightGreen: "#2f945b",
  brightYellow: "#bd8820",
  brightBlue: "#3f70db",
  brightMagenta: "#9352d6",
  brightCyan: "#2492a3",
  brightWhite: "#f4f4f5",
} satisfies ITheme;

export const TERMINAL_THEMES = { light: LIGHT_THEME, dim: DIM_THEME, dark: DARK_THEME } satisfies Record<
  ThemeName,
  ITheme
>;

/** "#1b1b1d" as a terminal reports a colour: "rgb:1b1b/1b1b/1d1d". */
export function oscColor(hex: string): string {
  const parts = [1, 3, 5].map((at) => hex.slice(at, at + 2).repeat(2));
  return `rgb:${parts.join("/")}`;
}
