import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import {createRequire} from "node:module";

const require = createRequire(import.meta.url);
const {startOwnedRuntime, stopOwnedRuntime} =
  require("../desktop/runtime-service.cjs");

const root = path.resolve(import.meta.dirname, "..", "..");

async function json(port, route, token, method = "GET", body) {
  const response = await fetch("http://127.0.0.1:" + port + route, {
    method,
    headers: {
      "Content-Type": "application/json",
      ...(token ? {"X-RoAgent-Terminal-Key": token} : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(16000),
  });
  const data = await response.text();
  assert.ok(response.ok, route + " returned " + response.status + " " + data.slice(0,120));
  return data ? JSON.parse(data) : null;
}

test("new Electron-owned Runtime requeues prior PTY attachment without false completion",
  {timeout: 55000}, async t => {
    if (process.platform !== "win32") {
      t.skip("WinPTY lifecycle requires Windows");
      return;
    }
    const temp = await fs.mkdtemp(path.join(os.tmpdir(), "roagent-restart-pty-"));
    let owner1, owner2;
    const dbPath = path.join(temp, "runtime.sqlite3");
    try {
      owner1 = await startOwnedRuntime({root, dbPath, startupMs:27000});
      const token1 = (await json(owner1.port, "/studio/terminal-access")).token;
      const tree = root.replaceAll("/", "\\");
      const proposal = await json(owner1.port, "/studio/work/handoffs", token1, "POST", {
        worktree: tree,
        request_id: "desktop-restart-0001",
        task_text: "Use a real Windows PTY, then simulate application shutdown before review.",
      });
      assert.equal(proposal.status, "prepared");
      const terminal = await json(owner1.port, "/studio/terminals", token1, "POST", {
        worktree:tree,preset:"powershell",
      });
      assert.ok(terminal.running);
      const attached = await json(owner1.port,
        "/studio/work/handoffs/" + proposal.id + "/attach", token1, "POST",
        {terminal_id:terminal.terminal_id});
      assert.equal(attached.status, "attached");

      assert.equal(await stopOwnedRuntime(owner1.child), "graceful");
      owner2 = await startOwnedRuntime({root, dbPath, startupMs:27000});
      const token2 = (await json(owner2.port,"/studio/terminal-access")).token;
      const records = await json(owner2.port, "/studio/work/handoffs?worktree=" +
        encodeURIComponent(tree),token2);
      assert.equal(records.length,1);
      assert.equal(records[0].id,proposal.id);
      assert.equal(records[0].status,"prepared");
      assert.equal(records[0].terminal_id,null);
      assert.equal(records[0].previous_terminal_id,terminal.terminal_id);
      assert.ok(records[0].terminal_lost_at);
      assert.equal((await json(owner2.port,"/studio/terminals",token2)).length,0);
      assert.equal((await json(owner2.port,"/events",token2)).length,0);
    } finally {
      if (owner2) await stopOwnedRuntime(owner2.child,1000);
      if (owner1) await stopOwnedRuntime(owner1.child,1000);
      await fs.rm(temp,{recursive:true,force:true,maxRetries:10,retryDelay:100});
    }
  });
