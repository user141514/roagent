import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import test from "node:test";

test("Vite forwards the Runtime worktree contract and Orca projections", () => {
  const source = readFileSync(join(process.cwd(), "vite.config.ts"), "utf8");
  for (const endpoint of ["/health", "/worktrees", "/integrations/orca", "/integrations/local-git", "/studio"]) {
    assert.match(
      source,
      new RegExp('["\\x27]' + endpoint + '["\\x27]\\s*:\\s*proxy'),
      "missing Vite backend route for " + endpoint,
    );
  }
});
