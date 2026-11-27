import mermaid from "mermaid";
import React, { useEffect, useId, useMemo, useRef, useState } from "react";
import { copyTextToClipboard, triggerFileDownload } from "../utils/format";

interface MermaidViewProps {
  title: string;
  code: string;
  downloadFilename?: string;
  onSwitchToCode?: () => void;
}

interface ParsedFallbackGraph {
  nodes: Array<{ id: string; label: string }>;
  edges: Array<{ from: string; to: string; label: string }>;
}

const MIN_ZOOM = 0.5;
const MAX_ZOOM = 3.0;

export function parseMermaidFallback(code: string): ParsedFallbackGraph {
  const nodeMap = new Map<string, string>();
  const edges: Array<{ from: string; to: string; label: string }> = [];

  for (const rawLine of code.split("\n")) {
    const line = rawLine.trim();
    if (!line || line.startsWith("flowchart") || line.startsWith("graph") || line.startsWith("subgraph") || line === "end") {
      continue;
    }

    if (line.includes("-->")) {
      const [rawLeft, rawRight] = line.split("-->");
      const from = (rawLeft ?? "").trim();
      let rest = (rawRight ?? "").trim();
      let label = "";
      if (rest.startsWith("|")) {
        const endPipe = rest.indexOf("|", 1);
        if (endPipe > 0) {
          label = rest.slice(1, endPipe).trim();
          rest = rest.slice(endPipe + 1).trim();
        }
      }
      const to = rest.split(/\s+/)[0] ?? "";
      if (from && to) {
        if (!nodeMap.has(from)) nodeMap.set(from, from);
        if (!nodeMap.has(to)) nodeMap.set(to, to);
        edges.push({ from, to, label });
      }
      continue;
    }

    const openIdx = line.search(/[([{]/);
    if (openIdx > 0) {
      const id = line.slice(0, openIdx).trim();
      const rawLabel = line
        .slice(openIdx)
        .replace(/^[([{"]+/, "")
        .replace(/[)\]}"]+$/, "")
        .trim();
      if (id && rawLabel) {
        nodeMap.set(id, rawLabel);
      }
    }
  }

  return {
    nodes: Array.from(nodeMap.entries()).map(([id, label]) => ({ id, label })),
    edges,
  };
}

export const MermaidView: React.FC<MermaidViewProps> = ({
  title,
  code,
  downloadFilename = "mermaid-diagram.svg",
  onSwitchToCode,
}) => {
  const reactId = useId().replace(/[^a-zA-Z0-9]/g, "");
  const [renderedSvg, setRenderedSvg] = useState<string>("");
  const [renderError, setRenderError] = useState<string | null>(null);
  const [zoom, setZoom] = useState(1.0);
  const [expanded, setExpanded] = useState(false);
  const [copiedMode, setCopiedMode] = useState<"code" | "svg" | null>(null);
  const svgHostRef = useRef<HTMLDivElement | null>(null);
  const fallbackSvgRef = useRef<SVGSVGElement | null>(null);

  const trimmedCode = code.trim();

  useEffect(() => {
    if (!trimmedCode) {
      setRenderedSvg("");
      setRenderError(null);
      return;
    }

    let cancelled = false;
    const isDark = document.documentElement.getAttribute("data-theme") === "dark";

    const renderDiagram = async (): Promise<void> => {
      try {
        mermaid.initialize({
          startOnLoad: false,
          securityLevel: "strict",
          theme: isDark ? "dark" : "default",
          flowchart: { curve: "basis", htmlLabels: false },
        });
        const renderId = `mmd-${reactId}-${Date.now()}`;
        const { svg } = await mermaid.render(renderId, trimmedCode);
        if (!cancelled) {
          setRenderedSvg(svg);
          setRenderError(null);
        }
      } catch (err) {
        if (!cancelled) {
          setRenderedSvg("");
          setRenderError(
            err instanceof Error ? err.message : "Mermaid SVG rendering unavailable in this environment."
          );
        }
      }
    };

    void renderDiagram();
    return () => {
      cancelled = true;
    };
  }, [trimmedCode, reactId]);

  // Mount sanitized Mermaid SVG safely via DOMParser (no innerHTML / dangerouslySetInnerHTML)
  useEffect(() => {
    const host = svgHostRef.current;
    if (!host) return;
    if (!renderedSvg) {
      host.replaceChildren();
      return;
    }
    const parser = new DOMParser();
    const parsed = parser.parseFromString(renderedSvg, "image/svg+xml");
    const svgEl = parsed.documentElement;
    if (svgEl && svgEl.tagName.toLowerCase() === "svg") {
      svgEl.setAttribute("role", "img");
      svgEl.setAttribute("aria-label", `Rendered Mermaid diagram for ${title}`);
      svgEl.style.maxWidth = "100%";
      svgEl.style.height = "auto";
      host.replaceChildren(document.importNode(svgEl, true));
    }
  }, [renderedSvg, title]);

  const fallbackGraph = useMemo(() => parseMermaidFallback(trimmedCode), [trimmedCode]);

  const adjustZoom = (delta: number): void => {
    setZoom((z) => Number(Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, z + delta)).toFixed(2)));
  };

  const handleDownloadSvg = (): void => {
    if (renderedSvg) {
      triggerFileDownload(downloadFilename, renderedSvg, "image/svg+xml");
      return;
    }
    if (fallbackSvgRef.current) {
      const serialized = new XMLSerializer().serializeToString(fallbackSvgRef.current);
      triggerFileDownload(downloadFilename, serialized, "image/svg+xml");
    }
  };

  const handleCopy = async (mode: "code" | "svg"): Promise<void> => {
    let payload = trimmedCode;
    if (mode === "svg") {
      payload =
        renderedSvg ||
        (fallbackSvgRef.current
          ? new XMLSerializer().serializeToString(fallbackSvgRef.current)
          : "");
    }
    if (!payload) return;
    const ok = await copyTextToClipboard(payload);
    if (ok) {
      setCopiedMode(mode);
      window.setTimeout(() => setCopiedMode(null), 1800);
    }
  };

  if (!trimmedCode) {
    return <p className="muted">No Mermaid diagram source available yet.</p>;
  }

  const cols = Math.min(4, Math.max(1, Math.ceil(Math.sqrt(fallbackGraph.nodes.length || 1))));
  const fallbackPos = new Map<string, { x: number; y: number }>();
  fallbackGraph.nodes.forEach((n, idx) => {
    const col = idx % cols;
    const row = Math.floor(idx / cols);
    fallbackPos.set(n.id, { x: 40 + col * 210, y: 36 + row * 105 });
  });
  const fbW = Math.max(560, cols * 210 + 60);
  const fbH = Math.max(200, Math.ceil(fallbackGraph.nodes.length / cols) * 105 + 60);

  return (
    <div className={expanded ? "diagram-frame orbis-expanded" : "diagram-frame"}>
      <div className="row-between" style={{ marginBottom: "0.6rem" }}>
        <small className="muted">
          <strong>Mermaid Rendered View · {title}</strong>
        </small>
        <div className="row-gap">
          <button
            type="button"
            aria-label="Mermaid zoom in"
            className="outline secondary btn-compact"
            onClick={() => adjustZoom(0.25)}
          >
            Zoom +
          </button>
          <span className="pill">{Math.round(zoom * 100)}%</span>
          <button
            type="button"
            aria-label="Mermaid zoom out"
            className="outline secondary btn-compact"
            onClick={() => adjustZoom(-0.25)}
          >
            Zoom −
          </button>
          <button
            type="button"
            className="outline secondary btn-compact"
            onClick={() => setZoom(1.0)}
          >
            Reset
          </button>
          <button
            type="button"
            className="outline secondary btn-compact"
            onClick={() => setExpanded((v) => !v)}
          >
            {expanded ? "Exit Fullscreen" : "Expand"}
          </button>
          <button
            type="button"
            className="outline secondary btn-compact"
            onClick={() => void handleCopy("code")}
          >
            {copiedMode === "code" ? "Copied Code!" : "Copy Mermaid"}
          </button>
          <button
            type="button"
            className="outline secondary btn-compact"
            onClick={() => void handleCopy("svg")}
          >
            {copiedMode === "svg" ? "Copied SVG!" : "Copy .svg"}
          </button>
          <button
            type="button"
            className="outline secondary btn-compact"
            onClick={handleDownloadSvg}
          >
            Download .svg
          </button>
          {onSwitchToCode ? (
            <button
              type="button"
              className="outline btn-compact"
              onClick={onSwitchToCode}
            >
              View / Edit Code
            </button>
          ) : null}
        </div>
      </div>

      <div className="mermaid-viewport overflow-auto">
        {renderedSvg ? (
          <div
            ref={svgHostRef}
            className="mermaid-svg-stage"
            style={{ transform: `scale(${zoom})`, transformOrigin: "top left" }}
          />
        ) : (
          <div style={{ transform: `scale(${zoom})`, transformOrigin: "top left" }}>
            <svg
              ref={fallbackSvgRef}
              xmlns="http://www.w3.org/2000/svg"
              role="img"
              aria-label={`Rendered Mermaid diagram for ${title}`}
              viewBox={`0 0 ${fbW} ${fbH}`}
              style={{ width: "100%", height: "auto", minWidth: "480px", display: "block" }}
            >
              <defs>
                <marker
                  id="mmd-arrow"
                  viewBox="0 0 10 10"
                  refX="8.5"
                  refY="5"
                  markerWidth="6.5"
                  markerHeight="6.5"
                  orient="auto-start-reverse"
                >
                  <path d="M 0 1 L 10 5 L 0 9 z" fill="var(--pico-primary, #0172ad)" />
                </marker>
              </defs>
              {fallbackGraph.edges.map((e, idx) => {
                const src = fallbackPos.get(e.from);
                const dst = fallbackPos.get(e.to);
                if (!src || !dst) return null;
                const x1 = src.x + 85;
                const y1 = src.y + 24;
                const x2 = dst.x + 85;
                const y2 = dst.y + 24;
                return (
                  <g key={`${e.from}-${e.to}-${idx}`}>
                    <line
                      x1={x1}
                      y1={y1}
                      x2={x2}
                      y2={y2}
                      stroke="var(--pico-primary, #0172ad)"
                      strokeWidth="1.6"
                      strokeOpacity="0.7"
                      markerEnd="url(#mmd-arrow)"
                    />
                    {e.label ? (
                      <text
                        x={(x1 + x2) / 2}
                        y={(y1 + y2) / 2 - 5}
                        fontSize="10"
                        textAnchor="middle"
                        fill="var(--pico-muted-color, #64748b)"
                      >
                        {e.label}
                      </text>
                    ) : null}
                  </g>
                );
              })}
              {fallbackGraph.nodes.map((n) => {
                const pos = fallbackPos.get(n.id);
                if (!pos) return null;
                return (
                  <g key={n.id}>
                    <rect
                      x={pos.x}
                      y={pos.y}
                      width={170}
                      height={48}
                      rx={8}
                      fill="var(--pico-card-background-color, #ffffff)"
                      stroke="var(--pico-primary, #0172ad)"
                      strokeWidth="1.6"
                    />
                    <text
                      x={pos.x + 85}
                      y={pos.y + 28}
                      fontSize="11.5"
                      fontWeight="700"
                      textAnchor="middle"
                      fill="var(--pico-color, #1e293b)"
                    >
                      {n.label.length > 22 ? `${n.label.slice(0, 21)}…` : n.label}
                    </text>
                  </g>
                );
              })}
            </svg>
            {renderError ? (
              <small className="muted" style={{ display: "block", padding: "0.35rem 0.6rem" }}>
                Rendered via lightweight SVG preview ({renderError}).
              </small>
            ) : null}
          </div>
        )}
      </div>
    </div>
  );
};
