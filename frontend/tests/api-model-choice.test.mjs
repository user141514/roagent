import assert from "node:assert/strict";
import test from "node:test";

import { effectiveApiModel, modelOptionLabels, catalogModelUnavailable } from "../src/api-model-choice.ts";

const catalog = ["gpt-5.5", "gpt-5.6-terra", "gpt-6-luna"];

test("explicit choice always wins and ignores tempting automatic upgrades", () => {
  assert.equal(effectiveApiModel({
    choice:"gpt-5.5", defaultModel:"gpt-5.5", available:catalog,
    text:"设计一个复杂系统", sub:true,
  }), "gpt-5.5");
  assert.equal(effectiveApiModel({
    choice:"gpt-6-luna", defaultModel:"gpt-5.5", available:catalog,
    text:"hi", sub:false,
  }), "gpt-6-luna");
});

test("auto only chooses declared catalog model with an explainable preflight", () => {
  const input={choice:"auto", defaultModel:"gpt-5.5", available:catalog};
  assert.equal(effectiveApiModel({...input, text:"检查磁盘空间",sub:false}),"gpt-5.5");
  assert.equal(effectiveApiModel({...input, text:"请委派两个智能体",sub:true}),"gpt-5.6-terra");
  assert.equal(effectiveApiModel({...input, text:"分析系统架构与可靠性",sub:false}),"gpt-5.6-terra");
  assert.equal(effectiveApiModel({...input, text:"研究",sub:false,available:["gpt-5.5"]}),"gpt-5.5");
  assert.equal(effectiveApiModel({...input, text:"复杂设计",sub:true,available:[]}),"gpt-5.5");
});

test("provider-recognized saved alias is usable, but arbitrary unlisted model is not", () => {
  const common={savedModel:"deepseek-v4-flash",available:["deepseek-flash","deepseek-v4-pro"],
    catalogConnected:true,savedModelRecognized:true};
  assert.equal(catalogModelUnavailable({...common,selectedModel:"deepseek-v4-flash"}),false);
  assert.equal(catalogModelUnavailable({...common,selectedModel:"unlisted-arbitrary"}),true);
  assert.equal(catalogModelUnavailable({...common,selectedModel:"deepseek-flash"}),false);
  assert.equal(catalogModelUnavailable({...common,selectedModel:"deepseek-v4-flash",savedModelRecognized:false}),true);
  assert.equal(catalogModelUnavailable({...common,selectedModel:"deepseek-v4-flash",catalogConnected:false}),false);
  assert.deepEqual(modelOptionLabels("deepseek-v4-flash",common.available,true)[0],{
    id:"deepseek-v4-flash",label:"deepseek-v4-flash（连接检查已识别）",
  });
});

test("model candidates only reflect official catalog; not inferred account access", () => {
  assert.deepEqual(modelOptionLabels("gpt-5.5",["gpt-6-luna","gpt-5.5"]),[
    {id:"gpt-5.5",label:"gpt-5.5"},
    {id:"gpt-6-luna",label:"gpt-6-luna"},
  ]);
  assert.deepEqual(modelOptionLabels("unlisted-model",["gpt-5.5"]),[
    {id:"unlisted-model",label:"unlisted-model（尚未从目录确认）"},
    {id:"gpt-5.5",label:"gpt-5.5"},
  ]);
});
