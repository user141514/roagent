/** Safe subset of CommonMark/GFM for ordinary model text.
 *
 * Rendering uses React text nodes, never innerHTML. HTML source remains
 * literal text; links must pass a protocol allowlist. No remote scripts,
 * custom HTML, or unsanitized Markdown parser output.
 */
export type InlineNode = {
  kind: "text" | "code" | "strong" | "em" | "strike" | "link";
  value?: string;
  url?: string;
  children?: InlineNode[];
};
export type MdBlock =
  | { kind: "paragraph" | "quote"; text: string }
  | { kind: "heading"; level: number; text: string }
  | { kind: "code"; language: string; code: string }
  | { kind: "rule" }
  | { kind: "list"; ordered: boolean; start: number; items: string[] }
  | { kind: "table"; columns: string[]; rows: string[][] };

export function safeHref(value: string): string | null {
  if (/^[\x00-\x20]*\/\//.test(value)) return null;
  try {
    const uri = new URL(value.trim());
    return ["https:", "http:", "mailto:"].includes(uri.protocol)
      ? uri.href : null;
  } catch {
    return null;
  }
}

export function parseInline(input: string, depth = 0): InlineNode[] {
  if (depth > 5 || !input) return [{ kind: "text", value: input }];
  const result: InlineNode[] = [];
  let pending = "";
  const flush = () => {
    if (pending) { result.push({ kind: "text", value: pending }); pending = ""; }
  };
  let i = 0;
  while (i < input.length) {
    if (input[i] === "\\" && i + 1 < input.length) {
      pending += input[i + 1]; i += 2; continue;
    }
    if (input[i] === "`") {
      const end = input.indexOf("`", i + 1);
      if (end > i + 1) {
        flush();
        result.push({ kind: "code", value: input.slice(i + 1, end) });
        i = end + 1; continue;
      }
    }
    if (input[i] === "[") {
      const endTitle = input.indexOf("](", i + 1);
      const endUrl = endTitle !== -1 ? input.indexOf(")", endTitle + 2) : -1;
      if (endTitle > i + 1 && endUrl > endTitle + 2) {
        const href = safeHref(input.slice(endTitle + 2, endUrl));
        if (href) {
          flush();
          result.push({
            kind: "link", url: href,
            children: parseInline(input.slice(i + 1, endTitle), depth + 1),
          });
          i = endUrl + 1; continue;
        }
      }
    }
    let matched = false;
    for (const [opening, kind] of [
      ["**", "strong"], ["__", "strong"], ["~~", "strike"],
      ["*", "em"], ["_", "em"],
    ] as const) {
      if (!input.startsWith(opening, i)) continue;
      const end = input.indexOf(opening, i + opening.length);
      if (end <= i + opening.length) continue;
      flush();
      result.push({
        kind, children: parseInline(input.slice(i + opening.length, end), depth + 1),
      });
      i = end + opening.length;
      matched = true; break;
    }
    if (matched) continue;
    pending += input[i++];
  }
  flush();
  return result;
}

function splitCells(line: string): string[] {
  const stripped = line.trim().replace(/^\|/, "").replace(/\|$/, "");
  return stripped.split(/(?<!\\)\|/).map((cell) => cell.trim().replace(/\\\|/g, "|"));
}
function tableDivider(line: string): boolean {
  const cells = splitCells(line);
  return cells.length >= 2 && cells.every((c) => /^:?-{3,}:?$/.test(c.trim()));
}
function listMatch(line: string): RegExpMatchArray | null {
  return line.match(/^\s{0,3}([-*+] |(\d{1,3})\. )(.+)$/);
}
function isStart(line: string, next: string): boolean {
  return /^\s{0,3}(#{1,6})\s+/.test(line) ||
    /^\s{0,3}(`{3,}|~{3,})/.test(line) ||
    /^\s{0,3}(---+|\*\*\*+|___+)\s*$/.test(line) ||
    /^\s{0,3}>/.test(line) || Boolean(listMatch(line)) ||
    (line.includes("|") && tableDivider(next));
}
export function parseMarkdown(text: string): MdBlock[] {
  const lines = text.replace(/\r\n?/g, "\n").split("\n");
  const output: MdBlock[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }
    const fence = line.match(/^\s{0,3}(`{3,}|~{3,})\s*([\w+#.-]*)/);
    if (fence) {
      const marker = fence[1][0];
      const count = fence[1].length;
      const lang = fence[2].slice(0, 30);
      const code: string[] = [];
      i++;
      while (i < lines.length && !new RegExp("^\\s{0,3}" + (marker === "`" ? "`" : "~") + "{" + count + ",}\\s*$").test(lines[i])) {
        code.push(lines[i++]);
      }
      if (i < lines.length) i++;
      output.push({ kind: "code", language: lang, code: code.join("\n") });
      continue;
    }
    const heading = line.match(/^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$/);
    if (heading) {
      output.push({ kind: "heading", level: heading[1].length, text: heading[2] });
      i++; continue;
    }
    if (/^\s{0,3}(---+|\*\*\*+|___+)\s*$/.test(line)) {
      output.push({ kind: "rule" }); i++; continue;
    }
    if (line.includes("|") && i + 1 < lines.length && tableDivider(lines[i + 1])) {
      const columns = splitCells(line);
      const rows: string[][] = [];
      i += 2;
      while (i < lines.length && lines[i].trim() && lines[i].includes("|")) {
        const cells = splitCells(lines[i++]);
        rows.push(columns.map((_, j) => cells[j] ?? ""));
      }
      output.push({ kind: "table", columns, rows });
      continue;
    }
    const list = listMatch(line);
    if (list) {
      const ordered = Boolean(list[2]);
      const start = ordered ? Number(list[2]) : 1;
      const items: string[] = [];
      while (i < lines.length) {
        const current = listMatch(lines[i]);
        if (!current || Boolean(current[2]) !== ordered) break;
        items.push(current[3]);
        i++;
        while (i < lines.length && /^ {2,}\S/.test(lines[i]) && !listMatch(lines[i])) {
          items[items.length - 1] += "\n" + lines[i++].trim();
        }
      }
      output.push({ kind: "list", ordered, start, items });
      continue;
    }
    if (/^\s{0,3}>/.test(line)) {
      const quoted: string[] = [];
      while (i < lines.length && /^\s{0,3}>/.test(lines[i])) {
        quoted.push(lines[i++].replace(/^\s{0,3}>\s?/, ""));
      }
      output.push({ kind: "quote", text: quoted.join("\n") });
      continue;
    }
    const parts = [line];
    i++;
    while (i < lines.length && lines[i].trim() &&
      !isStart(lines[i], lines[i + 1] || "")) {
      parts.push(lines[i++]);
    }
    output.push({ kind: "paragraph", text: parts.join("\n") });
  }
  return output;
}
