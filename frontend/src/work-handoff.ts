/** Persistent Chat -> Work proposal, not a Runtime ActionTask. */
export type WorkHandoff = {
  id: string;
  request_id: string;
  worktree: string;
  source_conversation_id: string | null;
  source_turn_id: string | null;
  task_text: string;
  status: "prepared" | "attached" | "reviewed" | "abandoned";
  terminal_id: string | null;
  previous_terminal_id: string | null;
  terminal_lost_at: string | null;
  review_note: string | null;
  output_sha256: string | null;
  created_at: string;
  updated_at: string;
};

export function worktreeIdentity(path: string): string {
  return path.replace(/[\\/]+/g, "/").replace(/\/$/, "").toLowerCase();
}
