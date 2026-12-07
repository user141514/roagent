"use strict";

/** Owns exactly one child Python Runtime for an Electron window group. */
const net = require("node:net");
const path = require("node:path");
const fs = require("node:fs");
const http = require("node:http");
const {spawn} = require("node:child_process");

const delay = ms => new Promise(resolve => setTimeout(resolve, ms));

async function findUnusedPort() {
  const server = net.createServer();
  await new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", resolve);
  });
  const port = server.address().port;
  await new Promise((resolve, reject) => server.close(error => error ? reject(error) : resolve()));
  return port;
}

async function httpJson(port, pathname, timeoutMs = 900) {
  return new Promise((resolve, reject) => {
    const request = http.get({
      hostname: "127.0.0.1",
      port,
      path: pathname,
      timeout: timeoutMs,
      agent: false,
    }, response => {
      let raw = "";
      response.on("data", chunk => {
        // OpenAPI is substantially larger than a health response. Keep a
        // bounded buffer rather than silently parsing truncated JSON forever.
        if (raw.length + chunk.length <= 4 * 1024 * 1024) raw += chunk;
      });
      response.once("end", () => {
        try {
          resolve({code: response.statusCode, data: JSON.parse(raw)});
        } catch {
          reject(new Error("Invalid Runtime response"));
        }
      });
    });
    request.once("timeout", () => request.destroy(new Error("Runtime response timeout")));
    request.once("error", reject);
  });
}

function spawnOwnedRuntime({root, dbPath, port, pythonPath, onExit = () => {}}) {
  const script = path.join(root, "frontend", "desktop", "backend_host.py");
  const venvPython = pythonPath || path.join(
    root, ".venv", "Scripts", process.platform === "win32" ? "python.exe" : "python"
  );
  if (!fs.existsSync(venvPython) || !fs.existsSync(script)) {
    throw new Error("Desktop requires an installed RoAgent Python environment");
  }
  const processHandle = spawn(venvPython, [script, "--port", String(port), "--db", dbPath], {
    cwd: root,
    windowsHide: true,
    stdio: ["pipe", "pipe", "pipe"],
    env: {...process.env, PYTHONUNBUFFERED: "1"},
  });
  // Consume pipes so Python cannot block on output, but do not print
  // potentially sensitive upstream diagnostics into UI or stdout.
  for (const stream of [processHandle.stdout, processHandle.stderr]) {
    stream.on("data", () => {});
  }
  processHandle.once("exit", (code, signal) => onExit({code, signal}));
  return processHandle;
}

async function startOwnedRuntime({root, dbPath, pythonPath, startupMs = 28000, onExit}) {
  const port = await findUnusedPort();
  const child = spawnOwnedRuntime({root, dbPath, pythonPath, port, onExit});
  const until = Date.now() + startupMs;
  try {
    while (Date.now() < until) {
      if (child.exitCode !== null || child.signalCode !== null) {
        throw new Error("Desktop's owned Python Runtime exited during startup");
      }
      try {
        const result = await httpJson(port, "/openapi.json");
        if (result.code === 200 &&
            result.data?.info?.title === "RoAgent Runtime API" &&
            result.data?.paths?.["/studio/terminal-access"]) {
          return {port, child, backendOrigin: "http://127.0.0.1:" + port};
        }
      } catch { /* Not ready: retry only the exact owned candidate port. */ }
      await delay(180);
    }
    throw new Error("Desktop Runtime startup timed out");
  } catch (error) {
    await stopOwnedRuntime(child, 4000);
    throw error;
  }
}

async function stopOwnedRuntime(child, graceMs = 11000) {
  if (!child || child.exitCode !== null || child.signalCode !== null) return "already-exited";
  const finished = new Promise(resolve => child.once("exit", () => resolve("graceful")));
  try {
    child.stdin.write("STOP\n");
    child.stdin.end();
  } catch { /* The pipe can disappear before termination. */ }
  const outcome = await Promise.race([finished, delay(graceMs).then(() => "timeout")]);
  if (outcome !== "timeout") return outcome;
  // Only the exact child handle created above can be terminated. Never kill
  // a name-matching global Python, Codex, OMP or Orca process.
  if (child.exitCode === null && child.signalCode === null) child.kill();
  await Promise.race([finished, delay(4000)]);
  return "forced";
}

module.exports = {findUnusedPort, httpJson, startOwnedRuntime, stopOwnedRuntime};
