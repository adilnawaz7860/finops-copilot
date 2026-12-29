"use client";

import { useEffect, useRef, useState } from "react";
import {
  CopilotAnswer,
  type SourceCitation,
} from "@/components/CopilotAnswer";
import {
  FileUp,
  Loader2,
  SendHorizontal,
  Sparkles,
  LogOut,
  Trash2,
} from "lucide-react";
import { AuthForm } from "@/components/AuthForm";

const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8001";

interface InterruptPayload {
  action: string;
  args: Record<string, unknown>;
  message: string;
}

interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  sources?: SourceCitation[];
  isError?: boolean;
  interrupt?: InterruptPayload;
  threadId?: string;
}

const SUGGESTED_PROMPTS = [
  "where is my refunds",
  "what is the settlement cycle",
  "what is the balance for M-101",
];

export default function Home() {
  const [query, setQuery] = useState("");
  const [tenantId, setTenantId] = useState("default");
  const [messages, setMessages] = useState<Message[]>([]);
  const [loading, setLoading] = useState(false);
  const [resumingId, setResumingId] = useState<string | null>(null);
  const [threadId, setThreadId] = useState("");
  const [token, setToken] = useState<string | null>(null);

  // Prompt history state for Up/Down arrow navigation
  const [history, setHistory] = useState<string[]>([]);
  const [historyIndex, setHistoryIndex] = useState(-1);
  const draftRef = useRef("");

  useEffect(() => {
    const saved = localStorage.getItem("finops_token");
    if (saved) setToken(saved);
  }, []);

  useEffect(() => {
    setThreadId(crypto.randomUUID());
  }, []);

  const [uploading, setUploading] = useState(false);
  const [uploadStatus, setUploadStatus] = useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);

  const fileInputRef = useRef<HTMLInputElement>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  const sendMessage = async (textToSend?: string) => {
    const trimmed = (textToSend ?? query).trim();
    if (!trimmed || loading) return;

    // Record prompt in history (skip consecutive duplicates)
    setHistory((prev) =>
      prev[prev.length - 1] === trimmed ? prev : [...prev, trimmed]
    );
    setHistoryIndex(-1);
    draftRef.current = "";

    const userMsg: Message = {
      id: crypto.randomUUID(),
      role: "user",
      content: trimmed,
    };

    setMessages((prev) => [...prev, userMsg]);
    if (!textToSend) setQuery("");
    setLoading(true);

    try {
      const activeToken = token ?? localStorage.getItem("finops_token");

      const res = await fetch(`${API_BASE}/copilot`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(activeToken ? { Authorization: `Bearer ${activeToken}` } : {}),
        },
        body: JSON.stringify({
          query: trimmed,
          tenant_id: tenantId,
          thread_id: threadId,
        }),
      });

      if (res.status === 401) {
        localStorage.removeItem("finops_token");
        setToken(null);
        throw new Error("Session expired. Please sign in again.");
      }

      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();

      setMessages((prev) => [
        ...prev,
        data.status === "interrupted"
          ? {
              id: crypto.randomUUID(),
              role: "assistant",
              content: "",
              sources: data.sources ?? [],
              interrupt: data.interrupt,
              threadId: data.thread_id,
            }
          : {
              id: crypto.randomUUID(),
              role: "assistant",
              content: data.answer,
              sources: data.sources ?? [],
            },
      ]);
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          id: crypto.randomUUID(),
          role: "assistant",
          content: `Error talking to backend: ${err instanceof Error ? err.message : "Unknown error"}`,
          sources: [],
          isError: true,
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  const handleResume = async (
    msgId: string,
    msgThreadId: string,
    approved: boolean
  ) => {
    setResumingId(msgId);
    try {
      const activeToken = token ?? localStorage.getItem("finops_token");

      const res = await fetch(`${API_BASE}/copilot/resume`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(activeToken ? { Authorization: `Bearer ${activeToken}` } : {}),
        },
        body: JSON.stringify({ thread_id: msgThreadId, approved }),
      });

      if (res.status === 401) {
        localStorage.removeItem("finops_token");
        setToken(null);
        throw new Error("Session expired. Please sign in again.");
      }

      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();

      setMessages((prev) =>
        prev.map((m) =>
          m.id === msgId
            ? data.status === "interrupted"
              ? {
                  ...m,
                  interrupt: data.interrupt,
                  sources: data.sources ?? [],
                }
              : {
                  ...m,
                  interrupt: undefined,
                  content: data.answer,
                  sources: data.sources ?? [],
                }
            : m
        )
      );
    } catch (err) {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === msgId
            ? {
                ...m,
                interrupt: undefined,
                isError: true,
                content: `Error resuming action: ${err instanceof Error ? err.message : "Unknown error"}`,
              }
            : m
        )
      );
    } finally {
      setResumingId(null);
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    sendMessage();
  };

  const handleInputKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "ArrowUp") {
      if (history.length === 0) return;
      e.preventDefault();

      if (historyIndex === -1) {
        draftRef.current = query;
        const nextIdx = history.length - 1;
        setHistoryIndex(nextIdx);
        setQuery(history[nextIdx]);
      } else if (historyIndex > 0) {
        const nextIdx = historyIndex - 1;
        setHistoryIndex(nextIdx);
        setQuery(history[nextIdx]);
      }
      return;
    }

    if (e.key === "ArrowDown") {
      if (historyIndex === -1) return;
      e.preventDefault();

      if (historyIndex < history.length - 1) {
        const nextIdx = historyIndex + 1;
        setHistoryIndex(nextIdx);
        setQuery(history[nextIdx]);
      } else {
        setHistoryIndex(-1);
        setQuery(draftRef.current);
      }
    }
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    setUploading(true);
    setUploadStatus(null);

    try {
      const formData = new FormData();
      formData.append("file", file);
      formData.append("tenant_id", tenantId);

      const res = await fetch(`${API_BASE}/documents/upload`, {
        method: "POST",
        body: formData,
      });

      if (!res.ok) throw new Error(`Upload failed (HTTP ${res.status})`);
      setUploadStatus({
        type: "success",
        text: `Uploaded "${file.name}" to tenant "${tenantId}".`,
      });
    } catch (err) {
      setUploadStatus({
        type: "error",
        text: err instanceof Error ? err.message : "Upload failed",
      });
    } finally {
      setUploading(false);
      e.target.value = "";
      setTimeout(() => setUploadStatus(null), 4000);
    }
  };

  const handleLogout = () => {
    localStorage.removeItem("finops_token");
    setToken(null);
    setMessages([]);
    setQuery("");
    setHistory([]);
    setHistoryIndex(-1);
    draftRef.current = "";
    setThreadId(crypto.randomUUID());
  };

  if (!token) {
    return (
      <AuthForm
        onSuccess={(newToken) => {
          setToken(newToken);
        }}
      />
    );
  }

  return (
    <main className="mx-auto flex h-screen max-w-3xl flex-col px-4 py-4 sm:px-6 sm:py-6">
      {/* Header */}
      <header className="mb-4 flex flex-wrap items-center justify-between gap-3 border-b border-zinc-200 pb-4 dark:border-zinc-800">
        <div className="flex min-w-0 items-center gap-2.5">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-blue-600 text-white">
            <Sparkles className="h-4 w-4" />
          </div>
          <h1 className="truncate text-base font-semibold tracking-tight text-zinc-900 dark:text-zinc-100 sm:text-lg">
            Financial Operations Copilot
          </h1>
        </div>

        <div className="flex shrink-0 items-center gap-2">
          <label className="sr-only" htmlFor="tenant-id-input">
            Tenant ID
          </label>
          <input
            id="tenant-id-input"
            value={tenantId}
            onChange={(e) => setTenantId(e.target.value)}
            placeholder="tenant_id"
            className="w-24 rounded-lg border border-zinc-300 bg-white px-2.5 py-1.5 text-xs font-medium text-zinc-800 focus:border-blue-500 focus:outline-none dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-200"
          />

          <input
            ref={fileInputRef}
            type="file"
            accept="application/pdf"
            onChange={handleFileUpload}
            className="hidden"
          />
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            disabled={uploading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-300 bg-white px-2.5 py-1.5 text-xs font-medium text-zinc-700 transition hover:bg-zinc-50 disabled:opacity-50 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-200 dark:hover:bg-zinc-800"
          >
            {uploading ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <FileUp className="h-3.5 w-3.5" />
            )}
            <span className="hidden sm:inline">Upload PDF</span>
          </button>

          {messages.length > 0 && (
            <button
              type="button"
              onClick={() => {
                setMessages([]);
                setHistoryIndex(-1);
                draftRef.current = "";
                setThreadId(crypto.randomUUID());
              }}
              title="Clear chat"
              className="inline-flex items-center justify-center rounded-lg border border-zinc-300 bg-white p-1.5 text-zinc-500 transition hover:bg-zinc-50 hover:text-zinc-800 dark:border-zinc-700 dark:bg-zinc-900 dark:hover:bg-zinc-800 dark:hover:text-zinc-200"
            >
              <Trash2 className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
        <button
          type="button"
          onClick={handleLogout}
          title="Sign out"
          className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-300 bg-white px-2.5 py-1.5 text-xs font-medium text-zinc-700 transition hover:bg-zinc-50 hover:text-zinc-900 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-200 dark:hover:bg-zinc-800"
        >
          <LogOut className="h-3.5 w-3.5" />
          <span className="hidden sm:inline">Logout</span>
        </button>
      </header>

      {/* Upload feedback toast */}
      {uploadStatus && (
        <div
          className={`mb-3 rounded-lg border px-3 py-2 text-xs font-medium ${
            uploadStatus.type === "success"
              ? "border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-300"
              : "border-red-200 bg-red-50 text-red-700 dark:border-red-800 dark:bg-red-950/40 dark:text-red-300"
          }`}
        >
          {uploadStatus.text}
        </div>
      )}

      {/* Messages area */}
      <div className="flex-1 space-y-5 overflow-y-auto pr-1 pb-4">
        {messages.length === 0 ? (
          <div className="flex h-full flex-col items-center justify-center px-4 text-center">
            <p className="text-sm font-medium text-zinc-700 dark:text-zinc-300">
              Ask about uploaded policies or merchant balances
            </p>
            <p className="mt-1 text-xs text-zinc-500">
              Active tenant: <span className="font-mono">{tenantId}</span>
            </p>
            <div className="mt-4 flex flex-wrap justify-center gap-2">
              {SUGGESTED_PROMPTS.map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  onClick={() => sendMessage(prompt)}
                  className="rounded-full border border-zinc-200 bg-zinc-50 px-3 py-1.5 text-xs text-zinc-700 transition hover:border-blue-300 hover:bg-blue-50 hover:text-blue-700 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300 dark:hover:border-blue-700 dark:hover:bg-blue-950/40"
                >
                  {prompt}
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((msg) => (
            <div
              key={msg.id}
              className={
                msg.role === "user"
                  ? "ml-auto max-w-[82%] rounded-2xl rounded-tr-sm bg-zinc-900 px-4 py-2.5 text-sm text-white shadow-sm dark:bg-zinc-100 dark:text-zinc-900"
                  : msg.isError
                    ? "rounded-2xl border border-red-200 bg-red-50 p-4 text-sm text-red-700 dark:border-red-900 dark:bg-red-950/40 dark:text-red-300"
                    : "rounded-2xl border border-zinc-200 bg-white p-4 shadow-sm dark:border-zinc-800 dark:bg-zinc-950"
              }
            >
              {msg.role === "user" ? (
                msg.content
              ) : msg.isError ? (
                msg.content
              ) : msg.interrupt ? (
                <div className="space-y-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold uppercase tracking-wider text-amber-600 dark:text-amber-400">
                      Approval Required
                    </span>
                    <span className="rounded bg-amber-100 px-2 py-0.5 font-mono text-[11px] font-medium text-amber-800 dark:bg-amber-900/40 dark:text-amber-300">
                      {msg.interrupt.action}
                    </span>
                  </div>
                  <p className="text-sm text-zinc-700 dark:text-zinc-300">
                    {msg.interrupt.message}
                  </p>
                  <pre className="overflow-x-auto rounded-lg bg-zinc-100 p-2.5 font-mono text-xs text-zinc-800 dark:bg-zinc-900 dark:text-zinc-200">
                    {JSON.stringify(msg.interrupt.args, null, 2)}
                  </pre>
                  <div className="flex items-center gap-2 pt-1">
                    <button
                      type="button"
                      disabled={resumingId === msg.id}
                      onClick={() => handleResume(msg.id, msg.threadId!, true)}
                      className="rounded-lg bg-emerald-600 px-3.5 py-1.5 text-xs font-medium text-white transition hover:bg-emerald-700 disabled:opacity-50"
                    >
                      {resumingId === msg.id ? "Processing..." : "Approve"}
                    </button>
                    <button
                      type="button"
                      disabled={resumingId === msg.id}
                      onClick={() => handleResume(msg.id, msg.threadId!, false)}
                      className="rounded-lg border border-zinc-300 bg-white px-3.5 py-1.5 text-xs font-medium text-zinc-700 transition hover:bg-zinc-50 disabled:opacity-50 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-300 dark:hover:bg-zinc-800"
                    >
                      Reject
                    </button>
                  </div>
                </div>
              ) : (
                <CopilotAnswer
                  answer={msg.content}
                  sources={msg.sources ?? []}
                />
              )}
            </div>
          ))
        )}

        {loading && (
          <div className="flex items-center gap-2 rounded-xl border border-zinc-200 bg-zinc-50 px-4 py-3 text-xs text-zinc-500 dark:border-zinc-800 dark:bg-zinc-900">
            <Loader2 className="h-3.5 w-3.5 animate-spin text-blue-600" />
            <span>Searching documents and generating answer...</span>
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {/* Input form */}
      <form
        onSubmit={handleSubmit}
        className="flex gap-2 border-t border-zinc-200 pt-4 dark:border-zinc-800"
      >
        <input
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            if (historyIndex !== -1) setHistoryIndex(-1);
          }}
          onKeyDown={handleInputKeyDown}
          placeholder="Ask about your uploaded PDFs or a merchant ID (e.g., M-101)..."
          disabled={loading}
          className="flex-1 rounded-xl border border-zinc-300 bg-white px-3.5 py-2.5 text-sm focus:border-blue-500 focus:outline-none disabled:opacity-60 dark:border-zinc-700 dark:bg-zinc-900"
        />
        <button
          type="submit"
          disabled={loading || !query.trim()}
          className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-4 py-2.5 text-sm font-medium text-white transition hover:bg-blue-700 disabled:opacity-50"
        >
          <SendHorizontal className="h-4 w-4" />
          <span className="hidden sm:inline">Send</span>
        </button>
      </form>
    </main>
  );
}