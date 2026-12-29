"use client";

import { useId, useMemo, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Check, Copy, FileText, Sparkles } from "lucide-react";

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
}

export function CopilotAnswer({ answer, sources }: CopilotAnswerProps) {
  const [activeIndex, setActiveIndex] = useState<number | null>(null);
  const [copied, setCopied] = useState(false);
  const instanceId = useId();

  // Guarantee every source has a display number even if backend sends undefined
  const normalizedSources = useMemo(
    () =>
      sources.map((src, i) => ({
        ...src,
        displayIndex: src.index ?? i + 1,
      })),
    [sources]
  );

  const sourceMap = useMemo(
    () => new Map(normalizedSources.map((s) => [s.displayIndex, s])),
    [normalizedSources]
  );

  // Turn [1], [2] into markdown links so react-markdown renders them as buttons
  const processedAnswer = useMemo(
    () => answer.replace(/\[(\d+)\]/g, "[[$1]](#cite-$1)"),
    [answer]
  );

  const handleCitationClick = (idx: number) => {
    setActiveIndex(idx);
    const el = document.getElementById(`${instanceId}-source-${idx}`);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
    setTimeout(() => {
      setActiveIndex((prev) => (prev === idx ? null : prev));
    }, 2500);
  };

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(answer);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      const textarea = document.createElement("textarea");
      textarea.value = answer;
      textarea.style.position = "fixed";
      textarea.style.opacity = "0";
      document.body.appendChild(textarea);
      textarea.select();
      document.execCommand("copy");
      document.body.removeChild(textarea);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  };

  return (
    <div className="space-y-4">
      {/* Answer rendered as clean Markdown with clickable [1], [2] badges */}
      <div className="prose prose-sm max-w-none text-zinc-800 dark:prose-invert dark:text-zinc-200 prose-p:leading-relaxed prose-ul:my-2 prose-li:my-0.5">
        <ReactMarkdown
          remarkPlugins={[remarkGfm]}
          components={{
            a: ({ href, children }) => {
              if (href?.startsWith("#cite-")) {
                const idx = Number(href.replace("#cite-", ""));
                if (!sourceMap.has(idx)) {
                  return <span>[{idx}]</span>;
                }
                const isActive = activeIndex === idx;
                return (
                  <button
                    type="button"
                    onClick={() => handleCitationClick(idx)}
                    className={`mx-0.5 inline-flex items-center rounded-md px-1.5 py-0.5 text-[11px] font-semibold align-baseline transition-colors cursor-pointer ${
                      isActive
                        ? "bg-blue-600 text-white"
                        : "bg-blue-50 text-blue-700 ring-1 ring-inset ring-blue-200 hover:bg-blue-100 dark:bg-blue-900/40 dark:text-blue-300 dark:ring-blue-800"
                    }`}
                    title={`Jump to source [${idx}]`}
                  >
                    {idx}
                  </button>
                );
              }
              return (
                <a
                  href={href}
                  target="_blank"
                  rel="noreferrer"
                  className="text-blue-600 underline hover:text-blue-800 dark:text-blue-400"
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

      {/* Action bar: Copy button */}
      <div className="flex items-center justify-end">
        <button
          type="button"
          onClick={handleCopy}
          aria-label={copied ? "Copied" : "Copy answer"}
          title={copied ? "Copied" : "Copy answer"}
          className="inline-flex items-center gap-1.5 rounded-lg px-2 py-1 text-xs font-medium text-zinc-500 transition hover:bg-zinc-100 hover:text-zinc-900 dark:text-zinc-400 dark:hover:bg-zinc-800 dark:hover:text-zinc-100 cursor-pointer"
        >
          {copied ? (
            <>
              <Check className="h-3.5 w-3.5 text-emerald-500" />
              <span className="text-emerald-600 dark:text-emerald-400">Copied</span>
            </>
          ) : (
            <>
              <Copy className="h-3.5 w-3.5" />
              <span>Copy</span>
            </>
          )}
        </button>
      </div>

      {/* Source cards */}
      {normalizedSources.length > 0 && (
        <div className="border-t border-zinc-200 pt-3 dark:border-zinc-800">
          <p className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-zinc-500">
            Sources
          </p>
          <div className="grid gap-2 sm:grid-cols-2">
            {normalizedSources.map((src) => {
              const isActive = activeIndex === src.displayIndex;
              return (
                <div
                  key={`${src.displayIndex}-${src.source}-${src.chunk_index}`}
                  id={`${instanceId}-source-${src.displayIndex}`}
                  onClick={() => setActiveIndex(src.displayIndex)}
                  className={`flex cursor-pointer items-start gap-2.5 rounded-xl border p-2.5 text-xs transition-all duration-200 ${
                    isActive
                      ? "border-blue-500 bg-blue-50/70 ring-2 ring-blue-200 dark:border-blue-400 dark:bg-blue-950/30 dark:ring-blue-900"
                      : "border-zinc-200 bg-zinc-50/70 hover:border-zinc-300 dark:border-zinc-800 dark:bg-zinc-900"
                  }`}
                >
                  <span
                    className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-md text-[11px] font-bold ${
                      isActive
                        ? "bg-blue-600 text-white"
                        : "bg-zinc-200 text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300"
                    }`}
                  >
                    {src.displayIndex}
                  </span>

                  <div className="min-w-0 flex-1">
                    <div className="flex items-center justify-between gap-2">
                      <span className="flex items-center gap-1 truncate font-semibold text-zinc-900 dark:text-zinc-100">
                        <FileText className="h-3.5 w-3.5 shrink-0 text-zinc-400" />
                        <span className="truncate">{src.source}</span>
                      </span>
                      {src.rerank_score != null && (
                        <span className="inline-flex shrink-0 items-center gap-0.5 rounded bg-zinc-200/80 px-1.5 py-0.5 text-[10px] font-medium text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300">
                          <Sparkles className="h-2.5 w-2.5" />
                          {src.rerank_score.toFixed(2)}
                        </span>
                      )}
                    </div>
                    <div className="mt-0.5 text-[11px] text-zinc-500">
                      {src.page != null ? `Page ${src.page} · ` : ""}
                      Chunk {src.chunk_index}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}