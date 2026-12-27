import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  ArrowLeft,
  Check,
  AppWindow,
  Code2,
  FolderOpen,
  Moon,
  Save,
  Sun,
  Terminal,
} from "lucide-react";
import {
  api,
  type CodeEditorChoice,
  type DuskSettings,
  type EditorStatusInfo,
  type NeovimConfigMode,
  type TerminalPreset,
} from "../api";
import { PhoneSettings } from "../components/phone/PhoneSettings";
import { useSettings } from "../settings";
import { rememberPreset } from "../state/agentSessions";
import { usePhoneLayout } from "../state/phoneLayout";
import { useTheme, type ThemeName } from "../theme";

const CODE_EDITORS: Array<{
  id: CodeEditorChoice;
  label: string;
  desc: string;
  icon: typeof Code2;
}> = [
  {
    id: "codemirror",
    label: "CodeMirror",
    desc: "Lightweight, read-only viewer with a file explorer, search, git changes, and split or inline diffs.",
    icon: Code2,
  },
  {
    id: "neovim",
    label: "Neovim",
    desc: "Fills the Code view with Neovim, using your own plugins, LSPs, and git tooling.",
    icon: Terminal,
  },
  {
    id: "vscode",
    label: "VS Code",
    desc: "Fills the Code view with VS Code, with extensions, debugger and terminal. Needs code-server.",
    icon: AppWindow,
  },
];

const CONFIG_MODES: Array<{
  id: NeovimConfigMode;
  title: string;
  desc: string;
}> = [
  {
    id: "default",
    title: "Default (~/.config/nvim)",
    desc: "Use your standard Neovim configuration as-is.",
  },
  {
    id: "appname",
    title: "Named profile (NVIM_APPNAME)",
    desc: "Load a specific profile under ~/.config/<appname> (e.g. nvim-dusk, LazyVim).",
  },
  {
    id: "custom_init",
    title: "Custom config path / init.lua",
    desc: "Point directly to a custom Neovim config directory or init.lua file.",
  },
  {
    id: "clean",
    title: "Clean (nvim --clean)",
    desc: "Start minimal Neovim with zero plugins or user config.",
  },
];

const THEMES: { name: ThemeName; label: string; hint: string; swatch: string }[] = [
  { name: "light", label: "Light", hint: "Dark text on white.", swatch: "border-[#d4d4d4] bg-white text-[#171717]" },
  { name: "dim", label: "Dim", hint: "Soft text on dark grey. Easiest on the eyes at night.", swatch: "border-[#45454a] bg-[#1b1b1d] text-[#c9c7c2]" },
  { name: "dark", label: "Dark", hint: "Soft text on near-black.", swatch: "border-[#404040] bg-[#0a0a0a] text-[#c2c0bb]" },
];

/** Which program was found, or how to get it. */
function EditorStatus({
  status,
  detected,
  children,
}: {
  status: EditorStatusInfo;
  detected: string;
  children: React.ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-lg border border-neutral-200/80 bg-neutral-50 px-3 py-2 text-xs dark:border-neutral-800 dark:bg-neutral-950">
      <span
        className={`h-2 w-2 shrink-0 rounded-full ${status.available ? "bg-emerald-500" : "bg-amber-500"}`}
      />
      {status.available ? (
        <>
          <span className="font-mono font-medium text-neutral-800 dark:text-neutral-200">
            {status.version || detected}
          </span>
          <span className="font-mono text-[11px] text-neutral-400">{status.binary}</span>
        </>
      ) : (
        <span className="min-w-0 flex-1 text-amber-700 dark:text-amber-300">{children}</span>
      )}
    </div>
  );
}

export function SettingsPage() {
  return usePhoneLayout() ? <PhoneSettings /> : <FullSettings />;
}

