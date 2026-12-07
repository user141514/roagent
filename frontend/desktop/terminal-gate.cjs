"use strict";

/** 
 * A Windows ConPTY terminal does not guarantee CRLF before a newly painted
 * output line. It can emit CSI cursor-position + line characters instead.
 * Require a line break AFTER a unique marker; command echo retains quotes
 * around the marker and must not count as a completed execution receipt.
 */
function gateOutcome(output, marker) {
  if (!/^[A-Z0-9_]{8,70}$/.test(marker)) {
    throw new Error("Invalid verification marker");
  }
  if (typeof output !== "string") return "pending";
  const fail = new RegExp(marker + "_FAIL(?:\\r\\n|\\r|\\n)");
  const pass = new RegExp(marker + "_PASS(?:\\r\\n|\\r|\\n)");
  // A hard failure dominates a contradictory success receipt.
  if (fail.test(output)) return "failed";
  if (pass.test(output)) return "passed";
  return "pending";
}

module.exports = {gateOutcome};
