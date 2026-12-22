import React, { createContext, useCallback, useContext, useLayoutEffect, useMemo, useState } from "react";

export type DarkTheme = "dim" | "dark";
export type ThemeName = "light" | DarkTheme;

interface ThemeContextValue {
  /** Whether the page is light or dark, for anything that only has those two looks. */
  theme: "light" | "dark";
  /** The exact theme. */
  themeName: ThemeName;
  setTheme: (name: ThemeName) => void;
  /** Switch between light and the dark theme used last. */
  toggle: () => void;
}

const ThemeContext = createContext<ThemeContextValue>({
  theme: "light",
  themeName: "light",
  setTheme: () => {},
  toggle: () => {},
});

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const [theme, setMode] = useState<"light" | "dark">(() =>
    localStorage.getItem("dusk-theme") === "dark" ? "dark" : "light"
  );
  const [darkTheme, setDarkTheme] = useState<DarkTheme>(() =>
    localStorage.getItem("dusk-dark-theme") === "dark" ? "dark" : "dim"
  );

  // The colours of each theme are in index.css
  useLayoutEffect(() => {
    const classes = document.documentElement.classList;
    classes.toggle("dark", theme === "dark");
    classes.toggle("dim", theme === "dark" && darkTheme === "dim");
    localStorage.setItem("dusk-theme", theme);
    localStorage.setItem("dusk-dark-theme", darkTheme);
  }, [theme, darkTheme]);

  const setTheme = useCallback((name: ThemeName) => {
    setMode(name === "light" ? "light" : "dark");
    if (name !== "light") setDarkTheme(name);
  }, []);
  const toggle = useCallback(() => setMode((prev) => (prev === "light" ? "dark" : "light")), []);

  const value = useMemo(
    () => ({ theme, themeName: theme === "light" ? theme : darkTheme, setTheme, toggle }),
    [theme, darkTheme, setTheme, toggle]
  );
  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme() {
  return useContext(ThemeContext);
}
