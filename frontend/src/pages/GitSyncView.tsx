import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  AlertTriangle,
  ArrowDownToLine,
  ArrowUpFromLine,
  CheckCircle2,
  GitBranch,
  Lock,
  Save,
} from "lucide-react";
import { api, type AuditFinding, type VaultGitStatus } from "../api";
import { PhoneRecords } from "../components/phone/PhoneRecords";
import {
  phoneButton,
  phoneMainButton,
  touchButton,
  touchCheck,
  touchCheckbox,
  touchField,
  touchStat,
} from "../components/phone/styles";
import { PhoneFooterActions } from "../components/shell/TopBar";
import { usePhoneLayout, useShowMessage } from "../state/phoneLayout";
import { useProjectHistory } from "./ProjectLayout";

function pageHref(slug: string, path: string) {
  return `/projects/${encodeURIComponent(slug)}/page/${path
    .split("/")
    .map(encodeURIComponent)
    .join("/")}`;
}

/** Pending files a phone lists before the user asks for all of them. */
const PHONE_FILES = 8;

export function GitSyncView() {
  const { slug = "" } = useParams();
  const phone = usePhoneLayout();
  const { refreshTree } = useProjectHistory();

  const [git, setGit] = useState<VaultGitStatus | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Config form
  const [remoteUrl, setRemoteUrl] = useState("");
  const [branch, setBranch] = useState("main");
  const [userName, setUserName] = useState("");
  const [userEmail, setUserEmail] = useState("");
  const [savingConfig, setSavingConfig] = useState(false);
  const [configNotice, setConfigNotice] = useState<string | null>(null);

  // Sync actions
  const [commitMsg, setCommitMsg] = useState("docs: update documentation");
  const [fetchSources, setFetchSources] = useState(false);
  const [pulling, setPulling] = useState(false);
  const [pushing, setPushing] = useState(false);
  const [actionNotice, setActionNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const messageRef = useShowMessage<HTMLDivElement>(actionError ?? actionNotice);
  const [blockedFindings, setBlockedFindings] = useState<AuditFinding[]>([]);
  const [showAllFiles, setShowAllFiles] = useState(false);

  const hydrate = (status: VaultGitStatus) => {
    setGit(status);
    setRemoteUrl(status.remote_url || "");
    setBranch(status.branch || status.configured_branch || "main");
    setUserName(status.user_name || "");
    setUserEmail(status.user_email || "");
  };

  useEffect(() => {
    let active = true;
    setError(null);
    setBlockedFindings([]);
    setActionNotice(null);
    setActionError(null);
    api
      .gitStatus(slug)
      .then((res) => {
        if (active) hydrate(res.git);
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, [slug]);

  const handleSaveConfig = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingConfig(true);
    setConfigNotice(null);
    setActionError(null);
    try {
      const res = await api.gitConfigure(slug, {
        remote_url: remoteUrl,
        branch: branch.trim() || "main",
        user_name: userName,
        user_email: userEmail,
      });
      hydrate(res.git);
      setConfigNotice("Saved vault git configuration and verified pre-push hook.");
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to save git config");
    } finally {
      setSavingConfig(false);
    }
  };

  const handlePull = async () => {
    setPulling(true);
    setActionNotice(null);
    setActionError(null);
    setBlockedFindings([]);
    try {
      const res = await api.gitPull(slug);
      hydrate(res.git);
      refreshTree();
      setActionNotice(res.output || "Pulled latest shared documentation.");
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Pull failed");
    } finally {
      setPulling(false);
    }
  };

  const handlePush = async (e: React.FormEvent) => {
    e.preventDefault();
    setPushing(true);
    setActionNotice(null);
    setActionError(null);
    setBlockedFindings([]);
    try {
      const res = await api.gitPush(slug, {
        message: commitMsg.trim() || undefined,
        fetch_sources: fetchSources,
      });
      hydrate(res.git);
      if (res.blocked_by_audit) {
        setBlockedFindings(res.findings || []);
        setActionError(res.message);
      } else {
        setActionNotice(
          `Pushed to ${res.remote}/${res.branch}${res.commit ? ` (${res.commit})` : ""}.`
        );
      }
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Push failed");
    } finally {
      setPushing(false);
    }
  };

  if (error) {
    return (
      <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700 dark:border-rose-900/50 dark:bg-rose-950/30 dark:text-rose-300">
        {error}
      </div>
    );
  }

  if (!git) {
    return <p className="text-sm text-neutral-400">Loading…</p>;
  }

  const files =
    phone && !showAllFiles ? git.changed_files.slice(0, PHONE_FILES) : git.changed_files;

  return (
    <div className="space-y-8 phone:space-y-6">
      <PhoneFooterActions>
        <button
          type="button"
          onClick={() => void handlePull()}
          disabled={pulling || !git.remote_url}
          className={`${phoneButton} flex-1`}
        >
          <ArrowDownToLine className="h-4 w-4" />
          {pulling ? "Pulling…" : "Pull"}
        </button>
        <button
          type="submit"
          form="push-docs"
          disabled={pushing || !git.remote_url}
          className={`${phoneMainButton} flex-1`}
        >
          <ArrowUpFromLine className="h-4 w-4" />
          {pushing ? "Pushing…" : "Audit & push"}
        </button>
      </PhoneFooterActions>
      <header className="border-b border-neutral-200 pb-5 phone:border-0 phone:pb-0 dark:border-neutral-800">
        <div className="flex flex-wrap items-center justify-between gap-3 phone:hidden">
          <div>
            <h1 className="text-xl font-semibold tracking-tight text-neutral-950 dark:text-neutral-50">
              Vault Git &amp; Sync
            </h1>
            <p className="mt-1 text-sm text-neutral-500">
              Push shared docs (<code className="text-xs">systems/</code>,{" "}
              <code className="text-xs">reference/</code>,{" "}
              <code className="text-xs">decisions/</code>,{" "}
              <code className="text-xs">archive/</code>) to the vault repository. Direct{" "}
              <code className="text-xs">git push</code> is blocked; Dusk runs the audit gate before
              pushing.
            </p>
          </div>
          {git.hook_installed && (
            <span className="inline-flex items-center gap-1.5 rounded-md border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-xs font-medium text-emerald-700 dark:border-emerald-900/60 dark:bg-emerald-950/40 dark:text-emerald-300">
              <Lock className="h-3 w-3" />
              Push gated via Dusk
            </span>
          )}
        </div>

        <div className="mt-5 grid grid-cols-2 gap-5 text-sm sm:grid-cols-4 phone:mt-0 phone:gap-2">
          <div className={touchStat}>
            <div className="text-[11px] font-medium tracking-wide text-neutral-400 uppercase">
              Branch
            </div>
            <div className="mt-1 inline-flex items-center gap-1.5 font-mono text-sm font-medium text-neutral-950 dark:text-neutral-50">
              <GitBranch className="h-3.5 w-3.5 text-neutral-400" />
              {git.branch}
            </div>
          </div>
          <div className={touchStat}>
            <div className="text-[11px] font-medium tracking-wide text-neutral-400 uppercase">
              HEAD Commit
            </div>
            <div className="mt-1 font-mono text-sm text-neutral-800 dark:text-neutral-200">
              {git.head_commit || "none yet"}
            </div>
          </div>
          <div className={touchStat}>
            <div className="text-[11px] font-medium tracking-wide text-neutral-400 uppercase">
              Pending Files
            </div>
            <div className="mt-1 text-sm font-semibold text-neutral-950 dark:text-neutral-50">
              {git.changed_files.length}
            </div>
          </div>
          <div className={touchStat}>
            <div className="text-[11px] font-medium tracking-wide text-neutral-400 uppercase">
              Ahead / Behind
            </div>
            <div className="mt-1 font-mono text-sm text-neutral-700 dark:text-neutral-300">
              +{git.ahead} / -{git.behind}
            </div>
          </div>
        </div>
      </header>

      {actionNotice && (
        <div
          ref={messageRef}
          className="flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50/70 px-4 py-3 text-sm text-emerald-800 dark:border-emerald-900/50 dark:bg-emerald-950/30 dark:text-emerald-300"
        >
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{actionNotice}</span>
        </div>
      )}

      {actionError && (
        <div
          ref={messageRef}
          className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700 dark:border-rose-900/50 dark:bg-rose-950/30 dark:text-rose-300"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{actionError}</span>
        </div>
      )}

      {/* Blocking audit findings if push was refused */}
      {blockedFindings.length > 0 && (
        <section className="space-y-2">
          <h2 className="text-sm font-semibold text-rose-700 dark:text-rose-400">
            Resolve these audit issues before pushing ({blockedFindings.length})
          </h2>
          {phone ? (
            <PhoneRecords
              records={blockedFindings.map((finding, idx) => ({
                key: `${finding.page}-${idx}`,
                to: finding.page.endsWith(".md") ? pageHref(slug, finding.page) : undefined,
                title: finding.page,
                badge: (
                  <span className="text-[11px] font-medium text-rose-700 uppercase dark:text-rose-300">
                    {finding.level}
                  </span>
                ),
                detail: finding.message,
              }))}
            />
          ) : (
            <div className="overflow-x-auto rounded-lg border border-rose-200 dark:border-rose-900/60">
              <table className="w-full border-collapse text-left text-sm">
                <thead>
                  <tr className="border-b border-rose-200 bg-rose-50/60 text-[11px] font-medium tracking-wide text-rose-700 uppercase dark:border-rose-900/60 dark:bg-rose-950/30 dark:text-rose-300">
                    <th className="px-3.5 py-2">Level</th>
                    <th className="px-3.5 py-2">Page</th>
                    <th className="px-3.5 py-2">Issue</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-rose-100 dark:divide-rose-950">
                  {blockedFindings.map((f, idx) => (
                    <tr key={`${f.page}-${idx}`}>
                      <td className="px-3.5 py-2 font-mono text-xs uppercase">{f.level}</td>
                      <td className="px-3.5 py-2 font-mono text-xs">
                        {f.page.endsWith(".md") ? (
                          <Link
                            to={pageHref(slug, f.page)}
                            className="underline underline-offset-2 hover:opacity-80"
                          >
                            {f.page}
                          </Link>
                        ) : (
                          f.page
                        )}
                      </td>
                      <td className="px-3.5 py-2 text-xs">{f.message}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {/* Sync actions (Pull & Audit-gated Push) */}
      <section className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3 phone:hidden">
          <h2 className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">
            Sync Shared Documentation
          </h2>
          <button
            type="button"
            onClick={() => void handlePull()}
            disabled={pulling || !git.remote_url}
            className="inline-flex items-center gap-1.5 rounded-lg border border-neutral-200 bg-white px-3 py-1.5 text-xs font-medium text-neutral-700 transition hover:bg-neutral-100 disabled:opacity-40 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-200 dark:hover:bg-neutral-800"
          >
            <ArrowDownToLine className="h-3.5 w-3.5" />
            {pulling ? "Pulling…" : "Pull Latest"}
          </button>
        </div>

        <form
          id="push-docs"
          onSubmit={handlePush}
          className="space-y-3 rounded-xl border border-neutral-200 bg-neutral-50/60 p-5 phone:border-0 phone:bg-transparent phone:p-0 dark:border-neutral-800 dark:bg-neutral-900/40"
        >
          <div>
            <label className="block text-xs font-medium text-neutral-700 phone:text-sm dark:text-neutral-300">
              Commit message (used when pending shared doc changes exist)
            </label>
            <input
              type="text"
              value={commitMsg}
              onChange={(e) => setCommitMsg(e.target.value)}
              placeholder="docs: update documentation"
              className={`mt-1.5 w-full rounded-lg border border-neutral-200 bg-white px-3 py-2 text-sm text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-400 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100 ${touchField}`}
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
            <label
              className={`flex cursor-pointer items-center gap-2 text-xs text-neutral-600 select-none dark:text-neutral-400 ${touchCheck}`}
            >
              <input
                type="checkbox"
                checked={fetchSources}
                onChange={(e) => setFetchSources(e.target.checked)}
                className={`h-3.5 w-3.5 rounded border-neutral-300 accent-neutral-900 dark:border-neutral-700 dark:accent-neutral-100 ${touchCheckbox}`}
              />
              <span>Fetch source repository remotes before audit gate</span>
            </label>

            <button
              type="submit"
              disabled={pushing || !git.remote_url}
              className="inline-flex items-center gap-1.5 rounded-lg bg-neutral-900 px-3.5 py-1.5 text-xs font-medium text-white transition hover:bg-neutral-800 disabled:opacity-40 phone:hidden dark:bg-solid dark:text-neutral-950 dark:hover:bg-solid-hover"
            >
              <ArrowUpFromLine className="h-3.5 w-3.5" />
              {pushing ? "Auditing & Pushing…" : "Audit & Push"}
            </button>
          </div>
          {!git.remote_url && (
            <p className="text-xs text-neutral-400 phone:text-sm phone:text-neutral-500">
              Configure a remote URL below before pulling or pushing.
            </p>
          )}
        </form>

        {/* Pending files */}
        {git.changed_files.length > 0 && (
          <div className="rounded-lg border border-neutral-200 dark:border-neutral-800">
            <div className="border-b border-neutral-200 bg-neutral-50/70 px-3.5 py-2 text-[11px] font-medium tracking-wide text-neutral-500 uppercase dark:border-neutral-800 dark:bg-neutral-900/50">
              Pending Changes (Pushed Zones Only)
            </div>
            <div className="divide-y divide-neutral-100 dark:divide-neutral-800/80">
              {files.map((item) => (
                <div
                  key={`${item.status}-${item.path}`}
                  className="flex items-center gap-3 px-3.5 py-2 font-mono text-xs"
                >
                  <span className="w-6 text-center font-semibold text-neutral-500">
                    {item.status}
                  </span>
                  <span className="truncate text-neutral-800 dark:text-neutral-200">
                    {item.path}
                  </span>
                </div>
              ))}
              {files.length < git.changed_files.length && (
                <button
                  type="button"
                  onClick={() => setShowAllFiles(true)}
                  className="min-h-11 w-full text-[15px] font-medium text-neutral-600 dark:text-neutral-300"
                >
                  Show all {git.changed_files.length}
                </button>
              )}
            </div>
          </div>
        )}
      </section>

      {/* Vault Git Configuration */}
      <section>
        <h2 className="mb-3 text-sm font-semibold text-neutral-900 dark:text-neutral-100">
          Vault Git Repository Configuration
        </h2>
        <form
          onSubmit={handleSaveConfig}
          className="space-y-4 rounded-xl border border-neutral-200 bg-neutral-50/60 p-5 phone:border-0 phone:bg-transparent phone:p-0 dark:border-neutral-800 dark:bg-neutral-900/40"
        >
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-12">
            <div className="sm:col-span-8">
              <label className="block text-xs font-medium text-neutral-700 phone:text-sm dark:text-neutral-300">
                Remote URL ({git.remote_name})
              </label>
              <input
                type="text"
                value={remoteUrl}
                onChange={(e) => setRemoteUrl(e.target.value)}
                placeholder="git@github.com:org/project-docs.git"
                className={`mt-1.5 w-full rounded-lg border border-neutral-200 bg-white px-3 py-2 font-mono text-xs text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-400 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100 ${touchField}`}
              />
            </div>

            <div className="sm:col-span-4">
              <label className="block text-xs font-medium text-neutral-700 phone:text-sm dark:text-neutral-300">
                Vault branch
              </label>
              <input
                type="text"
                value={branch}
                onChange={(e) => setBranch(e.target.value)}
                placeholder="main"
                className={`mt-1.5 w-full rounded-lg border border-neutral-200 bg-white px-3 py-2 font-mono text-xs text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-400 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100 ${touchField}`}
              />
            </div>

            <div className="sm:col-span-6">
              <label className="block text-xs font-medium text-neutral-700 phone:text-sm dark:text-neutral-300">
                Git author name (optional)
              </label>
              <input
                type="text"
                value={userName}
                onChange={(e) => setUserName(e.target.value)}
                placeholder="Uses global git user.name if blank"
                className={`mt-1.5 w-full rounded-lg border border-neutral-200 bg-white px-3 py-2 text-xs text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-400 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100 ${touchField}`}
              />
            </div>

            <div className="sm:col-span-6">
              <label className="block text-xs font-medium text-neutral-700 phone:text-sm dark:text-neutral-300">
                Git author email (optional)
              </label>
              <input
                type="email"
                value={userEmail}
                onChange={(e) => setUserEmail(e.target.value)}
                placeholder="Uses global git user.email if blank"
                className={`mt-1.5 w-full rounded-lg border border-neutral-200 bg-white px-3 py-2 text-xs text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-400 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100 ${touchField}`}
              />
            </div>
          </div>

          <div className="flex items-center justify-between gap-3 pt-1">
            <span className="text-xs text-emerald-600 dark:text-emerald-400">
              {configNotice || ""}
            </span>
            <button
              type="submit"
              disabled={savingConfig}
              className={`inline-flex items-center gap-1.5 rounded-lg bg-neutral-900 px-3.5 py-1.5 text-xs font-medium text-white transition hover:bg-neutral-800 disabled:opacity-40 dark:bg-solid dark:text-neutral-950 dark:hover:bg-solid-hover ${touchButton}`}
            >
              <Save className="h-3.5 w-3.5" />
              {savingConfig ? "Saving…" : "Save Git Config"}
            </button>
          </div>
        </form>
      </section>
    </div>
  );
}
