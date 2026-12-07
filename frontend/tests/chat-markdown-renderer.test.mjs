import test from 'node:test';
import assert from 'node:assert/strict';
import {createElement} from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {ChatMarkdown} from '../src/components/chat-markdown-renderer.ts';

test('real renderer supports nested GFM lists, tables, task lists and incomplete code blocks',()=>{
  const source=['## 磁盘','', '|盘符|GiB|','|---|---:|','|C:|8|','', '- [x] 已观测','  - **实际证据**','','```powershell','Get-Volume'].join('\n');
  const html=renderToStaticMarkup(createElement(ChatMarkdown,{source}));
  assert.match(html,/<h2>/);assert.match(html,/<table>/);assert.match(html,/<th/);assert.match(html,/<strong>实际证据/);
  assert.match(html,/type="checkbox"/);assert.match(html,/<pre>/);assert.match(html,/Get-Volume/);
});
test('model HTML, script links and remote images do not become executable elements',()=>{
  const source='<script>alert(1)</script>\n\n[bad](javascript:alert) ![private](https://evil.test/exfil)\n\n<a onclick="alert(1)">bad</a>';
  const html=renderToStaticMarkup(createElement(ChatMarkdown,{source}));
  assert.doesNotMatch(html,/<script|onclick=|href="javascript:|<img|src=/);
});
