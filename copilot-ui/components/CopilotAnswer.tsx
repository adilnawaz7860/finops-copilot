"use client";

import { useId, useMemo, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Check, Copy, ThumbsDown, ThumbsUp } from "lucide-react";

export interface SourceCitation {
  index?: number; // made optional in case backend omits or renames it
  source: string;
  page?: number | null;
  chunk_index: number;
  similarity?: number | null;
  text_score?: number | null;
  rrf_score?: number | null;
  rerank_score?: number | null;
}

interface CopilotAnswerProps {
  answer: string;
  sources: SourceCitation[];
  onFeedback?: (value: "up" | "down") => void; // buttons show only if passed
}

const PREVIEW_COUNT = 4;

const scoreLabels = [
  ["similarity", "Similarity"],
  ["text_score", "Text match"],
  ["rrf_score", "RRF"],
  ["rerank_score", "Rerank"],
] as const;

const focusRing =
  "focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-600 dark:focus-visible:ring-teal-400";

export function CopilotAnswer({ answer, sources, onFeedback }: CopilotAnswerProps) {
  const [activeIndex, setActiveIndex] = useState<number | null>(null);
  const [copied, setCopied] = useState(false);
  const [openRow, setOpenRow] = useState<number | null>(null);
  const [showAll, setShowAll] = useState(false);
  const [feedback, setFeedback] = useState<"up" | "down" | null>(null);
  const highlightTimer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const instanceId = useId();

  // Guarantee every source has a display number even if backend sends undefined
  const normalizedSources = useMemo(
    () => sources.map((src, i) => ({ ...src, displayIndex: src.index ?? i + 1 })),
    [sources]
  );

  const knownIndexes = useMemo(
    () => new Set(normalizedSources.map((s) => s.displayIndex)),
    [normalizedSources]
  );

  // Turn [1], [2] into markdown links so react-markdown renders them as buttons
  const processedAnswer = useMemo(
    () => answer.replace(/\[(\d+)\]/g, "[[$1]](#cite-$1)"),
    [answer]
  );

  const handleCitationClick = (idx: number) => {
    setActiveIndex(idx);
    setShowAll(true);
    // wait a frame so a hidden row exists before scrolling to it
    requestAnimationFrame(() =>
      document
        .getElementById(`${instanceId}-source-${idx}`)
        ?.scrollIntoView({ behavior: "smooth", block: "nearest" })
    );
    clearTimeout(highlightTimer.current);
    highlightTimer.current = setTimeout(() => setActiveIndex(null), 2500);
  };

  const handleCopy = async (withSources = false) => {
    const list = normalizedSources
      .map((s) => `[${s.displayIndex}] ${s.source}${s.page != null ? `, page ${s.page}` : ""}`)
      .join("\n");
    const text = withSources ? `${answer}\n\nSources\n${list}` : answer;
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const textarea = document.createElement("textarea");
      textarea.value = text;
      textarea.style.position = "fixed";
      textarea.style.opacity = "0";
      document.body.appendChild(textarea);
      textarea.select();
      document.execCommand("copy");
      document.body.removeChild(textarea);
    }
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const buttonClass = `cursor-pointer rounded-md px-2 py-1 transition-colors hover:bg-stone-100 hover:text-stone-900 dark:hover:bg-stone-800 dark:hover:text-stone-100 ${focusRing}`;

  return (
    <div className="max-w-2xl">
      <div className="prose prose-stone max-w-none text-[15px] leading-7 text-stone-800 dark:prose-invert dark:text-stone-200 prose-headings:font-semibold prose-headings:tracking-tight prose-li:my-1 prose-li:marker:text-teal-700 dark:prose-li:marker:text-teal-400">
        <ReactMarkdown
          remarkPlugins={[remarkGfm]}
          components={{
            a: ({ href, children }) => {
              if (href?.startsWith("#cite-")) {
                const idx = Number(href.replace("#cite-", ""));
                if (!knownIndexes.has(idx)) return <span>[{idx}]</span>;
                return (
                  <sup className="ml-0.5">
                    <button
                      type="button"
                      onClick={() => handleCitationClick(idx)}
                      aria-label={`Show source ${idx}`}
                      className={`min-w-[18px] cursor-pointer rounded px-1 text-[11px] font-semibold tabular-nums transition-colors ${focusRing} ${
                        activeIndex === idx
                          ? "bg-teal-700 text-white dark:bg-teal-400 dark:text-stone-950"
                          : "text-teal-700 hover:bg-teal-100 dark:text-teal-400 dark:hover:bg-teal-950"
                      }`}
                    >
                      {idx}
                    </button>
                  </sup>
                );
              }
              return (
                <a
                  href={href}
                  target="_blank"
                  rel="noreferrer"
                  className="text-teal-700 underline decoration-teal-700/30 underline-offset-2 hover:decoration-teal-700 dark:text-teal-400"
                >
                  {children}
                </a>
              );
            },
          }}
        >
          {processedAnswer}
        </ReactMarkdown>
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-1 text-xs text-stone-500 dark:text-stone-400">
        <button type="button" onClick={() => handleCopy()} className={buttonClass}>
          <span className="inline-flex items-center gap-1.5">
            {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
            {copied ? "Copied" : "Copy answer"}
          </span>
        </button>
        {normalizedSources.length > 0 && (
          <button type="button" onClick={() => handleCopy(true)} className={buttonClass}>
            Copy with sources
          </button>
        )}
        {onFeedback &&
          (["up", "down"] as const).map((value) => {
            const Icon = value === "up" ? ThumbsUp : ThumbsDown;
            return (
              <button
                key={value}
                type="button"
                aria-label={value === "up" ? "Good answer" : "Bad answer"}
                aria-pressed={feedback === value}
                onClick={() => {
                  setFeedback(value);
                  onFeedback(value);
                }}
                className={`${buttonClass} ${feedback === value ? "text-teal-700 dark:text-teal-400" : ""}`}
              >
                <Icon className="h-3.5 w-3.5" />
              </button>
            );
          })}
      </div>

      {normalizedSources.length > 0 && (
        <section className="mt-5 border-t border-stone-200 pt-4 dark:border-stone-800">
          <h3 className="mb-1 text-sm font-semibold text-stone-900 dark:text-stone-100">
            Sources
          </h3>
          <ol>
            {(showAll ? normalizedSources : normalizedSources.slice(0, PREVIEW_COUNT)).map((src) => {
              const isActive = activeIndex === src.displayIndex;
              return (
                <li
                  key={`${src.displayIndex}-${src.source}-${src.chunk_index}`}
                  id={`${instanceId}-source-${src.displayIndex}`}
                  onClick={() => setActiveIndex(src.displayIndex)}
                  className={`flex cursor-pointer flex-wrap items-baseline gap-3 rounded-md border-l-2 py-2 pl-3 pr-2 text-[13px] transition-colors ${
                    isActive
                      ? "border-teal-600 bg-teal-50 dark:border-teal-400 dark:bg-teal-950/40"
                      : "border-transparent"
                  }`}
                >
                  <span className="w-4 shrink-0 font-semibold tabular-nums text-teal-700 dark:text-teal-400">
                    {src.displayIndex}
                  </span>
                  <span
                    className="min-w-0 flex-1 truncate text-stone-800 dark:text-stone-200"
                    title={src.source}
                  >
                    {src.source}
                  </span>
                  <span className="shrink-0 text-xs text-stone-500 dark:text-stone-400">
                    {src.page != null && `Page ${src.page}, `}chunk {src.chunk_index}
                  </span>
                  {src.rerank_score != null && (
                    <span
                      className="shrink-0 text-xs tabular-nums text-stone-400 dark:text-stone-500"
                      title="Rerank score"
                    >
                      {src.rerank_score.toFixed(2)}
                    </span>
                  )}
                  <button
                    type="button"
                    aria-expanded={openRow === src.displayIndex}
                    onClick={() =>
                      setOpenRow(openRow === src.displayIndex ? null : src.displayIndex)
                    }
                    className={`shrink-0 text-xs text-teal-700 dark:text-teal-400 ${buttonClass}`}
                  >
                    {openRow === src.displayIndex ? "Hide" : "Scores"}
                  </button>
                  {openRow === src.displayIndex && (
                    <dl className="flex w-full flex-wrap gap-x-4 gap-y-1 pl-7 text-xs text-stone-500 dark:text-stone-400">
                      {scoreLabels.map(([key, label]) => (
                        <div key={key} className="flex gap-1">
                          <dt>{label}</dt>
                          <dd className="tabular-nums">{src[key]?.toFixed(3) ?? "n/a"}</dd>
                        </div>
                      ))}
                    </dl>
                  )}
                </li>
              );
            })}
          </ol>
          {normalizedSources.length > PREVIEW_COUNT && (
            <button
              type="button"
              onClick={() => setShowAll(!showAll)}
              className={`mt-1 text-xs text-stone-500 dark:text-stone-400 ${buttonClass}`}
            >
              {showAll ? "Show fewer" : `Show all ${normalizedSources.length} sources`}
            </button>
          )}
        </section>
      )}
    </div>
  );
}