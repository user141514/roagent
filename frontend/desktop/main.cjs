"use strict";

/**
 * RoAgent desktop host: a Chromium UI origin and exactly one Python API child.
 * No arbitrary Node bridge is exposed to the renderer.
 */
const {app, BrowserWindow, dialog, shell} = require("electron");
const fs = require("node:fs");
const path = require("node:path");
const {startFrontendServer} = require("./frontend-server.cjs");
const {startOwnedRuntime, stopOwnedRuntime} = require("./runtime-service.cjs");

app.setName("RoAgent");
if (process.env.ROAGENT_DESKTOP_TEST_PROFILE) {
  fs.mkdirSync(process.env.ROAGENT_DESKTOP_TEST_PROFILE, {recursive: true});
  app.setPath("userData", process.env.ROAGENT_DESKTOP_TEST_PROFILE);
}
const root = path.resolve(__dirname, "..", "..");
const dist = path.join(root, "frontend", "dist");
const db = process.env.ROAGENT_DESKTOP_DB ||
  path.join(root, ".roagent", "runtime.sqlite3");
let runtime = null;
let ui = null;
let window = null;
let shuttingDown = false;
let shutdownPromise = null;
let startupFinished = false;
const ownsLock = app.requestSingleInstanceLock();

if (!ownsLock) {
  app.quit();
} else {
  app.on("second-instance", () => {
    const target = window;
    if (shuttingDown || !target || target.isDestroyed()) return;
    if (target.isMinimized()) target.restore();
    if (!target.isDestroyed()) target.focus();
  });

  app.whenReady().then(launch).catch(error => {
    if (shuttingDown) return;
    dialog.showErrorBox(
      "RoAgent Desktop startup failed",
      "The local application could not start: " + String(error.message || "unknown"),
    );
    void closeOwned().finally(() => app.quit());
  });
}

function initialBounds() {
  const fallback = {width: 1440, height: 940, minWidth: 850, minHeight: 620};
  try {
    const saved = JSON.parse(
      fs.readFileSync(path.join(app.getPath("userData"), "window-state.json"), "utf8")
    );
    if (Number.isInteger(saved.width) && Number.isInteger(saved.height) &&
        saved.width >= 850 && saved.width <= 3840 &&
        saved.height >= 620 && saved.height <= 2160) {
      return {...fallback, width: saved.width, height: saved.height};
    }
  } catch { /* First launch or invalid local window preference. */ }
  return fallback;
}
function saveWindowBounds() {
  if (!window || window.isDestroyed()) return;
  const {width, height} = window.getBounds();
  if (width < 850 || height < 620) return;
  const file = path.join(app.getPath("userData"), "window-state.json");
  try {
    fs.mkdirSync(path.dirname(file), {recursive: true});
    fs.writeFileSync(file, JSON.stringify({width, height}));
  } catch { /* Local UI preferences are not execution authority. */ }
}
function allowOAuthExternal(url) {
  try {
    const parsed = new URL(url);
    return parsed.protocol === "https:" &&
      ["auth.openai.com", "chatgpt.com", "auth.chatgpt.com", "login.openai.com"]
        .includes(parsed.hostname) &&
      !parsed.username && !parsed.password && !parsed.hash &&
      (!parsed.port || parsed.port === "443");
  } catch { return false; }
}
async function launch() {
  if (!ownsLock) return;
  const portArg = process.argv.find(value => /^--roagent-qa-size=\d+x\d+$/.test(value));
  // Tests run a normal Electron window, never downgrade Chromium sandbox.
  const options = {
    ...initialBounds(),
    backgroundColor: "#f9f8f6",
    title: "RoAgent",
    show: false,
    autoHideMenuBar: true,
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      webSecurity: true,
      allowRunningInsecureContent: false,
      webviewTag: false,
    },
  };
  if (portArg) {
    const [width, height] = portArg.split("=")[1].split("x").map(Number);
    options.width = Math.max(850, width);
    options.height = Math.max(620, height);
  }
  const api = await startOwnedRuntime({
    root, dbPath: db,
    onExit: () => {
      // A process exiting without an explicit owner shutdown is a fault,
      // not a completed Chat Turn or a reason to start another process silently.
      if (!shuttingDown && startupFinished && window && !window.isDestroyed()) {
        window.setTitle("RoAgent · Runtime disconnected");
      }
    },
  });
  runtime = api;
  try {
    ui = await startFrontendServer({dist, backendOrigin: api.backendOrigin});
    const created = new BrowserWindow(options);
    window = created;
    // Electron's native object dies before this JS reference would be GC'd.
    // Every delayed callback is fenced to its own still-live window.
    created.once("closed", () => {
      if (window === created) window = null;
    });
    const contents = created.webContents;
    contents.setWindowOpenHandler(({url}) => {
      if (allowOAuthExternal(url)) {
        void shell.openExternal(url);
      }
      return {action: "deny"};
    });
    contents.on("will-navigate", (event, url) => {
      if (!ui || !url.startsWith(ui.origin + "/")) event.preventDefault();
    });
    contents.on("will-attach-webview", event => event.preventDefault());
    contents.session.setPermissionRequestHandler((_webContents, _permission, callback) => {
      callback(false);
    });
    contents.session.setPermissionCheckHandler(() => false);
    created.on("close", saveWindowBounds);
    created.once("ready-to-show", () => {
      if (!shuttingDown && window === created && !created.isDestroyed() &&
          process.env.ROAGENT_DESKTOP_QA_HIDDEN !== "1") created.show();
    });
    await created.loadURL(ui.origin + "/");
    if (shuttingDown || created.isDestroyed() || window !== created) return;
    startupFinished = true;
    if (process.env.ROAGENT_DESKTOP_DEVTOOLS === "1" && !contents.isDestroyed()) {
      contents.openDevTools();
    }
  } catch (error) {
    await closeOwned();
    throw error;
  }
}

async function closeOwned() {
  if (shutdownPromise) return shutdownPromise;
  shuttingDown = true;
  shutdownPromise = (async () => {
    // Refuse new UI calls before shutting down its only backend process.
    if (ui) { await ui.close(); ui = null; }
    if (runtime) {
      await stopOwnedRuntime(runtime.child);
      runtime = null;
    }
  })();
  return shutdownPromise;
}

app.on("before-quit", event => {
  if (!ownsLock || shuttingDown) return;
  event.preventDefault();
  void closeOwned().finally(() => app.quit());
});
app.on("window-all-closed", () => app.quit());
app.on("will-quit", () => {
  // Backend owner pipe is closed by closeOwned. If the Electron process
  // crashes, the Python watcher also exits cleanly on stdin EOF.
});
