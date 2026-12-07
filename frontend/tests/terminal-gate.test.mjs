import test from "node:test";
import assert from "node:assert/strict";
import {createRequire} from "node:module";

const require = createRequire(import.meta.url);
const {gateOutcome} = require("../desktop/terminal-gate.cjs");

test("ConPTY cursor positioning permits a complete output marker without leading LF",()=>{
  const vt = "\u001b[2;1HROAGENT_PY_PASS\r\nPS E:\\roagent> ";
  assert.equal(gateOutcome(vt, "ROAGENT_PY"), "passed");
});

test("PowerShell syntax-colorized command echo is not execution evidence",()=>{
  const echo = "\u001b[93mWrite-Output\u001b[37m '\u001b[36mROAGENT_PY_PASS" +
    "'\u001b[0m\r\nPS> ";
  assert.equal(gateOutcome(echo,"ROAGENT_PY"),"pending");
  assert.equal(gateOutcome(echo+"ROAGENT_PY_PASS", "ROAGENT_PY"),"pending");
  assert.equal(gateOutcome(echo+"ROAGENT_PY_PASS\r\n","ROAGENT_PY"),"passed");
});

test("ConPTY failure markers dominate success and unexpected marker IDs are denied",()=>{
  assert.equal(gateOutcome("\u001b[5;1HROAGENT_GIT_FAIL\r\n", "ROAGENT_GIT"),"failed");
  assert.equal(gateOutcome("ROAGENT_GIT_PASS\r\nROAGENT_GIT_FAIL\r\n","ROAGENT_GIT"),"failed");
  assert.throws(()=>gateOutcome("PASS\r\n","bad; echo"));
});
