/** Thin typed fetch client for the EasyChat API (no external deps). */

import { API_BASE_URL } from './config';
import type { ChatMessage, ChatResponse, Health } from './types';

async function assertOk(res: Response, what: string): Promise<Response> {
  if (!res.ok) {
    const body = await res.text().catch(() => '');
    throw new Error(`${what} failed (HTTP ${res.status})${body ? `: ${body.slice(0, 200)}` : ''}`);
  }
  return res;
}

export async function sendChat(sessionId: string | null, message: string): Promise<ChatResponse> {
  const res = await fetch(`${API_BASE_URL}/api/v1/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ session_id: sessionId, message }),
  });
  return (await assertOk(res, 'Chat')).json();
}

export async function loadHistory(sessionId: string): Promise<ChatMessage[]> {
  const res = await assertOk(
    await fetch(`${API_BASE_URL}/api/v1/session/${sessionId}/messages`),
    'History',
  );
  const messages = (await res.json()) as ChatMessage[];
  return messages.map((m, i) => ({ ...m, id: m.id ?? `h-${i}` }));
}

export async function resetSession(sessionId: string): Promise<string> {
  const res = await assertOk(
    await fetch(`${API_BASE_URL}/api/v1/session/${sessionId}/reset`, { method: 'POST' }),
    'Reset',
  );
  const data = (await res.json()) as { session_id: string };
  return data.session_id;
}

export async function fetchHealth(): Promise<Health> {
  const res = await assertOk(await fetch(`${API_BASE_URL}/health`), 'Health');
  return res.json();
}
