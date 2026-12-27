import { useEffect, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { Check, ChevronDown } from "lucide-react";
import { api, type CodeEditorChoice, type TerminalPreset } from "../../api";
import { useSettings } from "../../settings";
import { rememberPreset } from "../../state/agentSessions";
import {
  PHONE_TEXT_SIZES,
  savePhoneTextSize,
  savedPhoneTextSize,
} from "../../state/phoneTextSize";
import { useTheme } from "../../theme";
import { AgentIcon } from "../AgentIcon";
import { PhoneHeader } from "./PhoneHeader";
import { PhonePage } from "./PhonePage";
import { PhoneSegments } from "./PhoneSegments";
import {
  phoneFooterBar,
  phoneGroup,
  phoneLabel,
  phoneMainButton,
  phoneRow,
  phoneSelect,
} from "./styles";

const CODE_EDITORS: { id: CodeEditorChoice; label: string }[] = [
  { id: "codemirror", label: "CodeMirror" },
  { id: "neovim", label: "Neovim" },
  { id: "vscode", label: "VS Code" },
];

const note = "px-4 pt-1.5 text-[13px] leading-[18px] text-neutral-500 dark:text-neutral-400";

/** The settings that make sense on a phone. The others are on the page of a wider window. */
export function PhoneSettings() {
  const navigate = useNavigate();
  const { themeName, setTheme } = useTheme();
  const { settings, version, saveSettings } = useSettings();
  const [textSize, setTextSize] = useState(savedPhoneTextSize);
  const [presets, setPresets] = useState<TerminalPreset[]>([]);
  // Null until changed, so the saved value shows once it has loaded
  const [newEditor, setNewEditor] = useState<CodeEditorChoice | null>(null);
  const [newPreset, setNewPreset] = useState<string | null>(null);
  const [saveState, setSaveState] = useState<"idle" | "saving" | "saved">("idle");
  const [error, setError] = useState<string | null>(null);

  const editor = newEditor ?? settings.editor.code_editor;
  const preset = newPreset ?? settings.defaults.agent_preset;
  const changed = editor !== settings.editor.code_editor || preset !== settings.defaults.agent_preset;

  useEffect(() => {
    api
      .terminalPresets()
      .then((res) => setPresets(res.presets))
      .catch((err: Error) => setError(err.message));
  }, []);

  const save = async (e: FormEvent) => {
    e.preventDefault();
    setSaveState("saving");
    setError(null);
    try {
      await saveSettings({
        editor: { ...settings.editor, code_editor: editor, neovim_enabled: editor === "neovim" },
        defaults: { ...settings.defaults, agent_preset: preset },
      });
      rememberPreset(preset);
      setNewEditor(null);
      setNewPreset(null);
      setSaveState("saved");
    } catch (err) {
      setSaveState("idle");
      setError(err instanceof Error ? err.message : "Failed to save settings");
    }
  };

  return (
    <PhonePage>
      <PhoneHeader title="Settings" subtitle={`dusk v${version}`} onBack={() => navigate(-1)} />
      <form onSubmit={save} className="flex min-h-0 flex-1 flex-col">
        <div className="min-h-0 flex-1 overflow-y-auto pb-6">
          <h2 className={phoneLabel}>Theme</h2>
          <div className="flex px-3">
            <PhoneSegments
              label="Theme"
              options={[
                { id: "light", label: "Light" },
                { id: "dim", label: "Dim" },
                { id: "dark", label: "Dark" },
              ]}
              value={themeName}
              onChange={setTheme}
            />
          </div>

          <h2 className={phoneLabel}>Terminal text size on this phone</h2>
          <div className="flex px-3">
            <PhoneSegments
              label="Terminal text size on this phone"
              options={PHONE_TEXT_SIZES.map(({ id, label }) => ({ id, label }))}
              value={textSize}
              onChange={(size) => {
                setTextSize(size);
                savePhoneTextSize(size);
              }}
            />
          </div>
          <p className={note}>
            Smaller text fits more on a line. Computers keep the size from their own settings page.
          </p>

          {presets.length > 0 && (
            <>
              <h2 className={phoneLabel}>Default agent</h2>
              <div className="relative mx-3">
                <AgentIcon
                  preset={preset}
                  label={preset}
                  className="pointer-events-none absolute top-1/2 left-3.5 h-[18px] w-[18px] -translate-y-1/2"
                />
                <select
                  aria-label="Default agent"
                  value={preset}
                  onChange={(e) => setNewPreset(e.target.value)}
                  className={phoneSelect}
                >
                  {presets.map((option) => (
                    <option key={option.id} value={option.id} disabled={!option.available}>
                      {option.label}
                      {!option.available ? " (not installed)" : ""}
                    </option>
                  ))}
                </select>
                <ChevronDown className="pointer-events-none absolute top-1/2 right-3 h-4 w-4 -translate-y-1/2 text-neutral-400" />
              </div>
            </>
          )}

          <h2 className={phoneLabel}>Code editor on computers</h2>
          <div role="radiogroup" aria-label="Code editor on computers" className={phoneGroup}>
            {CODE_EDITORS.map(({ id, label }) => (
              <button
                key={id}
                type="button"
                role="radio"
                aria-checked={editor === id}
                onClick={() => setNewEditor(id)}
                className={phoneRow}
              >
                <span className="flex-1">{label}</span>
                {editor === id && <Check className="h-5 w-5 shrink-0" />}
              </button>
            ))}
          </div>
          <p className={note}>
            Phones always show code in Dusk's own read-only viewer. Paths and fonts are set in
            Settings on a computer.
          </p>
        </div>

        {error && (
          <p
            role="alert"
            className="shrink-0 bg-rose-50 px-4 py-2.5 text-sm [overflow-wrap:anywhere] text-rose-700 dark:bg-rose-950/30 dark:text-rose-300"
          >
            {error}
          </p>
        )}
        {(changed || saveState !== "idle") && (
          <div className={phoneFooterBar}>
            <button
              type="submit"
              disabled={!changed || saveState === "saving"}
              className={`${phoneMainButton} flex-1`}
            >
              {saveState === "saving" ? "Saving…" : changed ? "Save" : "Saved"}
            </button>
          </div>
        )}
      </form>
    </PhonePage>
  );
}
