import { useEffect, useRef, useState } from "react";
import type { TerminalSessionInfo } from "../../api";
import { useAgentSessions } from "../../state/agentSessions";
import type { AgentScreen } from "../../state/phoneNav";
import { appendToDraft } from "../../state/promptRules";
import type { AgentRequest } from "../AgentTerminalDrawer";
import { PhoneHeader } from "./PhoneHeader";
import { PhoneNewSession } from "./PhoneNewSession";
import { PhoneSession } from "./PhoneSession";
import { PhoneSessionList } from "./PhoneSessionList";

interface PhoneAgentProps {
  slug: string;
  projectName: string;
  sources: Record<string, string>;
  screen: AgentScreen;
  /** Opens one of these screens. Replacing keeps the current one out of the back button's way. */
  onShow: (screen: AgentScreen, options?: { replace?: boolean }) => void;
  onBack: () => void;
  onSessionCountChange: (count: number) => void;
  onToast: (message: string) => void;
  /** Waits until an agent can take it. Without one, the user is asked to start one. */
  request: AgentRequest | null;
  /** The request was filled in, or the user decided against it. */
  onRequestDone: () => void;
}

/** The Agent tab on a phone: the sessions, a form for a new one, and the open session. */
export function PhoneAgent({
  slug,
  projectName,
  sources,
  screen,
  onShow,
  onBack,
  onSessionCountChange,
  onToast,
  request,
  onRequestDone,
}: PhoneAgentProps) {
  // Restarting closes the session first, which makes another one active for a moment
  const [restarting, setRestarting] = useState(false);
  const agent = useAgentSessions({
    slug,
    sources,
    onSessionCountChange,
    showsActive: screen === "session" && !restarting,
    historyScope: "project",
  });
  const { sessionsLoaded, activeSession, promptProfile, updateDraft } = agent;

  // A session that is gone, such as after it was closed on another device
  const sessionMissing =
    screen === "session" && sessionsLoaded && !activeSession && !restarting;
  useEffect(() => {
    if (sessionMissing) onShow("list", { replace: true });
  }, [sessionMissing, onShow]);

  // Fill in a requested prompt once an agent can take it, asking for an agent first if needed
  const askedRef = useRef(false);
  useEffect(() => {
    // Skipping the list replaces it in the history, so going back returns to where the user asked
    const skipListTo = (next: AgentScreen) => onShow(next, { replace: true });
    if (!request) {
      askedRef.current = false;
      return;
    }
    if (!sessionsLoaded) return;
    if (activeSession && promptProfile) {
      updateDraft(activeSession.id, (draft) => appendToDraft(draft, request.text));
      onToast(request.toast);
      onRequestDone();
      if (screen === "list") skipListTo("session"); // the form for a new session goes there itself
    } else if (activeSession?.dormant && activeSession.preset !== "shell") {
      if (screen === "list") skipListTo("session"); // which resumes it
    } else if (screen === "new") {
      askedRef.current = true;
    } else if (askedRef.current) {
      onRequestDone(); // the user went back, or started a shell
    } else {
      skipListTo("new");
    }
  }, [
    request,
    sessionsLoaded,
    activeSession,
    promptProfile,
    screen,
    updateDraft,
    onShow,
    onToast,
    onRequestDone,
  ]);

  const restart = async (session: TerminalSessionInfo) => {
    setRestarting(true);
    const started = await agent.restartSession(session);
    setRestarting(false);
    if (!started) onShow("list", { replace: true });
  };

  if (screen === "new") {
    return (
      <PhoneNewSession
        agent={agent}
        sources={sources}
        promptWaiting={request !== null}
        onBack={onBack}
        onStarted={() => onShow("session", { replace: true })}
      />
    );
  }
  if (screen === "session" && (restarting || !sessionsLoaded) && !agent.error) {
    return (
      <>
        <PhoneHeader title="Session" onBack={onBack} />
        <p className="flex flex-1 items-center justify-center text-sm text-neutral-500">
          {restarting ? "Restarting…" : "Loading session…"}
        </p>
      </>
    );
  }
  if (screen === "session" && activeSession) {
    return (
      <PhoneSession
        key={activeSession.id}
        slug={slug}
        projectName={projectName}
        agent={agent}
        session={activeSession}
        onBack={onBack}
        onRestart={() => void restart(activeSession)}
      />
    );
  }
  return (
    <PhoneSessionList
      projectName={projectName}
      agent={agent}
      onNew={() => onShow("new")}
      onOpen={() => onShow("session")}
    />
  );
}
