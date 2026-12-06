"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";

import { ChatIcon, SendIcon } from "@/components/icons";
import { Badge } from "@/components/ui/Badge";
import { Panel } from "@/components/ui/Panel";
import { ApiError } from "@/lib/api";
import {
  createChat,
  getChat,
  listChats,
  reopenChat,
  sendChatMessage,
  type ChatMessage,
  type ChatSession,
} from "@/lib/chat";

// The integrated assistant on the Assessment page, drawn as a terminal-style
// HUD console. Talks to apps/decision-cortex through app/api/chat, which
// forwards the user's session JWT. Chats are stored per user and kept after
// they idle out, so every past chat is listed and can be opened again; sending
// to an expired one reopens it.

const SUGGESTED_QUESTIONS = [
  "Where is our highest exposure?",
  "Why is the score not higher?",
  "What should executives hear?",
];

type Line = { key: string; role: "user" | "assistant"; content: string; pending?: boolean; tools?: string[] };

// What each MCP connector tool looks up, in words a user recognises.
const TOOL_LABELS: Record<string, string> = {
  fetch_applications: "applications",
  fetch_nodes: "architecture inventory",
  fetch_edges: "dependencies",
  health_check: "data source status",
};

function toolSummary(tools: string[]): string {
  const labels = Array.from(new Set(tools.map((tool) => TOOL_LABELS[tool] ?? tool.replace(/_/g, " "))));
  return `Looked up ${labels.join(", ")} from BlueDolphin and LeanIX`;
}

function toLines(messages: ChatMessage[]): Line[] {
  return messages
    .filter((m): m is ChatMessage & { role: "user" | "assistant" } => m.role === "user" || m.role === "assistant")
    .map((m) => ({ key: String(m.id), role: m.role, content: m.content }));
}

function chatAge(seconds: number, now = Date.now()): string {
  const minutes = Math.floor((now - seconds * 1000) / 60_000);
  if (minutes < 1) return "Just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  const days = Math.floor(hours / 24);
  if (days < 7) return days === 1 ? "Yesterday" : `${days} days ago`;
  return new Date(seconds * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

function describe(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 401) return "Your session has ended. Sign in again to keep chatting.";
    return error.message;
  }
  return "Something went wrong. Please try again.";
}

