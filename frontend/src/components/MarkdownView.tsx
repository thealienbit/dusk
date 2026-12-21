import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { marked } from "marked";
import { DiagramModal } from "./DiagramModal";
import { usePagePreload } from "../state/pagePreload";
import { useTheme } from "../theme";

interface MarkdownViewProps {
  slug: string;
  content: string;
  linkMap: Record<string, string | null>;
}

function escapeHtml(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

export function MarkdownView({ slug, content, linkMap }: MarkdownViewProps) {
  const navigate = useNavigate();
  const { theme } = useTheme();
  const preload = usePagePreload(slug);
  const containerRef = useRef<HTMLDivElement>(null);
  const [expandedSvg, setExpandedSvg] = useState<string | null>(null);

  const html = useMemo(() => {
    const parts = content.split(/(```[\s\S]*?```|`[^`]+`)/g);
    const transformed = parts
      .map((part, idx) => {
        if (idx % 2 === 1) return part;
        return part.replace(
          /\[\[([^\]|#]+)(?:#([^\]|]*))?(?:\|([^\]]*))?\]\]/g,
          (_, target: string, _heading: string, alias: string) => {
            const clean = target.trim();
            const label = (alias || clean).trim();
            const resolved = linkMap[clean];
            if (resolved) {
              return `<a href="#" class="vault-link" data-vault-path="${escapeHtml(resolved)}">${escapeHtml(label)}</a>`;
            }
            return `<span class="broken-link" title="Unresolved link: ${escapeHtml(clean)}">[[${escapeHtml(label)}]]</span>`;
          }
        );
      })
      .join("");

    return marked.parse(transformed, { async: false }) as string;
  }, [content, linkMap]);

  useEffect(() => {
    const root = containerRef.current;
    if (!root) return;

    const blocks = root.querySelectorAll("pre code.language-mermaid");
    if (!blocks.length) return;

    let cancelled = false;
    import("mermaid")
      .then(({ default: mermaid }) => {
        if (cancelled) return;
        mermaid.initialize({
          startOnLoad: false,
          theme: theme === "dark" ? "dark" : "neutral",
          securityLevel: "loose",
        });

        const nodes: HTMLElement[] = [];
        blocks.forEach((codeEl) => {
          const wrapper = document.createElement("div");
          wrapper.className = "mermaid-box";
          wrapper.title = "Click to zoom & pan diagram";

          const hint = document.createElement("span");
          hint.className = "mermaid-zoom-hint";
          hint.textContent = "Click to zoom";

          const div = document.createElement("div");
          div.className = "mermaid";
          div.textContent = codeEl.textContent || "";

          wrapper.appendChild(hint);
          wrapper.appendChild(div);
          codeEl.parentElement?.replaceWith(wrapper);
          nodes.push(div);
        });

        return mermaid.run({ nodes });
      })
      .catch(() => {
        // keep raw mermaid source visible on parse failure
      });

    return () => {
      cancelled = true;
    };
  }, [html, theme]);

  const handleClick = (e: React.MouseEvent<HTMLDivElement>) => {
    const target = e.target as HTMLElement;

    const anchor = target.closest("a.vault-link") as HTMLAnchorElement | null;
    if (anchor) {
      e.preventDefault();
      const targetPath = anchor.dataset.vaultPath;
      if (!targetPath) return;
      const encoded = targetPath.split("/").map(encodeURIComponent).join("/");
      navigate(`/projects/${encodeURIComponent(slug)}/page/${encoded}`);
      return;
    }

    const mermaidBox = target.closest(".mermaid-box") as HTMLElement | null;
    if (mermaidBox) {
      const svg = mermaidBox.querySelector("svg");
      if (svg) {
        setExpandedSvg(svg.outerHTML);
      }
    }
  };

  return (
    <>
      <div
        ref={containerRef}
        onClick={handleClick}
        onMouseOver={(e) => {
          const anchor = (e.target as HTMLElement).closest<HTMLElement>("a.vault-link");
          preload.hover(anchor?.dataset.vaultPath ?? null);
        }}
        onMouseLeave={() => preload.hover(null)}
        className="dusk-prose"
        dangerouslySetInnerHTML={{ __html: html }}
      />
      {expandedSvg && (
        <DiagramModal svgHtml={expandedSvg} onClose={() => setExpandedSvg(null)} />
      )}
    </>
  );
}
