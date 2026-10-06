import type { BilingualCopy } from "../ui-copy";

export function BilingualLabel({
  copy,
  compact = false,
}: {
  copy: BilingualCopy;
  compact?: boolean;
}) {
  return (
    <span className={compact ? "bilingual-label compact" : "bilingual-label"}>
      <span className="bilingual-zh">{copy.zh}</span>
      <span className="bilingual-en">{copy.en}</span>
    </span>
  );
}
