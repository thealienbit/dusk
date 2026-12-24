// The Dusk desktop app: a window onto the web UI, plus the server's life cycle.
//
// - If Dusk already answers at the app's address, the app connects to it and leaves it running.
// - Otherwise the app starts the server, and stops it on Quit after asking about open terminals.
// - Closing the window only hides it, so agents keep running.
// - With --url, the app shows another Dusk (such as a dev server) and never starts or stops it.

const { app, BrowserWindow, Menu, dialog, nativeTheme, screen, shell } = require("electron");
const { execFile, execFileSync, spawn } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const config = require("./config.json");

const customUrl = app.commandLine.getSwitchValue("url");
const base = new URL(customUrl || config.url);
const SERVER_MODULE = "dusk.ui.app:create_app";

// Windows for other addresses keep their own settings and can be open alongside the main one.
app.setPath(
  "userData",
  path.join(app.getPath("appData"), customUrl ? `${config.name} ${base.port}` : config.name)
);
const dataFile = (name) => path.join(app.getPath("userData"), name);
const LOG = dataFile("server.log");

let win = null;
let serverPid = null; // only set when this app started the server
let serverLost = false;
let asking = false; // a dialog about the server is open
let quitStarted = false;
let quitReady = false;
let finishClose = null; // set while Quit is closing the window

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function readJson(name) {
  try {
    return JSON.parse(fs.readFileSync(dataFile(name), "utf8"));
  } catch {
    return {};
  }
}

function writeJson(name, value) {
  fs.writeFileSync(dataFile(name), JSON.stringify(value));
}

// --- Server ---------------------------------------------------------------------------------

/** "dusk", "down" (nothing is listening), "busy" (no answer in time) or "other". */
async function health() {
  try {
    const res = await fetch(new URL("/api/health", base), { signal: AbortSignal.timeout(3000) });
    const body = await res.json().catch(() => null);
    return body?.app === "dusk" ? "dusk" : "other";
  } catch (error) {
    return error.name === "TimeoutError" ? "busy" : "down";
  }
}

function isAlive(pid) {
  try {
    process.kill(pid, 0);
    return true;
  } catch {
    return false;
  }
}

/** After a crash of this app, its server is still running: find it, so that Quit stops it. */
function findOwnServer() {
  const { pid } = readJson("server.json");
  if (!Number.isInteger(pid)) return null;
  try {
    const command = execFileSync("/bin/ps", ["-o", "command=", "-p", String(pid)], { encoding: "utf8" });
    return command.includes(SERVER_MODULE) && command.includes(`--port ${base.port}`) ? pid : null;
  } catch {
    return null;
  }
}

/**
 * The environment a terminal would have. Apps opened from the Dock get a minimal PATH, which
 * would hide agents, Neovim and Docker from Dusk.
 */
function loginEnv() {
  const fallback = {
    ...process.env,
    PATH: [path.join(os.homedir(), ".local/bin"), "/opt/homebrew/bin", "/usr/local/bin", process.env.PATH].join(":"),
  };
  const mark = "__DUSK_ENV__";
  const command = `printf ${mark}; /usr/bin/env -0; printf ${mark}`;
  return new Promise((resolve) => {
    const child = execFile(
      process.env.SHELL || os.userInfo().shell || "/bin/zsh",
      ["-ilc", command],
      { timeout: 10000, maxBuffer: 8 * 1024 * 1024, cwd: os.homedir() },
      (_error, stdout) => {
        const block = String(stdout).split(mark)[1];
        if (!block) return resolve(fallback);
        const env = {};
        for (const line of block.split("\0")) {
          const at = line.indexOf("=");
          if (at > 0) env[line.slice(0, at)] = line.slice(at + 1);
        }
        for (const name of ["_", "SHLVL", "PWD", "OLDPWD"]) delete env[name];
        resolve(env.PATH ? env : fallback);
      }
    );
    child.stdin.end();
  });
}

