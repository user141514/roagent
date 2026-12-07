/** A failed HTTP acknowledgment can be retried only for the exact same send intent. */
export type PendingChatSend = {
  scope: string;
  text: string;
  turnRequestId: string;
  createRequestId: string;
};

export function pendingChatSend(
  prior: PendingChatSend | null,
  scope: string,
  text: string,
  nextId: () => string,
): PendingChatSend {
  const normalized = text.trim();
  if (prior?.scope === scope && prior.text === normalized) return prior;
  return {
    scope,
    text: normalized,
    turnRequestId: nextId(),
    createRequestId: nextId(),
  };
}

export function chatSendScope(
  provider: string, worktree: string, conversationId: string | null, model: string,
): string {
  return JSON.stringify([
    provider, worktree.replace(/[\\/]+/g, "/").toLowerCase(),
    conversationId || "new", model,
  ]);
}

/** Do not erase edits typed while a previous HTTP request was in flight. */
export function draftAfterAcceptedSend(latest: string, sent: string): string {
  return latest.trim() === sent ? "" : latest;
}