function FullSettings() {
  const navigate = useNavigate();
  const { theme, themeName, setTheme, toggle } = useTheme();
  const { settings, neovim, vscode, duskHome, version, saveSettings } = useSettings();

  const [draft, setDraft] = useState<DuskSettings>(settings);
  const [presets, setPresets] = useState<TerminalPreset[]>([]);
  const [picking, setPicking] = useState(false);
  const [saving, setSaving] = useState(false);
  const [savedToast, setSavedToast] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setDraft(settings);
  }, [settings]);

  useEffect(() => {
    api
      .terminalPresets()
      .then((res) => setPresets(res.presets))
      .catch(() => {});
  }, []);

  const updateEditor = (patch: Partial<DuskSettings["editor"]>) => {
    setDraft((prev) => ({
      ...prev,
      editor: { ...prev.editor, ...patch },
    }));
  };

  const setCodeEditor = (choice: CodeEditorChoice) => {
    updateEditor({
      code_editor: choice,
      neovim_enabled: choice === "neovim",
    });
  };

  const handleBrowseConfig = async () => {
    setPicking(true);
    setError(null);
    try {
      const res = await api.pickFolder("Select Neovim configuration folder");
      if (!res.cancelled && res.path) {
        updateEditor({ neovim_config_path: res.path });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not open folder picker");
    } finally {
      setPicking(false);
    }
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      await saveSettings(draft);
      rememberPreset(draft.defaults.agent_preset);
      setSavedToast(true);
      window.setTimeout(() => setSavedToast(false), 1800);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save settings");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="min-h-screen bg-neutral-50 text-neutral-900 dark:bg-neutral-950 dark:text-neutral-100">
      <div className="mx-auto max-w-3xl px-6 pt-12 pb-24 sm:pt-16">
        <div className="mb-8 flex items-center justify-between gap-4 border-b border-neutral-200 pb-5 dark:border-neutral-800">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => navigate(-1)}
              className="inline-flex h-8 items-center gap-1.5 rounded-md border border-neutral-200 bg-white px-2.5 text-xs font-medium text-neutral-600 transition hover:border-neutral-300 hover:text-neutral-950 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-300 dark:hover:border-neutral-700 dark:hover:text-neutral-50"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              Back
            </button>
            <div>
              <h1 className="text-xl font-semibold tracking-tight text-neutral-950 dark:text-neutral-50">
                Settings
              </h1>
              <p className="font-mono text-xs text-neutral-400">
                {duskHome}/settings.json
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={toggle}
            aria-label="Toggle theme"
            className="inline-flex h-8 items-center gap-1.5 rounded-md border border-neutral-200 bg-white px-2.5 text-xs text-neutral-600 transition hover:border-neutral-300 hover:text-neutral-900 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-300 dark:hover:border-neutral-700"
          >
            {theme === "light" ? <Moon className="h-3.5 w-3.5" /> : <Sun className="h-3.5 w-3.5" />}
            <span>{theme === "light" ? "Dark" : "Light"}</span>
          </button>
        </div>

        <section className="mb-8 rounded-2xl border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900/50">
          <h2 id="appearance" className="text-sm font-semibold text-neutral-950 dark:text-neutral-50">
            Appearance
          </h2>
          <p className="mt-1 text-xs leading-relaxed text-neutral-500 dark:text-neutral-400">
            Applies at once, in this browser only. The sun and moon button switches between Light and
            the dark theme you used last.
          </p>
          <div role="group" aria-labelledby="appearance" className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
            {THEMES.map((option) => (
              <button
                key={option.name}
                type="button"
                aria-pressed={themeName === option.name}
                onClick={() => setTheme(option.name)}
                className={`flex items-start gap-3 rounded-xl border p-3 text-left transition ${
                  themeName === option.name
                    ? "border-neutral-900 bg-neutral-50 ring-1 ring-neutral-900 dark:border-neutral-400 dark:bg-neutral-800/70 dark:ring-neutral-400"
                    : "border-neutral-200 hover:border-neutral-300 dark:border-neutral-800 dark:hover:border-neutral-700"
                }`}
              >
                <span
                  aria-hidden
                  className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-md border text-sm font-medium ${option.swatch}`}
                >
                  Aa
                </span>
                <span>
                  <span className="block text-xs font-semibold text-neutral-900 dark:text-neutral-100">
                    {option.label}
                  </span>
                  <span className="mt-0.5 block text-[11px] leading-relaxed text-neutral-500 dark:text-neutral-400">
                    {option.hint}
                  </span>
                </span>
              </button>
            ))}
          </div>
        </section>

        <form onSubmit={handleSave} className="space-y-8">
          {/* Source Code Editor Choice */}
          <section className="rounded-2xl border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900/50">
            <div>
              <h2 className="text-sm font-semibold text-neutral-950 dark:text-neutral-50">
                Source Code Editor
              </h2>
              <p className="mt-1 max-w-xl text-xs leading-relaxed text-neutral-500 dark:text-neutral-400">
                Choose the experience shown when you switch to the <strong>Code</strong> view in a
                project.
              </p>
            </div>

            <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
              {CODE_EDITORS.map(({ id, label, desc, icon: Icon }) => {
                const active = draft.editor.code_editor === id;
                return (
                  <button
                    key={id}
                    type="button"
                    onClick={() => setCodeEditor(id)}
                    aria-pressed={active}
                    className={`flex flex-col rounded-xl border p-4 text-left transition ${
                      active
                        ? "border-neutral-900 bg-neutral-50 ring-1 ring-neutral-900 dark:border-neutral-200 dark:bg-neutral-800/70 dark:ring-neutral-200"
                        : "border-neutral-200 bg-white hover:border-neutral-300 dark:border-neutral-800 dark:bg-neutral-950/60 dark:hover:border-neutral-700"
                    }`}
                  >
                    <div className="flex w-full items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <Icon className="h-4 w-4 text-neutral-700 dark:text-neutral-200" />
                        <span className="text-sm font-semibold text-neutral-950 dark:text-neutral-50">
                          {label}
                        </span>
                      </div>
                      {active && (
                        <span className="rounded-full bg-neutral-900 px-2 py-0.5 text-[10px] font-medium text-white dark:bg-solid dark:text-neutral-950">
                          Active
                        </span>
                      )}
                    </div>
                    <p className="mt-1.5 text-xs leading-relaxed text-neutral-500 dark:text-neutral-400">
                      {desc}
                    </p>
                  </button>
                );
              })}
            </div>

            {draft.editor.code_editor === "neovim" && (
              <div className="mt-5 border-t border-neutral-200/80 pt-5 dark:border-neutral-800/80">
                <EditorStatus status={neovim} detected="nvim detected">
                  Neovim binary not found on PATH — install <code className="font-mono">nvim</code> or
                  specify its path below.
                </EditorStatus>

                {/* Config mode selector */}
                <div className="mt-4 space-y-2.5">
                  <label className="block text-xs font-medium text-neutral-700 dark:text-neutral-300">
                    Neovim configuration to use
                  </label>
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                    {CONFIG_MODES.map((m) => {
                      const active = draft.editor.neovim_config_mode === m.id;
                      return (
                        <button
                          key={m.id}
                          type="button"
                          onClick={() => updateEditor({ neovim_config_mode: m.id })}
                          className={`rounded-xl border p-3 text-left transition ${
                            active
                              ? "border-neutral-900 bg-neutral-50 dark:border-neutral-300 dark:bg-neutral-800/70"
                              : "border-neutral-200 bg-white hover:border-neutral-300 dark:border-neutral-800 dark:bg-neutral-950/60 dark:hover:border-neutral-700"
                          }`}
                        >
                          <div className="font-mono text-xs font-medium text-neutral-950 dark:text-neutral-50">
                            {m.title}
                          </div>
                          <div className="mt-1 text-[11px] leading-snug text-neutral-500 dark:text-neutral-400">
                            {m.desc}
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* Conditional fields for appname or custom_init */}
                {draft.editor.neovim_config_mode === "appname" && (
                  <div className="mt-4">
                    <label className="block text-xs font-medium text-neutral-700 dark:text-neutral-300">
                      NVIM_APPNAME profile name
                    </label>
                    <input
                      type="text"
                      value={draft.editor.neovim_appname}
                      onChange={(e) => updateEditor({ neovim_appname: e.target.value })}
                      placeholder="e.g. nvim-dusk, LazyVim, AstroNvim"
                      className="mt-1.5 w-full rounded-lg border border-neutral-200 bg-white px-3 py-2 font-mono text-xs text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-400 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                    />
                    <p className="mt-1 text-[11px] text-neutral-400">
                      Launches Neovim with{" "}
                      <code className="font-mono">
                        NVIM_APPNAME={draft.editor.neovim_appname || "<name>"}
                      </code>{" "}
                      (resolving <code className="font-mono">~/.config/&lt;name&gt;</code>).
                    </p>
                  </div>
                )}

                {draft.editor.neovim_config_mode === "custom_init" && (
                  <div className="mt-4">
                    <label className="block text-xs font-medium text-neutral-700 dark:text-neutral-300">
                      Custom Neovim config folder or init.lua
                    </label>
                    <div className="mt-1.5 flex gap-2">
                      <input
                        type="text"
                        value={draft.editor.neovim_config_path}
                        onChange={(e) => updateEditor({ neovim_config_path: e.target.value })}
                        placeholder="/path/to/nvim-config or /path/to/init.lua"
                        className="min-w-0 flex-1 rounded-lg border border-neutral-200 bg-white px-3 py-2 font-mono text-xs text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-400 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                      />
                      <button
                        type="button"
                        disabled={picking}
                        onClick={() => void handleBrowseConfig()}
                        className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-neutral-200 bg-white px-3 py-2 text-xs font-medium text-neutral-700 transition hover:bg-neutral-100 disabled:opacity-50 dark:border-neutral-700 dark:bg-neutral-900 dark:text-neutral-200 dark:hover:bg-neutral-800"
                      >
                        <FolderOpen className="h-3.5 w-3.5" />
                        {picking ? "Opening…" : "Browse…"}
                      </button>
                    </div>
                  </div>
                )}

                <div className="mt-4">
                  <label className="block text-xs font-medium text-neutral-700 dark:text-neutral-300">
                    Neovim binary path (optional override)
                  </label>
                  <input
                    type="text"
                    value={draft.editor.neovim_binary}
                    onChange={(e) => updateEditor({ neovim_binary: e.target.value })}
                    placeholder={neovim.binary || "nvim (auto-detected from PATH)"}
                    className="mt-1.5 w-full rounded-lg border border-neutral-200 bg-white px-3 py-2 font-mono text-xs text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-400 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                  />
                </div>

                <label className="mt-4 flex cursor-pointer items-start gap-2.5 select-none">
                  <input
                    type="checkbox"
                    checked={draft.editor.neovim_restore_session ?? true}
                    onChange={(e) =>
                      updateEditor({ neovim_restore_session: e.target.checked })
                    }
                    className="mt-0.5 h-3.5 w-3.5 rounded border-neutral-300 accent-neutral-900 dark:border-neutral-700 dark:accent-neutral-100"
                  />
                  <div>
                    <div className="text-xs font-medium text-neutral-800 dark:text-neutral-200">
                      Auto-restore last Neovim session on open
                    </div>
                    <div className="mt-0.5 text-[11px] text-neutral-500 dark:text-neutral-400">
                      Automatically runs <code className="font-mono">persistence.load()</code>{" "}
                      (LazyVim) or sources <code className="font-mono">Session.vim</code> for the
                      active worktree when a saved session exists.
                    </div>
                  </div>
                </label>
              </div>
            )}

            {draft.editor.code_editor === "vscode" && (
              <div className="mt-5 border-t border-neutral-200/80 pt-5 dark:border-neutral-800/80">
                <EditorStatus status={vscode} detected="code-server detected">
                  code-server not found on PATH. Install a{" "}
                  <a
                    href="https://github.com/coder/code-server/releases"
                    target="_blank"
                    rel="noreferrer"
                    className="underline"
                  >
                    release from GitHub
                  </a>
                  , or set its path below. Homebrew&apos;s version is out of date.
                </EditorStatus>

                <div className="mt-4">
                  <label
                    htmlFor="vscode-binary"
                    className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                  >
                    code-server path (optional override)
                  </label>
                  <input
                    id="vscode-binary"
                    type="text"
                    value={draft.editor.vscode_binary}
                    onChange={(e) => updateEditor({ vscode_binary: e.target.value })}
                    placeholder={vscode.binary || "code-server (auto-detected from PATH)"}
                    className="mt-1.5 w-full rounded-lg border border-neutral-200 bg-white px-3 py-2 font-mono text-xs text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-400 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                  />
                  <p className="mt-1 text-[11px] text-neutral-400">
                    VS Code keeps its own settings and extensions in{" "}
                    <code className="font-mono">{duskHome}/vscode</code>. Extensions come from Open VSX,
                    not Microsoft&apos;s marketplace.
                  </p>
                </div>
              </div>
            )}
          </section>

          {/* Terminal & Font Settings */}
          <section className="rounded-2xl border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900/50">
            <h2 className="text-sm font-semibold text-neutral-950 dark:text-neutral-50">
              Terminal &amp; Defaults
            </h2>
            <p className="mt-1 text-xs text-neutral-500 dark:text-neutral-400">
              Applies to both the right-side Agent Terminal and embedded Neovim. Include a Nerd
              Font first for crisp icons.
            </p>

            <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-12">
              <div className="sm:col-span-9">
                <label className="block text-xs font-medium text-neutral-700 dark:text-neutral-300">
                  Terminal font family
                </label>
                <input
                  type="text"
                  value={draft.editor.terminal_font_family}
                  onChange={(e) => updateEditor({ terminal_font_family: e.target.value })}
                  className="mt-1.5 w-full rounded-lg border border-neutral-200 bg-white px-3 py-2 font-mono text-xs text-neutral-900 focus:border-neutral-400 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                />
              </div>

              <div className="sm:col-span-3">
                <label className="block text-xs font-medium text-neutral-700 dark:text-neutral-300">
                  Font size (px)
                </label>
                <input
                  type="number"
                  min={10}
                  max={22}
                  value={draft.editor.terminal_font_size}
                  onChange={(e) =>
                    updateEditor({ terminal_font_size: Number(e.target.value) || 13 })
                  }
                  className="mt-1.5 w-full rounded-lg border border-neutral-200 bg-white px-3 py-2 font-mono text-xs text-neutral-900 focus:border-neutral-400 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                />
              </div>
            </div>

            {presets.length > 0 && (
              <div className="mt-4">
                <label className="block text-xs font-medium text-neutral-700 dark:text-neutral-300">
                  Default Agent CLI
                </label>
                <select
                  value={draft.defaults.agent_preset}
                  onChange={(e) =>
                    setDraft((prev) => ({
                      ...prev,
                      defaults: { ...prev.defaults, agent_preset: e.target.value },
                    }))
                  }
                  className="mt-1.5 w-full max-w-xs rounded-lg border border-neutral-200 bg-white px-3 py-2 text-xs text-neutral-900 focus:border-neutral-400 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                >
                  {presets.map((p) => (
                    <option key={p.id} value={p.id} disabled={!p.available}>
                      {p.label}
                      {!p.available ? " (not installed)" : ""}
                    </option>
                  ))}
                </select>
              </div>
            )}
          </section>

          {error && (
            <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-700 dark:border-rose-900/50 dark:bg-rose-950/30 dark:text-rose-300">
              {error}
            </div>
          )}

          <div className="flex items-center justify-between border-t border-neutral-200 pt-5 dark:border-neutral-800">
            <span className="font-mono text-[11px] text-neutral-400">
              dusk v{version}
            </span>
            <div className="flex items-center gap-3">
              {savedToast && (
                <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-600 dark:text-emerald-400">
                  <Check className="h-3.5 w-3.5" />
                  Saved
                </span>
              )}
              <button
                type="submit"
                disabled={saving}
                className="inline-flex items-center gap-1.5 rounded-lg bg-neutral-900 px-4 py-2 text-xs font-medium text-white transition hover:bg-neutral-800 disabled:opacity-50 dark:bg-solid dark:text-neutral-950 dark:hover:bg-solid-hover"
              >
                <Save className="h-3.5 w-3.5" />
                {saving ? "Saving…" : "Save Settings"}
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
