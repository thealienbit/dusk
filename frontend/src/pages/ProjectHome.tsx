import { useEffect } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import { pageHref } from "../state/docsHistory";
import { usePhoneLayout } from "../state/phoneLayout";

/**
 * Opening a project goes to where it was left: its last mode, and in Docs its last page.
 * Diagrams mode reopens its own last drawing. A phone starts with the agent sessions.
 */
export function ProjectHome() {
  const { slug = "" } = useParams();
  const navigate = useNavigate();
  const phone = usePhoneLayout();
  useEffect(() => {
    if (phone) {
      navigate(`/projects/${encodeURIComponent(slug)}/agent`, { replace: true });
      return;
    }
    let active = true;
    Promise.all([api.projectState(slug).catch(() => null), api.docsState(slug).catch(() => null)]).then(
      ([state, docs]) => {
        if (!active) return;
        const base = `/projects/${encodeURIComponent(slug)}`;
        const target =
          state?.mode === "code"
            ? `${base}/code`
            : state?.mode === "runtime"
              ? `${base}/runtime`
              : state?.mode === "diagrams"
                ? `${base}/diagrams`
                : pageHref(slug, docs?.current_page || "systems/overview.md");
        navigate(target, { replace: true });
      }
    );
    return () => {
      active = false;
    };
  }, [slug, navigate, phone]);
  return null;
}
