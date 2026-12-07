/** OMP-inspired text-only continuation, but never an automatic resend. */
export type IncompleteChatTurn = Readonly<{
  text: string;
  reply: string;
  status: string;
}>;

const MAX_ORIGINAL_PROMPT = 1800;
const MAX_PARTIAL_TEXT = 5000;

/**
 * Draft an explicit NEW user request using locally saved partial text.
 * This does not call the Provider or mutate any durable Chat/Task state.
 * The human reviews and presses Send separately.
 */
export function manualContinuationDraft(turn: IncompleteChatTurn): string | null {
  if (turn.status !== "unknown" || !turn.reply.trim()) return null;

  const truncatedQuestion = turn.text.length > MAX_ORIGINAL_PROMPT;
  const truncatedAnswer = turn.reply.length > MAX_PARTIAL_TEXT;
  const question = truncatedQuestion
    ? turn.text.slice(0, MAX_ORIGINAL_PROMPT) + "\n[原问题剩余部分省略]"
    : turn.text;
  const answer = truncatedAnswer
    ? "[仅提供此前输出的最后 5000 个字符]\n" + turn.reply.slice(-MAX_PARTIAL_TEXT)
    : turn.reply;

  return [
    "上次模型回复已收到部分文本，但没有获得最终完成确认。",
    "这是我明确发起的一次新请求，不是自动重试；请只在只读环境下继续尚未完成的文字回答。",
    "不要重复已经显示的段落，不要声称原请求已确认完成，也不要执行外部操作。",
    "",
    "【原问题】",
    question,
    "",
    "【已保存的部分回复（可能不完整）】",
    answer,
    "",
    "请从已保存内容的结尾继续，并明确说明任何无法核实的信息。",
  ].join("\n");
}
