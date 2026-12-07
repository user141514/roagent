"""Read-only metadata for recent Codex OAuth logs; never print URLs, secrets, IDs, or raw bodies."""
from __future__ import annotations
import pathlib
import sqlite3
from datetime import datetime, timezone, timedelta

db_path = pathlib.Path.home() / ".codex" / "logs_2.sqlite"
conn = sqlite3.connect("file:" + db_path.as_posix() + "?mode=ro", uri=True, timeout=6)
max_ts = conn.execute("SELECT max(ts) FROM logs").fetchone()[0]
terms = [
    "account/login/start", "account/login/completed", "loginid",
    "authurl", "login", "oauth", "callback", "authorization",
    "token exchange", "code exchange", "http 401", "http 403",
]
rows = conn.execute(
    """SELECT ts, level, target, feedback_log_body, process_uuid
       FROM logs WHERE ts > ? ORDER BY ts DESC LIMIT 7000""",
    (max_ts - 7200,),
).fetchall()
found = 0
for ts, level, target, body, process_uuid in reversed(rows):
    content = (body or "").lower()
    matches = [term for term in terms if term in content]
    if not matches:
        continue
    # Skip the high-volume generic auth/authz usage in unrelated modules.
    if not (any(term in matches for term in terms[:6])
            or ("callback" in matches and "codex" in target)
            or ("token exchange" in matches)):
        continue
    when = datetime.fromtimestamp(ts, timezone.utc).astimezone(timezone(timedelta(hours=8)))
    flags = []
    if "error" in content or "failed" in content: flags.append("has_error_words")
    if "success" in content: flags.append("has_success_word")
    if "401" in content: flags.append("http_401_in_body")
    if "403" in content: flags.append("http_403_in_body")
    print(when.strftime("%H:%M:%S"), level, target, ",".join(matches),
          ",".join(flags), "body_bytes=" + str(len(body or "")))
    found += 1
    if found >= 110:
        break
print("LOG_MATCHES", found, "out_of_recent", len(rows))
conn.close()
