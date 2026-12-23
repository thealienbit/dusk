import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { api } from "./api";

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

/** This browser's copy of the theme, used only to draw the first frame before the server answers. */
function cached(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const [theme, setMode] = useState<"light" | "dark">(() =>
    cached("dusk-theme") === "dark" ? "dark" : "light"
  );
  const [darkTheme, setDarkTheme] = useState<DarkTheme>(() =>
    cached("dusk-dark-theme") === "dark" ? "dark" : "dim"
  );

  // The server keeps the theme for every address Dusk is opened on. Until its answer arrives
  // the browser's copy is shown; a choice made meanwhile wins over the server's.
  const [loaded, setLoaded] = useState(false);
  const serverRef = useRef<{ theme: string | null; dark_theme: string | null }>({
    theme: null,
    dark_theme: null,
  });
  const changedRef = useRef(false);
  useEffect(() => {
    let cancelled = false;
    api
      .getSettings()
      .then((res) => {
        if (cancelled) return;
        const saved = res.appearance ?? { theme: null, dark_theme: null };
        serverRef.current = saved;
        if (!changedRef.current) {
          if (saved.theme) setMode(saved.theme);
          if (saved.dark_theme) setDarkTheme(saved.dark_theme);
        }
        setLoaded(true);
      })
      .catch(() => {
        // offline: keep this browser's copy and do not save
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // Save a change, and on the first load send this browser's theme if the server has none.
  useEffect(() => {
    if (!loaded) return;
    const server = serverRef.current;
    if (server.theme === theme && server.dark_theme === darkTheme) return;
    serverRef.current = { theme, dark_theme: darkTheme };
    api.saveAppearance({ theme, dark_theme: darkTheme }).catch(() => {
      // the next change saves again
    });
  }, [loaded, theme, darkTheme]);

  // The colours of each theme are in index.css
  useLayoutEffect(() => {
    const classes = document.documentElement.classList;
    classes.toggle("dark", theme === "dark");
    classes.toggle("dim", theme === "dark" && darkTheme === "dim");
    try {
      localStorage.setItem("dusk-theme", theme);
      localStorage.setItem("dusk-dark-theme", darkTheme);
    } catch {
      // the copy is only for the first frame
    }
  }, [theme, darkTheme]);

  const setTheme = useCallback((name: ThemeName) => {
    changedRef.current = true;
    setMode(name === "light" ? "light" : "dark");
    if (name !== "light") setDarkTheme(name);
  }, []);
  const toggle = useCallback(() => {
    changedRef.current = true;
    setMode((prev) => (prev === "light" ? "dark" : "light"));
  }, []);

  const value = useMemo(
    () => ({ theme, themeName: theme === "light" ? theme : darkTheme, setTheme, toggle }),
    [theme, darkTheme, setTheme, toggle]
  );
  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme() {
  return useContext(ThemeContext);
}
