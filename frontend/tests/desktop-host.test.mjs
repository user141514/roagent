import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import http from "node:http";
import {createRequire} from "node:module";

const require = createRequire(import.meta.url);
const {
  startFrontendServer, resolveAsset, safeLocalRequest, isApiPath,
} = require("../desktop/frontend-server.cjs");

test("desktop UI is a same-origin loopback proxy with denied cross-origin callers", async t => {
  const directory = await fs.mkdtemp(path.join(os.tmpdir(), "roagent-ui-http-"));
  const dist = path.join(directory, "dist");
  await fs.mkdir(path.join(dist, "assets"), {recursive: true});
  await fs.writeFile(path.join(dist, "index.html"), "<html><body>ROAGENT_DESKTOP_OK</body></html>");
  await fs.writeFile(path.join(dist, "assets", "app.js"), "console.log('static')");
  const backend = http.createServer((req, res) => {
    res.setHeader("Content-Type", "application/json");
    res.end(JSON.stringify({echo: req.url, method: req.method}));
  });
  await new Promise(resolve => backend.listen(0, "127.0.0.1", resolve));
  const origin = "http://127.0.0.1:" + backend.address().port;
  let ui;
  try {
    ui = await startFrontendServer({dist, backendOrigin: origin});
    const html = await fetch(ui.origin);
    assert.equal(html.status, 200);
    assert.match(await html.text(), /ROAGENT_DESKTOP_OK/);
    assert.match(html.headers.get("content-security-policy"), /script-src 'self'/);
    const api = await fetch(ui.origin + "/studio/terminal-access");
    assert.equal(api.status, 200);
    assert.deepEqual(await api.json(), {echo: "/studio/terminal-access", method: "GET"});
    const crossSite = await fetch(ui.origin + "/studio/terminal-access", {
      headers: {"Origin": "https://untrusted.example"},
    });
    assert.equal(crossSite.status, 403);
    const crossFetch = await fetch(ui.origin + "/studio/terminal-access", {
      headers: {"Sec-Fetch-Site": "cross-site"},
    });
    assert.equal(crossFetch.status, 403);
    // Undici fetch rewrites Host. Use raw HTTP to challenge Host validation.
    const wrongHost = await new Promise((resolve, reject) => {
      const req = http.request(ui.origin, {
        headers: {Host: "evil.example"},
      }, response => {
        response.resume();
        response.once("end", () => resolve(response.statusCode));
      });
      req.once("error", reject);
      req.end();
    });
    assert.equal(wrongHost, 403);
    const staticFile = await fetch(ui.origin + "/assets/app.js");
    assert.equal(staticFile.status, 200);
    assert.equal(await staticFile.text(), "console.log('static')");
    const forbidden = await fetch(ui.origin + "/%2e%2e/%2e%2e/secret.txt");
    assert.notEqual(forbidden.status, 200);
    const unknown = await fetch(ui.origin + "/not-a-route");
    assert.equal(unknown.status, 404);
    assert.equal(isApiPath("/studio/terminals"), true);
    assert.equal(isApiPath("/malicious-studio/terminals"), false);
    assert.equal(resolveAsset(dist, "/.env"), null);
  } finally {
    if (ui) await ui.close();
    await new Promise(resolve => backend.close(resolve));
    await fs.rm(directory, {recursive:true, force:true});
  }
});

test("Electron desktop starts and gracefully stops only an owned Python backend", async t => {
  if (process.platform !== "win32") {
    t.skip("The PC2 app-service lifecycle is verified on Windows");
    return;
  }
  const directory = await fs.mkdtemp(path.join(os.tmpdir(), "roagent-desktop-py-"));
  const root = path.resolve(import.meta.dirname, "..", "..");
  const {startOwnedRuntime, stopOwnedRuntime, httpJson} =
    require("../desktop/runtime-service.cjs");
  let runtime;
  try {
    runtime = await startOwnedRuntime({
      root,
      dbPath: path.join(directory, "runtime.sqlite3"),
      startupMs: 26000,
    });
    const health = await httpJson(runtime.port, "/health");
    assert.equal(health.code, 200);
    assert.ok(runtime.child.pid > 0);
    const exited = await stopOwnedRuntime(runtime.child);
    assert.equal(exited, "graceful");
    assert.notEqual(runtime.child.exitCode, null);
    assert.equal(await stopOwnedRuntime(runtime.child), "already-exited");
    assert.equal((await fs.stat(path.join(directory, "runtime.sqlite3"))).isFile(), true);
  } finally {
    if (runtime) await stopOwnedRuntime(runtime.child, 1000);
    await fs.rm(directory, {recursive:true, force:true, maxRetries:10, retryDelay:100});
  }
});