/** Start the server. Returns an error message, or null once it answers. */
async function startServer() {
  const env = await loginEnv();
  if (config.dusk_home) env.DUSK_HOME = config.dusk_home;
  if (config.python_path) env.PYTHONPATH = config.python_path;
  const log = fs.openSync(LOG, "w");
  // The same server as `dusk ui`. The limit is needed because an open page holds an event
  // stream, which would otherwise keep the server from ever finishing its shutdown.
  const child = spawn(
    config.python,
    ["-P", "-m", "uvicorn", SERVER_MODULE, "--factory", "--host", base.hostname, "--port", base.port,
      "--log-level", "warning", "--timeout-graceful-shutdown", "2",
      "--ws-max-size", "268435456"], // the same as WS_MAX_SIZE in cli.py
    { cwd: os.homedir(), env, detached: true, stdio: ["ignore", log, log] }
  );
  fs.closeSync(log);
  let failure = null;
  child.on("error", (error) => {
    failure = error.code === "ENOENT"
      ? `Dusk's command line tool is missing (${config.python}). Install it again, then run "dusk app".`
      : error.message;
  });
  child.on("exit", (code) => {
    failure ??= `The server stopped with code ${code}.\n\n${fs.readFileSync(LOG, "utf8").trim().slice(-1200)}`;
    if (serverPid === child.pid) serverPid = null;
  });
  if (child.pid) {
    serverPid = child.pid;
    writeJson("server.json", { pid: child.pid });
  }
  for (let waited = 0; waited < 60000; waited += 200) {
    if (failure) return failure;
    if ((await health()) === "dusk") return null;
    await sleep(200);
  }
  await stopServer();
  return `The server did not answer within a minute. Its log is in ${LOG}`;
}

async function stopServer() {
  const pid = serverPid;
  serverPid = null;
  if (!pid || !isAlive(pid)) return;
  process.kill(pid, "SIGTERM");
  // Closing terminals takes a few seconds: Codex is asked to quit first, to save its session.
  for (let waited = 0; waited < 20000 && isAlive(pid); waited += 100) await sleep(100);
  if (isAlive(pid)) process.kill(pid, "SIGKILL");
}

/** Make sure there is a server to show. Returns false if the user chose to quit. */
async function connect() {
  for (;;) {
    const state = await health();
    if (state === "dusk") {
      if (!customUrl) serverPid ??= findOwnServer();
      return true;
    }
    let detail;
    if (customUrl) detail = `Nothing from Dusk is running at ${base.origin}. Start it, then try again.`;
    else if (state === "down") detail = await startServer();
    else detail = `Another program is using port ${base.port}, or Dusk is not responding there.`;
    if (!detail) return true;
    const { response } = await dialog.showMessageBox({
      type: "error",
      message: "Dusk could not start",
      detail,
      buttons: ["Try Again", "Quit"],
      cancelId: 1,
    });
    if (response === 1) return false;
  }
}

/** Notice when the server goes away, offer to start one, and reload once there is one again. */
async function watchServer() {
  let misses = 0;
  for (;;) {
    await sleep(2000);
    if (quitStarted || !win) continue;
    const state = await health();
    if (state === "dusk") {
      misses = 0;
      if (serverLost) {
        serverLost = false;
        win.webContents.reload();
      }
    } else if (state === "down" && ++misses >= 2) {
      serverLost = true;
      if (!asking && win.isVisible()) offerServer();
    }
  }
}

async function offerServer() {
  asking = true;
  const cameBack = new AbortController();
  const poll = setInterval(() => {
    if (!serverLost) cameBack.abort();
  }, 200);
  const { response } = await dialog.showMessageBox(win, {
    type: "warning",
    message: "Dusk's server has stopped",
    detail: customUrl
      ? `Start it again at ${base.origin}, and this window will reconnect.`
      : "It may have been running in a terminal that was closed. Dusk can start its own, which does not need a terminal.",
    buttons: customUrl ? ["Wait", "Quit"] : ["Start Server", "Quit"],
    cancelId: 0,
    signal: cameBack.signal,
  });
  clearInterval(poll);
  if (serverLost && response === 1) app.quit();
  else if (serverLost && !(await connect())) app.quit();
  asking = false;
}

