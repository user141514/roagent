# Frontend Reference Map — Foundation V0

## Goal

Use proven frontend systems as reference inputs without inheriting their product model.
The product should expose a simple user mental model while the runtime remains rigorous.

## Cloned references

All repositories are shallow clones under `references/frontend/`.

| Local path | Upstream | License observed | Reference responsibility |
|---|---|---|---|
| `shadcn-ui/` | https://github.com/shadcn-ui/ui | MIT | Design tokens, component composition, theme and interaction primitives |
| `assistant-ui/` | https://github.com/assistant-ui/assistant-ui | MIT | AI thread UX, streaming, interrupts, message runtime adapters |
| `tool-ui/` | https://github.com/assistant-ui/tool-ui | MIT | Tool-call cards, approval UI, structured result rendering |
| `vercel-chatbot/` | https://github.com/vercel/chatbot | Apache-2.0 | Complete AI product shell: sidebar, history, artifacts, editors, attachments |
| `refine/` | https://github.com/refinedev/refine | MIT | Dense resource/dashboard patterns, list/detail views, admin-style state surfaces |

## High-value entry points

### Vercel Chatbot

Start with:

- `components/chat/app-sidebar.tsx`
- `components/chat/sidebar-history.tsx`
- `components/chat/artifact.tsx`
- `components/chat/artifact-messages.tsx`
- `components/chat/data-stream-provider.tsx`
- `components/ai-elements/tool.tsx`
- `components/ai-elements/reasoning.tsx`
- `components/chat/console.tsx`

Use it to study how a user can move between conversation, artifact, history and execution detail without exposing the runtime model.

### assistant-ui

Start with:

- `packages/core/`
- `packages/react/`
- `packages/react-data-stream/`
- `packages/react-devtools/`
- `packages/react-generative-ui/`
- `packages/react-mcp/`
- `packages/react-opencode/`

Use it to study how a UI runtime separates provider-specific streams from reusable interaction primitives.

### tool-ui

Use it specifically for rendering machine actions as human-understandable UI:
approval, options, forms, tables, media and structured tool results.

### shadcn/ui

Start with:

- `apps/v4/components/`
- `apps/v4/examples/`
- `apps/v4/registry/`

Use it as the visual vocabulary and local component source, not as product architecture.

### refine

Use `examples/app-crm*`, headless examples and access-control examples to study dense operational consoles where many resources and states must remain readable.

## Visual-only / caution references

Projects such as GitButler, Plane, Twenty and LobeChat remain useful product references, but their licenses are not the default code-source boundary for this project.

In particular, do not use GitButler as a code donor for a competing product; its repository currently describes a Fair Source license with a competition restriction.

## UI principles to carry forward

1. **Intent first, runtime second.** Default view shows user goals and task state; protocol detail is drill-down.
2. **Progressive disclosure.** A beginner should not need to understand process IDs, leases, mailboxes or transport.
3. **State is visible.** Every agent/task must show authoritative lifecycle state, not inferred spinner state.
4. **Actions are inspectable.** Tool calls and runtime commands render as structured objects with receipts.
5. **Timeline over transcript.** Chat is one projection; execution history is a first-class timeline.
6. **Graph is optional.** Topology/task graph helps diagnosis but should not be the primary interaction surface.
7. **Terminal is a tool, not the product.** Expose terminals only when needed.
