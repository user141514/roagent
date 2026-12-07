"use strict";

/**
 * One loopback HTTP origin for production React and the owned Runtime.
 * No file:// renderer and no privileged Electron preload bridge.
 */
const http = require("node:http");
const fs = require("node:fs");
const path = require("node:path");

const API_PREFIXES = [
  "/studio", "/integrations", "/agents", "/artifacts", "/goals",
  "/tasks", "/leases", "/topics", "/subscriptions", "/topic-deliveries",
  "/events", "/worktrees",
];
const API_EXACT = new Set(["/health", "/openapi.json"]);
const contentTypes = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".svg": "image/svg+xml",
  ".ico": "image/x-icon",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".webp": "image/webp",
  ".woff2": "font/woff2",
  ".woff": "font/woff",
  ".map": "application/json; charset=utf-8",
};
const CSP = [
  "default-src 'self'",
  "script-src 'self'",
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data:",
  "font-src 'self' data:",
  "connect-src 'self'",
  "object-src 'none'",
  "frame-src 'none'",
  "base-uri 'none'",
  "form-action 'self'",
].join("; ");

function isApiPath(name) {
  return API_EXACT.has(name) || API_PREFIXES.some(x => name === x || name.startsWith(x + "/"));
}
function safeLocalRequest(req, addressPort) {
  if (!req.url?.startsWith("/") || req.url.startsWith("//")) return false;
  const localIp = req.socket.remoteAddress;
  if (!["127.0.0.1", "::1", "::ffff:127.0.0.1"].includes(localIp)) return false;
  const host = req.headers.host;
  if (host !== "127.0.0.1:" + addressPort) return false;
  const expected = "http://127.0.0.1:" + addressPort;
  if (req.headers.origin && req.headers.origin !== expected) return false;
  const fetchSite = req.headers["sec-fetch-site"];
  if (fetchSite && !["same-origin", "none"].includes(fetchSite)) return false;
  return true;
}
function deny(res, code, message) {
  res.writeHead(code, {
    "Content-Type": "text/plain; charset=utf-8",
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
  });
  res.end(message);
}
function proxyRequest(req, res, backendOrigin) {
  const upstream = new URL(req.url, backendOrigin);
  const headers = {...req.headers, host: upstream.host};
  // Never forward untrusted hop-by-hop headers to an application owner.
  delete headers["proxy-authorization"];
  delete headers["proxy-connection"];
  const request = http.request(upstream, {
    method: req.method,
    headers,
    agent: false,
  }, reply => {
    if (res.headersSent || res.destroyed) { reply.destroy(); return; }
    reply.on("error", () => res.destroy());
    const responseHeaders = {...reply.headers};
    delete responseHeaders["connection"];
    delete responseHeaders["transfer-encoding"];
    res.writeHead(reply.statusCode || 502, responseHeaders);
    reply.pipe(res);
  });
  request.on("error", () => {
    if (!res.headersSent && !res.destroyed) deny(res, 502, "Owned Runtime is unavailable");
    else res.destroy();
  });
  req.pipe(request);
  req.on("aborted", () => request.destroy());
  // GET request bodies finish before an SSE response does. req.aborted alone
  // misses window-close/disconnect and leaks the upstream observer forever.
  // Closing this subscription does not send a stop command to the Chat owner.
  res.once("close", () => request.destroy());
}
function resolveAsset(dist, pathname) {
  if (pathname.includes("%00")) return null;
  let decoded;
  try { decoded = decodeURIComponent(pathname); } catch { return null; }
  if (decoded.includes("\0") || decoded.includes("\\") ||
      decoded.split("/").some(segment => segment === ".." || segment.startsWith("."))) {
    return null;
  }
  const relative = decoded === "/" ? "index.html" : decoded.replace(/^\/+/, "");
  const resolved = path.resolve(dist, relative);
  const rel = path.relative(dist, resolved);
  if (!rel || rel.startsWith("..") || path.isAbsolute(rel)) return null;
  return resolved;
}
function serveStatic(req, res, dist, pathname) {
  if (req.method !== "GET" && req.method !== "HEAD") {
    deny(res, 405, "Static resources are read-only");
    return;
  }
  const file = resolveAsset(dist, pathname);
  if (!file) { deny(res, 403, "Unsafe static path"); return; }
  fs.stat(file, (err, stat) => {
    if (err || !stat.isFile()) { deny(res, 404, "Not found"); return; }
    const type = contentTypes[path.extname(file).toLowerCase()] || "application/octet-stream";
    res.writeHead(200, {
      "Content-Type": type,
      "Content-Length": stat.size,
      "Cache-Control": file.endsWith("index.html") ? "no-store" : "private, max-age=600",
      "Content-Security-Policy": CSP,
      "X-Content-Type-Options": "nosniff",
      "X-Frame-Options": "DENY",
      "Referrer-Policy": "no-referrer",
    });
    if (req.method === "HEAD") { res.end(); return; }
    const stream = fs.createReadStream(file);
    stream.once("error", () => res.destroy());
    stream.pipe(res);
  });
}

async function startFrontendServer({dist, backendOrigin}) {
  const root = path.resolve(dist);
  if (!fs.existsSync(path.join(root, "index.html"))) {
    throw new Error("Production frontend missing. Run npm --prefix frontend run build");
  }
  let port;
  const server = http.createServer((req, res) => {
    if (!safeLocalRequest(req, port)) {
      deny(res, 403, "Only the Electron local UI origin is trusted");
      return;
    }
    let pathname;
    try { pathname = new URL(req.url, "http://127.0.0.1").pathname; }
    catch { deny(res, 400, "Invalid URL"); return; }
    if (isApiPath(pathname)) {
      proxyRequest(req, res, backendOrigin);
      return;
    }
    serveStatic(req, res, root, pathname);
  });
  server.on("clientError", (error, socket) => {
    if (socket.writable) socket.end("HTTP/1.1 400 Bad Request\r\n\r\n");
  });
  await new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", resolve);
  });
  port = server.address().port;
  return {
    port,
    origin: "http://127.0.0.1:" + port,
    server,
    close: () => new Promise(resolve => {
      server.closeAllConnections();
      server.close(() => resolve());
    }),
  };
}
module.exports = {startFrontendServer, isApiPath, resolveAsset, safeLocalRequest};