export function AssessmentAssistant({ enabled = true }: { enabled?: boolean }) {
  const [chatId, setChatId] = useState<string | null>(null);
  const [history, setHistory] = useState<ChatSession[]>([]);
  const [opening, setOpening] = useState<string | null>(null);
  const [lines, setLines] = useState<Line[]>([]);
  const [draft, setDraft] = useState("");
  const [loading, setLoading] = useState(enabled);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [signedOut, setSignedOut] = useState(false);
  const logRef = useRef<HTMLDivElement>(null);

  const fail = useCallback((err: unknown) => {
    setError(describe(err));
    if (err instanceof ApiError && err.status === 401) setSignedOut(true);
  }, []);

  const refreshHistory = useCallback(async () => {
    try {
      setHistory(await listChats());
    } catch {
      // The list is a convenience; the open chat keeps working without it.
    }
  }, []);

  // Load every past chat and reopen the most recent one, whatever its status.
  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    (async () => {
      try {
        const chats = await listChats();
        if (cancelled) return;
        setHistory(chats);
        const [latest] = chats;
        if (!latest) return;
        const chat = await getChat(latest.id);
        if (cancelled) return;
        setChatId(chat.id);
        setLines(toLines(chat.messages));
      } catch (err) {
        if (!cancelled) fail(err);
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [enabled, fail]);

  useEffect(() => {
    const log = logRef.current;
    if (log) log.scrollTop = log.scrollHeight;
  }, [lines]);

  const send = useCallback(
    async (text: string) => {
      const content = text.trim();
      if (!content || sending || !enabled || signedOut) return;

      setSending(true);
      setError(null);
      setDraft("");
      const tempKey = `pending-${Date.now()}`;
      setLines((prev) => [...prev, { key: tempKey, role: "user", content, pending: true }]);

      let id = chatId;
      try {
        if (!id) {
          id = (await createChat(undefined, { source: "assessment" })).id;
          setChatId(id);
        }
        let turn;
        try {
          turn = await sendChatMessage(id, content);
        } catch (err) {
          // The chat idled out or was closed elsewhere: reopen it and try once more.
          if (err instanceof ApiError && err.status === 409 && err.message.startsWith("Session is")) {
            await reopenChat(id);
            turn = await sendChatMessage(id, content);
          } else {
            throw err;
          }
        }
        const reply = turn;
        void refreshHistory();
        setLines((prev) => [
          ...prev.filter((line) => line.key !== tempKey),
          { key: String(reply.user.id), role: "user", content: reply.user.content },
          {
            key: String(reply.assistant.id),
            role: "assistant",
            content: reply.assistant.content,
            tools: reply.tools_used,
          },
        ]);
      } catch (err) {
        fail(err);
        setDraft(content);
        // The backend keeps the user's message even when the model fails, so
        // re-read the chat rather than guess what was saved.
        if (id) {
          try {
            setLines(toLines((await getChat(id)).messages));
            return;
          } catch {
            // Fall through to dropping the optimistic line.
          }
        }
        setLines((prev) => prev.filter((line) => line.key !== tempKey));
      } finally {
        setSending(false);
      }
    },
    [chatId, enabled, fail, refreshHistory, sending, signedOut],
  );

  const openChat = useCallback(
    async (id: string) => {
      if (id === chatId || sending) return;
      setOpening(id);
      setError(null);
      try {
        const chat = await getChat(id);
        setChatId(chat.id);
        setLines(toLines(chat.messages));
      } catch (err) {
        fail(err);
        // It may have been deleted elsewhere.
        void refreshHistory();
      } finally {
        setOpening(null);
      }
    },
    [chatId, fail, refreshHistory, sending],
  );

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    void send(draft);
  }

  function newChat() {
    setChatId(null);
    setLines([]);
    setError(null);
  }

  const disabled = !enabled || loading || sending || signedOut || opening !== null;
  const current = history.find((chat) => chat.id === chatId);
  const status = !enabled ? "AI · NO ACCESS" : sending ? "AI · THINKING" : "AI · ONLINE";

  return (
    <Panel
      title="Assessment assistant"
      code={status}
      description="Ask questions about this assessment and get suggested next steps."
      action={
        enabled ? (
          <button
            type="button"
            onClick={newChat}
            disabled={sending || lines.length === 0}
            className="rounded-control px-2.5 py-1 font-mono text-caption text-accent ring-1 ring-inset ring-accent/40 hover:bg-accent/10 disabled:cursor-not-allowed disabled:opacity-40"
          >
            New chat
          </button>
        ) : (
          <Badge tone="neutral">No access</Badge>
        )
      }
    >
      <div className="grid gap-grid lg:grid-cols-[minmax(0,1fr)_17rem]">
        <div className="hud-scanlines relative flex min-h-72 flex-col overflow-hidden rounded-tile bg-canvas/80 ring-1 ring-inset ring-line-strong">
          <div className="flex items-center gap-3 border-b border-line px-4 py-2.5">
            <span aria-hidden="true" className="flex gap-1.5">
              <span className="size-2 rounded-full bg-risk/70" />
              <span className="size-2 rounded-full bg-warn/70" />
              <span className="size-2 rounded-full bg-good/70" />
            </span>
            <span className="hud-label min-w-0 truncate">
              qt-assistant · {current ? current.title : chatId ? "session" : "new session"}
            </span>
            {current && current.status !== "active" && (
              <span className="hud-label ml-auto shrink-0 text-fg-subtle">Reopens when you send</span>
            )}
          </div>

          <div
            ref={logRef}
            role="log"
            aria-live="polite"
            aria-busy={loading || sending}
            className="max-h-[28rem] flex-1 space-y-4 overflow-y-auto p-4 font-mono text-caption leading-relaxed"
          >
            {!enabled ? (
              <p className="text-fg-subtle">
                <span className="text-accent/70">[system]</span> Your role does not include the assistant in this
                organization.
              </p>
            ) : loading ? (
              <p className="text-fg-subtle">
                <span className="text-accent/70">[system]</span> Connecting…
              </p>
            ) : lines.length === 0 ? (
              <p className="text-fg-subtle">
                <span className="text-accent/70">[system]</span> Ask a question about your quantum readiness, or
                pick one of the suggestions.
              </p>
            ) : (
              lines.map((line) =>
                line.role === "user" ? (
                  <div key={line.key} className={line.pending ? "opacity-70" : undefined}>
                    <p className="hud-label text-accent">› You</p>
                    <p className="mt-1 whitespace-pre-wrap text-fg">{line.content}</p>
                  </div>
                ) : (
                  <div key={line.key} className="rounded-tile bg-accent/[0.06] p-3 ring-1 ring-inset ring-accent/25">
                    <p className="hud-label flex items-center gap-2 text-accent">
                      <ChatIcon className="size-3.5" />
                      Assistant
                    </p>
                    <p className="mt-2 whitespace-pre-wrap font-sans text-body leading-relaxed text-fg">
                      {line.content}
                    </p>
                    {line.tools && line.tools.length > 0 && (
                      <p className="mt-2 text-fg-subtle">
                        <span className="text-accent/70">[data]</span> {toolSummary(line.tools)}
                      </p>
                    )}
                  </div>
                ),
              )
            )}
            {sending && (
              <p aria-hidden="true" className="text-accent">
                › <span className="inline-block h-3.5 w-2 translate-y-0.5 animate-blink bg-accent/80" />
              </p>
            )}
            {error && (
              <p role="alert" className="text-risk">
                <span className="text-risk/70">[error]</span> {error}
                {signedOut && (
                  <>
                    {" "}
                    <a href="/auth/signed-out?reason=expired" className="underline">
                      Sign in
                    </a>
                  </>
                )}
              </p>
            )}
          </div>

          <form onSubmit={onSubmit} className="flex items-center gap-2 border-t border-line bg-white/[0.02] p-2 pl-4">
            <span aria-hidden="true" className="font-mono text-accent/70">
              ›
            </span>
            <label htmlFor="assistant-input" className="sr-only">
              Ask about this assessment
            </label>
            <input
              id="assistant-input"
              type="text"
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              disabled={disabled}
              maxLength={4000}
              autoComplete="off"
              placeholder={enabled ? "Ask about this assessment…" : "Assistant unavailable for your role"}
              className="min-w-0 flex-1 bg-transparent font-mono text-caption text-fg placeholder:text-fg-subtle focus:outline-none disabled:cursor-not-allowed"
            />
            <button
              type="submit"
              disabled={disabled || draft.trim() === ""}
              aria-label="Send"
              className="grid size-9 place-items-center rounded-control bg-accent text-accent-fg disabled:cursor-not-allowed disabled:opacity-40"
            >
              <SendIcon className="size-4" />
            </button>
          </form>
        </div>

        <div>
          {enabled && history.length > 0 && (
            <div className="mb-6">
              <h3 className="hud-label text-fg-muted">Your chats</h3>
              <ul className="mt-3 max-h-64 space-y-1.5 overflow-y-auto pr-1">
                {history.map((chat) => {
                  const active = chat.id === chatId;
                  return (
                    <li key={chat.id}>
                      <button
                        type="button"
                        onClick={() => void openChat(chat.id)}
                        disabled={sending || opening !== null}
                        aria-current={active ? "true" : undefined}
                        className={`flex w-full flex-col rounded-control px-3 py-2 text-left ring-1 ring-inset disabled:cursor-not-allowed ${
                          active
                            ? "bg-accent/[0.08] text-fg ring-accent/40"
                            : "bg-white/[0.03] text-fg-muted ring-line hover:bg-accent/[0.06] hover:text-fg"
                        }`}
                      >
                        <span className="truncate">{chat.title}</span>
                        <span className="font-mono text-caption text-fg-subtle">
                          {opening === chat.id ? "Opening…" : chatAge(chat.last_active_at)}
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            </div>
          )}

          <h3 className="hud-label text-fg-muted">Suggested questions</h3>
          <ul className="mt-3 space-y-2">
            {SUGGESTED_QUESTIONS.map((question) => (
              <li key={question}>
                <button
                  type="button"
                  disabled={disabled}
                  onClick={() => void send(question)}
                  className="flex w-full items-start gap-2 rounded-control bg-white/[0.03] px-3 py-2.5 text-left text-fg-muted ring-1 ring-inset ring-line hover:bg-accent/[0.06] hover:text-fg disabled:cursor-not-allowed disabled:hover:bg-white/[0.03]"
                >
                  <span aria-hidden="true" className="font-mono text-accent/70">
                    ›
                  </span>
                  {question}
                </button>
              </li>
            ))}
          </ul>
          <p className="mt-5 text-caption leading-relaxed text-fg-subtle">
            Chats are private to your account. The assistant gives guidance, not compliance sign-off.
          </p>
        </div>
      </div>
    </Panel>
  );
}
