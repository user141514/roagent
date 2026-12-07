import test from "node:test";
import assert from "node:assert/strict";
import { settingsSection, settingsSections } from "../src/settings-navigation.ts";

test("main settings separates ordinary preferences from execution authority", () => {
  assert.deepEqual(settingsSections.map((item) => item.id),
    ["appearance", "models"]);
  assert.equal(new Set(settingsSections.map((item) => item.id)).size, settingsSections.length);
  assert.equal(settingsSections[0].label, "外观");
  assert.equal(settingsSections.at(-1)?.label, "模型与账户");
});

test("settings navigation does not invent a target for unknown saved data", () => {
  assert.equal(settingsSection("models"), "models");
  assert.equal(settingsSection("appearance"), "appearance");
  assert.equal(settingsSection("mystery-plugin-pane"), "appearance");
  assert.equal(settingsSection(""), "appearance");
});
