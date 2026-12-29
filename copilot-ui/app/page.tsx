"use client";

import { useEffect, useRef, useState } from "react";
import { CopilotAnswer, type SourceCitation } from "@/components/CopilotAnswer";
import { FileUp, Loader2, SendHorizontal, LogOut, Trash2 } from "lucide-react";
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

const focusRing =
  "focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-600 dark:focus-visible:ring-teal-400";

const ghostButton = `inline-flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-medium text-stone-600 transition-colors hover:bg-stone-100 hover:text-stone-900 disabled:opacity-50 dark:text-stone-400 dark:hover:bg-stone-800 dark:hover:text-stone-100 ${focusRing}`;

const field =
  "border border-stone-300 bg-white text-stone-900 focus:border-teal-600 focus:outline-none focus:ring-1 focus:ring-teal-600 dark:border-stone-700 dark:bg-stone-900 dark:text-stone-100";

export default function Home() {
  const [query, setQuery] = useState("");
  const [tenantId, setTenantId] = useState("default");
  const [messages, setMessages] = useState<Message[]>([]);
  const [loading, setLoading] = useState(false);
  const [resumingId, setResumingId] = useState<string | null>(null);
  const [threadId, setThreadId] = useState("");
  const [token, setToken] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadStatus, setUploadStatus] = useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);

  // Prompt history state for Up/Down arrow navigation
  const [history, setHistory] = useState<string[]>([]);
  const [historyIndex, setHistoryIndex] = useState(-1);
  const draftRef = useRef("");
  const fileInputRef = useRef<HTMLInputElement>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const saved = localStorage.getItem("finops_token");
    if (saved) setToken(saved);
    setThreadId(crypto.randomUUID());
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  const authHeader = (): Record<string, string> => {
    const active = token ?? localStorage.getItem("finops_token");
    return active ? { Authorization: `Bearer ${active}` } : {};
  };

  const postJson = async (path: string, body: object) => {
    const res = await fetch(`${API_BASE}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", ...authHeader() },
      body: JSON.stringify(body),
    });
    if (res.status === 401) {
      localStorage.removeItem("finops_token");
      setToken(null);
      throw new Error("Session expired. Please sign in again.");
    }
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  };

  const sendMessage = async (textToSend?: string) => {
    const trimmed = (textToSend ?? query).trim();
    if (!trimmed || loading) return;

    // Record prompt in history (skip consecutive duplicates)
    setHistory((prev) =>
      prev[prev.length - 1] === trimmed ? prev : [...prev, trimmed]
    );
    setHistoryIndex(-1);
    draftRef.current = "";

    setMessages((prev) => [
      ...prev,
      { id: crypto.randomUUID(), role: "user", content: trimmed },
    ]);
    if (!textToSend) setQuery("");
    setLoading(true);

    try {
      const data = await postJson("/copilot", {
        query: trimmed,
        tenant_id: tenantId,
        thread_id: threadId,
      });
      const interrupted = data.status === "interrupted";
      setMessages((prev) => [
        ...prev,
        {
          id: crypto.randomUUID(),
          role: "assistant",
          content: interrupted ? "" : data.answer,
          sources: data.sources ?? [],
          interrupt: interrupted ? data.interrupt : undefined,
          threadId: interrupted ? data.thread_id : undefined,
        },
      ]);
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          id: crypto.randomUUID(),
          role: "assistant",
          content: `Error talking to backend: ${err instanceof Error ? err.message : "Unknown error"}`,
          isError: true,
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  const handleResume = async (msgId: string, msgThreadId: string, approved: boolean) => {
    setResumingId(msgId);
    const update = (changes: Partial<Message>) =>
      setMessages((prev) => prev.map((m) => (m.id === msgId ? { ...m, ...changes } : m)));

    try {
      const data = await postJson("/copilot/resume", { thread_id: msgThreadId, approved });
      update(
        data.status === "interrupted"
          ? { interrupt: data.interrupt, sources: data.sources ?? [] }
          : { interrupt: undefined, content: data.answer, sources: data.sources ?? [] }
      );
    } catch (err) {
      update({
        interrupt: undefined,
        isError: true,
        content: `Error resuming action: ${err instanceof Error ? err.message : "Unknown error"}`,
      });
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
      if (historyIndex === -1) draftRef.current = query;
      const next =
        historyIndex === -1 ? history.length - 1 : Math.max(historyIndex - 1, 0);
      setHistoryIndex(next);
      setQuery(history[next]);
    } else if (e.key === "ArrowDown" && historyIndex !== -1) {
      e.preventDefault();
      const next = historyIndex < history.length - 1 ? historyIndex + 1 : -1;
      setHistoryIndex(next);
      setQuery(next === -1 ? draftRef.current : history[next]);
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
        headers: authHeader(),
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

  const resetChat = () => {
    setMessages([]);
    setHistoryIndex(-1);
    draftRef.current = "";
    setThreadId(crypto.randomUUID());
  };

  const handleLogout = () => {
    localStorage.removeItem("finops_token");
    setToken(null);
    setQuery("");
    setHistory([]);
    resetChat();
  };

  if (!token) return <AuthForm onSuccess={setToken} />;

  return (
    <main className="mx-auto flex h-dvh max-w-3xl flex-col px-4 py-4 sm:px-6">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-stone-200 pb-3 dark:border-stone-800">
        <h1 className="text-base font-semibold tracking-tight text-stone-900 dark:text-stone-100">
          Financial Operations Copilot
        </h1>

        <div className="flex items-center gap-1">
          <label className="sr-only" htmlFor="tenant-id-input">
            Tenant ID
          </label>
          <input
            id="tenant-id-input"
            value={tenantId}
            onChange={(e) => setTenantId(e.target.value)}
            placeholder="Tenant ID"
            className={`w-24 rounded-md px-2.5 py-1 text-xs ${field}`}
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
            aria-label="Upload PDF"
            className={ghostButton}
          >
            {uploading ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <FileUp className="h-3.5 w-3.5" />
            )}
            <span className="hidden sm:inline">Upload PDF</span>
          </button>
          {messages.length > 0 && (
            <button type="button" onClick={resetChat} aria-label="Clear chat" title="Clear chat" className={ghostButton}>
              <Trash2 className="h-3.5 w-3.5" />
            </button>
          )}
          <button type="button" onClick={handleLogout} aria-label="Sign out" title="Sign out" className={ghostButton}>
            <LogOut className="h-3.5 w-3.5" />
          </button>
        </div>
      </header>

      {uploadStatus && (
        <p
          role="status"
          className={`mt-3 rounded-md px-3 py-2 text-xs ${
            uploadStatus.type === "success"
              ? "bg-teal-50 text-teal-800 dark:bg-teal-950/40 dark:text-teal-300"
              : "bg-red-50 text-red-700 dark:bg-red-950/40 dark:text-red-300"
          }`}
        >
          {uploadStatus.text}
        </p>
      )}

      <div className="flex-1 space-y-6 overflow-y-auto py-5 pr-1">
        {messages.length === 0 ? (
          <div className="flex h-full flex-col justify-end">
            <h2 className="text-2xl font-semibold tracking-tight text-stone-900 dark:text-stone-100">
              Ask about policies or merchant balances
            </h2>
            <p className="mt-1 text-sm text-stone-500">Searching tenant {tenantId}</p>
            <div className="mt-5 divide-y divide-stone-200 border-y border-stone-200 dark:divide-stone-800 dark:border-stone-800">
              {SUGGESTED_PROMPTS.map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  onClick={() => sendMessage(prompt)}
                  className={`block w-full px-1 py-3 text-left text-sm text-stone-700 transition-colors hover:text-teal-700 dark:text-stone-300 dark:hover:text-teal-400 ${focusRing}`}
                >
                  {prompt}
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((msg) =>
            msg.role === "user" ? (
              <div
                key={msg.id}
                className="ml-auto w-fit max-w-[82%] rounded-2xl rounded-br-sm bg-teal-800 px-4 py-2.5 text-sm text-white dark:bg-teal-900"
              >
                {msg.content}
              </div>
            ) : msg.isError ? (
              <div
                key={msg.id}
                role="alert"
                className="border-l-2 border-red-500 pl-3 text-sm text-red-700 dark:text-red-300"
              >
                {msg.content}
              </div>
            ) : msg.interrupt ? (
              <div
                key={msg.id}
                className="space-y-3 rounded-lg border border-amber-300 bg-amber-50/60 p-4 dark:border-amber-800 dark:bg-amber-950/20"
              >
                <h3 className="text-sm font-semibold text-amber-800 dark:text-amber-300">
                  Approval required: {msg.interrupt.action}
                </h3>
                <p className="text-sm text-stone-800 dark:text-stone-200">
                  {msg.interrupt.message}
                </p>
                <pre className="overflow-x-auto rounded-md bg-white p-3 text-xs text-stone-800 dark:bg-stone-900 dark:text-stone-200">
                  {JSON.stringify(msg.interrupt.args, null, 2)}
                </pre>
                <div className="flex gap-2">
                  <button
                    type="button"
                    disabled={resumingId !== null}
                    onClick={() => handleResume(msg.id, msg.threadId!, true)}
                    className={`rounded-md bg-teal-700 px-4 py-1.5 text-xs font-medium text-white hover:bg-teal-800 disabled:opacity-50 ${focusRing}`}
                  >
                    {resumingId === msg.id ? "Processing..." : "Approve"}
                  </button>
                  <button
                    type="button"
                    disabled={resumingId !== null}
                    onClick={() => handleResume(msg.id, msg.threadId!, false)}
                    className={ghostButton}
                  >
                    Reject
                  </button>
                </div>
              </div>
            ) : (
              <CopilotAnswer key={msg.id} answer={msg.content} sources={msg.sources ?? []} />
            )
          )
        )}

        {loading && (
          <div className="flex items-center gap-2 text-sm text-stone-500">
            <Loader2 className="h-4 w-4 animate-spin text-teal-700 dark:text-teal-400" />
            Searching documents and writing an answer...
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      <form onSubmit={handleSubmit} className="flex gap-2">
        <input
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            if (historyIndex !== -1) setHistoryIndex(-1);
          }}
          onKeyDown={handleInputKeyDown}
          placeholder="Ask about your PDFs or a merchant ID, e.g. M-101"
          aria-label="Your question"
          disabled={loading}
          className={`min-w-0 flex-1 rounded-lg px-3.5 py-2.5 text-sm disabled:opacity-60 ${field}`}
        />
        <button
          type="submit"
          disabled={loading || !query.trim()}
          aria-label="Send"
          className={`inline-flex items-center gap-1.5 rounded-lg bg-teal-700 px-4 text-sm font-medium text-white hover:bg-teal-800 disabled:opacity-40 ${focusRing}`}
        >
          <SendHorizontal className="h-4 w-4" />
          <span className="hidden sm:inline">Send</span>
        </button>
      </form>
    </main>
  );
}