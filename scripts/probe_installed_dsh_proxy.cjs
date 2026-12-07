"use strict";

/**
 * Read-only network regression for the INSTALLED DeepSeek Harness runtime.
 *
 * Run on Windows from the RoAgent checkout:
 *   ELECTRON_RUN_AS_NODE=1 ./frontend/node_modules/electron/dist/electron.exe \
 *     scripts/probe_installed_dsh_proxy.cjs --network
 *
 * No credentials, model inference, user session access, process restarts,
 * changes to DSH files, or disabled TLS validation. Requires Electron's
 * ASAR-aware Node runtime to load the installed modules in place.
 */
const os = require("node:os");
const path = require("node:path");
const fs = require("node:fs");
const {pathToFileURL} = require("node:url");

const assert = (value, description) => {
  if (!value) throw new Error(description);
};
const target = (pathname) => "https://" + pathname;
const endpoints = [
  {label:"openai", url:target("api.openai.com/v1/models"), viaProxy:true},
  {label:"deepseek", url:target("api.deepseek.com/models"), viaProxy:false},
  {label:"loopback", url:"http://127.0.0.1:7654/", viaProxy:false},
];

async function main() {
  assert(process.versions.electron && process.env.ELECTRON_RUN_AS_NODE === "1",
    "Run with the Electron ASAR-aware Node executable in Node mode.");
  assert(process.env.LOCALAPPDATA, "LOCALAPPDATA is required on Windows.");
  const resources = path.join(process.env.LOCALAPPDATA,
    "Programs", "DeepSeek Harness", "resources", "app.asar");
  const pkg = path.join(resources, "dsh", "package.json");
  assert(fs.existsSync(pkg), "DeepSeek Harness desktop runtime is not installed here.");
  const info = JSON.parse(fs.readFileSync(pkg, "utf8"));
  const modules = path.join(resources,"dsh","node_modules","@deepseek-ai");
  const boot = await import(pathToFileURL(path.join(modules,
    "dsh-app-boot","lib","index.js")).href);
  const policy = await import(pathToFileURL(path.join(modules,
    "dsh-http-proxy","lib","index.js")).href);
  const home = process.env.DSH_HOME || path.join(os.homedir(),".dsh");
  const userConfig = path.join(home,".env");
  assert(fs.existsSync(userConfig), "No DSH home environment file found.");
  const config = boot.loadLayeredEnv("dsh",path.join(home,"profiles","desktop"),
    () => { /* do not print paths or environment values */ });
  assert(config.get("HTTPS_PROXY")?.value, "DSH has no HTTPS proxy policy.");
  const diagnostics = [];
  const uninstall = await policy.installProxyFromEnvironment(config,
    (message) => diagnostics.push(String(message).replace(/https?:\/\/\S+/g,"[redacted]")));
  try {
    const decisions = endpoints.map(({label,url,viaProxy}) => {
      const actual = policy.proxyRouteFor(new URL(url)).proxied === true;
      assert(actual === viaProxy, "Unexpected network route for "+label);
      return {service:label,route:actual?"proxy":"direct"};
    });
    const results = [];
    if (process.argv.includes("--network")) {
      for (const entry of endpoints.filter(item=>item.label!=="loopback")) {
        const response = await fetch(entry.url,{redirect:"manual",
          signal:AbortSignal.timeout(11000)});
        assert(response.status===401,
          "Unexpected no-key HTTP response for "+entry.label+": "+response.status);
        results.push({service:entry.label,httpStatus:response.status});
      }
    }
    if (process.argv.includes("--sdk")) {
      // This is the actual OpenAI package shipped with DSH and used by the
      // bundled pi-ai provider. GET /models uses an intentionally invalid
      // synthetic key; it cannot authorize inference or incur model charges.
      const sdk = await import(pathToFileURL(path.join(resources,
        "dsh","node_modules","openai","index.mjs")).href);
      const client = new sdk.default({apiKey:"roagent-proxy-probe-intentionally-invalid",
        baseURL:"https://api.openai.com/v1",maxRetries:0,timeout:10000});
      let status=0;
      try { await client.models.list(); }
      catch (error) { status=Number(error.status)||0; }
      assert(status===401,"Installed OpenAI SDK did not reach its authentication endpoint");
      results.push({service:"installed-openai-sdk",httpStatus:status});
    }
    console.log("DSH_INSTALLED_EGRESS_CHECK=PASS",JSON.stringify({
      packageVersion:info.version,
      routes:decisions,anonymousChecks:results,
      networkTested:process.argv.includes("--network"),
      warnings:diagnostics.length,
    }));
  } finally {
    await uninstall();
  }
}
main().catch(error => {
  console.error("DSH_INSTALLED_EGRESS_CHECK=FAIL",error.name,
    String(error.message).slice(0,180));
  process.exitCode=1;
});
