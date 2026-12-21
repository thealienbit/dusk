import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, type DuskSettings, type NeovimStatusInfo } from "./api";

const FALLBACK_SETTINGS: DuskSettings = {
  version: 1,
  editor: {
    code_editor: "codemirror",
    neovim_enabled: false,
    neovim_binary: "",
    neovim_config_mode: "default",
    neovim_appname: "",
    neovim_config_path: "",
    neovim_restore_session: true,
    terminal_font_family:
      '"JetBrains Mono", "JetBrainsMono Nerd Font", "AdwaitaMono Nerd Font", "Symbols Nerd Font Mono", "MesloLGS NF", "SF Mono", Menlo, Monaco, Consolas, monospace',
    terminal_font_size: 13,
  },
  defaults: {
    agent_preset: "agy",
  },
};

interface SettingsContextValue {
  settings: DuskSettings;
  neovim: NeovimStatusInfo;
  duskHome: string;
  version: string;
  loading: boolean;
  saveSettings: (updates: Partial<DuskSettings>) => Promise<DuskSettings>;
  reloadSettings: () => Promise<void>;
}

const SettingsContext = createContext<SettingsContextValue>({
  settings: FALLBACK_SETTINGS,
  neovim: { available: false, binary: null, version: null },
  duskHome: "~/.dusk",
  version: "0.1.0",
  loading: false,
  saveSettings: async () => FALLBACK_SETTINGS,
  reloadSettings: async () => {},
});

export function SettingsProvider({ children }: { children: React.ReactNode }) {
  const [settings, setSettings] = useState<DuskSettings>(FALLBACK_SETTINGS);
  const [neovim, setNeovim] = useState<NeovimStatusInfo>({
    available: false,
    binary: null,
    version: null,
  });
  const [duskHome, setDuskHome] = useState("~/.dusk");
  const [version, setVersion] = useState("0.1.0");
  const [loading, setLoading] = useState(true);

  const reloadSettings = useCallback(async () => {
    try {
      const res = await api.getSettings();
      setSettings(res.settings);
      setNeovim(res.neovim);
      setDuskHome(res.dusk_home);
      setVersion(res.version);
    } catch {
      // keep defaults if offline
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void reloadSettings();
  }, [reloadSettings]);

  const saveSettings = useCallback(async (updates: Partial<DuskSettings>) => {
    const res = await api.updateSettings(updates);
    setSettings(res.settings);
    setNeovim(res.neovim);
    setDuskHome(res.dusk_home);
    setVersion(res.version);
    return res.settings;
  }, []);

  return (
    <SettingsContext.Provider
      value={{
        settings,
        neovim,
        duskHome,
        version,
        loading,
        saveSettings,
        reloadSettings,
      }}
    >
      {children}
    </SettingsContext.Provider>
  );
}

export function useSettings() {
  return useContext(SettingsContext);
}
