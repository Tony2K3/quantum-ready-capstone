/**
 * Browser-side client for the assistant (apps/decision-cortex), through the
 * proxy in `app/api/chat/[...path]`. The proxy attaches the session JWT, so
 * nothing here handles a token.
 */

import { api } from "./api";

export type ChatStatus = "active" | "closed" | "expired";

export interface ChatSession {
  id: string;
  title: string;
  status: ChatStatus;
  created_at: number;
  updated_at: number;
  last_active_at: number;
  metadata: Record<string, unknown>;
}

export interface ChatMessage {
  id: number;
  session_id: string;
  role: "user" | "assistant" | "system";
  content: string;
  token_count: number;
  created_at: number;
}

export interface ChatTurn {
  user: ChatMessage;
  assistant: ChatMessage;
  context: { tokens: number; dropped: number; summarized: number };
  /** Connector tools the assistant called for this reply, in order (may repeat). */
  tools_used?: string[];
}

const BASE = "/chat/sessions";

export function listChats(status?: ChatStatus): Promise<ChatSession[]> {
  return api<ChatSession[]>(status ? `${BASE}?status=${status}` : BASE);
}

export function createChat(title?: string, metadata?: Record<string, unknown>): Promise<ChatSession> {
  return api<ChatSession>(BASE, { method: "POST", body: JSON.stringify({ title, metadata }) });
}

export function getChat(id: string): Promise<ChatSession & { messages: ChatMessage[] }> {
  return api(`${BASE}/${encodeURIComponent(id)}`);
}

export function reopenChat(id: string): Promise<ChatSession> {
  return api<ChatSession>(`${BASE}/${encodeURIComponent(id)}/reopen`, { method: "POST" });
}

export function sendChatMessage(id: string, content: string): Promise<ChatTurn> {
  return api<ChatTurn>(`${BASE}/${encodeURIComponent(id)}/messages`, {
    method: "POST",
    body: JSON.stringify({ content }),
  });
}
