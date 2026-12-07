import test from "node:test";
import assert from "node:assert/strict";
import {parseMarkdown, parseInline, safeHref} from "../src/chat-markdown-parser.ts";

test("Markdown headings, GFM tables, lists, quotes and code", () => {
  const source = ["# 磁盘概览", "", "|盘符|已用|", "|:---|---:|", "|C:|96%|", "|F:|65%|", "", "1. C 盘紧张", "2. F 盘空间多", "", "> 仅代表已观察到的容量。", "", "```powershell", "Get-Volume", "```"].join("\n");
  const blocks = parseMarkdown(source);
  assert.deepEqual(blocks.map(x=>x.kind),["heading","table","list","quote","code"]);
  assert.deepEqual(blocks[1].rows,[["C:","96%"],["F:","65%"]]);
  assert.equal(blocks[2].ordered,true);
  assert.equal(blocks[4].code,"Get-Volume");
});

test("inline formatting and links are tokenized safely", () => {
  const tokens=parseInline("**粗体** *斜体* ~~废弃~~ `code` [详情](https://example.com/help)");
  for(const kind of ["strong","em","strike","code","link"]){
    assert.ok(tokens.some(t=>t.kind===kind),kind);
  }
});

test("unsafe links and raw HTML cannot execute", () => {
  assert.equal(safeHref("javascript:alert(1)"),null);
  assert.equal(safeHref("data:text/html,evil"),null);
  assert.equal(safeHref("//evil.example"),null);
  assert.equal(safeHref("file:///C:/private"),null);
  assert.equal(safeHref("https://example.com/"),"https://example.com/");
  assert.ok(parseInline("[unsafe](javascript:alert(1))").every(x=>x.kind!=="link"));
  const html=parseMarkdown("<img src=x onerror=alert(1)>");
  assert.equal(html[0].text,"<img src=x onerror=alert(1)>");
});

test("incomplete stream preserves fenced source", () => {
  const b=parseMarkdown("## 盘符\n\n```text\nunfinished");
  assert.equal(b.at(-1).kind,"code");
  assert.equal(b.at(-1).code,"unfinished");
  assert.deepEqual(parseMarkdown(""),[]);
});