// --- Window ---------------------------------------------------------------------------------

function openExternal(url) {
  if (/^(https?|mailto):/i.test(url)) shell.openExternal(url);
}

function savedBounds() {
  const { bounds } = readJson("window.json");
  if (!bounds) return { width: 1440, height: 920 };
  const visible = screen.getAllDisplays().some(({ workArea: area }) =>
    bounds.x < area.x + area.width - 80 && bounds.x + bounds.width > area.x + 80 &&
    bounds.y < area.y + area.height - 80 && bounds.y >= area.y - 10
  );
  return visible ? bounds : { width: bounds.width, height: bounds.height };
}

function saveBounds() {
  if (win) writeJson("window.json", { bounds: win.getNormalBounds() });
}

function showWindow() {
  if (!win) return;
  if (win.isMinimized()) win.restore();
  win.show();
  win.focus();
}

function hideWindow() {
  // Hiding a full-screen window leaves its empty black space behind.
  if (win.isFullScreen()) {
    win.once("leave-full-screen", () => win.hide());
    win.setFullScreen(false);
  } else {
    win.hide();
  }
}

function showContextMenu(_event, params) {
  const items = [];
  if (params.linkURL) {
    items.push({ label: "Open Link in Browser", click: () => openExternal(params.linkURL) });
  }
  if (params.isEditable) items.push({ role: "cut" });
  if (params.isEditable || params.selectionText) items.push({ role: "copy" });
  if (params.isEditable) items.push({ role: "paste" }, { role: "selectAll" });
  if (items.length) Menu.buildFromTemplate(items).popup();
}

async function createWindow() {
  win = new BrowserWindow({
    ...savedBounds(),
    minWidth: 720,
    minHeight: 480,
    show: false,
    title: config.name,
    backgroundColor: nativeTheme.shouldUseDarkColors ? "#0a0a0a" : "#fafafa",
    // Keep following agents while hidden, so the window is up to date when it is shown again.
    webPreferences: { backgroundThrottling: false },
  });
  const { webContents } = win;

  win.on("page-title-updated", (event) => event.preventDefault());
  win.on("close", (event) => {
    saveBounds();
    if (finishClose) return;
    event.preventDefault();
    hideWindow();
  });
  win.on("closed", () => {
    win = null;
    finishClose?.(true);
  });

  webContents.setWindowOpenHandler(({ url }) => {
    openExternal(url);
    return { action: "deny" };
  });
  webContents.on("will-navigate", (event) => {
    if (new URL(event.url).origin === base.origin) return;
    event.preventDefault();
    openExternal(event.url);
  });
  webContents.on("context-menu", showContextMenu);
  // The page has unsaved edits. Without this, Electron silently refuses to close or reload it.
  webContents.on("will-prevent-unload", (event) => {
    showWindow();
    const discard = dialog.showMessageBoxSync(win, {
      type: "warning",
      message: "Discard unsaved changes?",
      detail: "A file you are editing in Dusk has changes that are not saved.",
      buttons: ["Keep Editing", "Discard Changes"],
      defaultId: 0,
      cancelId: 0,
    });
    if (discard === 1) event.preventDefault();
    else finishClose?.(false);
  });
  webContents.on("render-process-gone", (_event, { reason }) => {
    if (reason !== "clean-exit" && !quitStarted) webContents.reload();
  });
  webContents.session.setPermissionRequestHandler((_contents, permission, allow) => {
    allow(["clipboard-read", "clipboard-sanitized-write", "fullscreen", "notifications"].includes(permission));
  });

  // If the server went away in between, watchServer notices and reloads.
  await win.loadURL(base.origin).catch(() => {});
  win?.show();
}

