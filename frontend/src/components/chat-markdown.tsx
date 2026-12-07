import { lazy, Suspense } from "react";

const Markdown = lazy(() => import("./chat-markdown-renderer")
  .then(module => ({ default: module.ChatMarkdown })));

export function ChatMarkdown({ source }: { source: string }) {
  return <Suspense fallback={<div className="studio-chat-markdown">正在排版…</div>}>
    <Markdown source={source} />
  </Suspense>;
}