function buildMenu() {
  Menu.setApplicationMenu(
    Menu.buildFromTemplate([
      { role: "appMenu" },
      { role: "editMenu" },
      {
        label: "View",
        submenu: [
          { role: "reload" },
          { role: "toggleDevTools" },
          { type: "separator" },
          { role: "resetZoom" },
          { role: "zoomIn" },
          { role: "zoomOut" },
          { type: "separator" },
          { role: "togglefullscreen" },
        ],
      },
      {
        label: "Window",
        submenu: [
          { role: "close" },
          { role: "minimize" },
          { role: "zoom" },
          { type: "separator" },
          { label: config.name, click: showWindow },
          { role: "front" },
        ],
      },
    ])
  );
}

// --- Quitting -------------------------------------------------------------------------------

async function countOpenTerminals() {
  try {
    const get = async (route) =>
      (await fetch(new URL(route, base), { signal: AbortSignal.timeout(3000) })).json();
    const { projects } = await get("/api/projects");
    const lists = await Promise.all(
      projects.map(({ slug }) => get(`/api/projects/${encodeURIComponent(slug)}/terminals`))
    );
    return lists.flatMap(({ sessions }) => sessions).filter((session) => session.alive).length;
  } catch {
    return 0; // the server is not answering, so there is nothing left to protect
  }
}

/** Close the window for good. Resolves to false if the user keeps editing instead. */
async function closeWindow() {
  if (!win) return true;
  const closed = await new Promise((resolve) => {
    finishClose = resolve;
    win.close();
  });
  finishClose = null;
  return closed;
}

/** Move an update that `dusk upgrade` prepared into place (see bundle.py). */
function installUpdate() {
  const exe = app.getPath("exe");
  const bundle = path.resolve(exe, "../../..");
  const name = path.basename(bundle, ".app");
  const update = path.join(path.dirname(bundle), `.${name}-update.app`);
  const old = path.join(path.dirname(bundle), `.${name}-old.app`);
  if (!fs.existsSync(update)) return;
  // Another window opened with --url runs from the same app; the last one to quit installs it.
  const running = execFileSync("/bin/ps", ["-axo", "pid=,command="], { encoding: "utf8" })
    .split("\n")
    .some((line) => {
      const [, pid, command] = line.match(/^\s*(\d+) (.*)$/) ?? [];
      return command?.startsWith(exe) && Number(pid) !== process.pid;
    });
  if (running) return;
  fs.rmSync(old, { recursive: true, force: true });
  fs.renameSync(bundle, old);
  try {
    fs.renameSync(update, bundle);
  } catch (error) {
    fs.renameSync(old, bundle);
    throw error;
  }
  fs.rmSync(old, { recursive: true, force: true });
}

async function quit() {
  if (quitStarted) return;
  quitStarted = true;
  try {
    const terminals = serverPid ? await countOpenTerminals() : 0;
    if (terminals) {
      const { response } = await dialog.showMessageBox({
        type: "warning",
        message: terminals === 1 ? "Quit and close 1 open terminal?" : `Quit and close ${terminals} open terminals?`,
        detail:
          "Quitting stops Dusk's server, and any agents working in its terminals. You can reopen agent sessions later.\n\nTo keep them running, close the window instead.",
        buttons: ["Quit", "Cancel"],
        defaultId: 1,
        cancelId: 1,
      });
      if (response === 1) return;
    }
    if (!(await closeWindow())) return;
    await stopServer();
    try {
      installUpdate();
    } catch (error) {
      console.error("Could not install the update; `dusk app` will try again.", error);
    }
    quitReady = true;
    app.quit();
  } finally {
    quitStarted = quitReady;
  }
}

app.on("before-quit", (event) => {
  if (quitReady) return;
  event.preventDefault();
  quit();
});
app.on("window-all-closed", () => {}); // stay open, unlike Electron's default
app.on("activate", showWindow);
app.on("second-instance", showWindow);

if (!app.requestSingleInstanceLock()) {
  app.exit(0);
} else {
  app.whenReady().then(async () => {
    buildMenu();
    if (!(await connect())) return app.quit();
    await createWindow();
    watchServer();
  });
}
