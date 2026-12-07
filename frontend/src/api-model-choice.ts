/** One model per accepted Chat turn. "Auto" is a local, visible preflight
 * policy, not an undisclosed model API call, capability claim, or retry. */
export type ModelChoiceInput = {
  choice:string; defaultModel:string; available:readonly string[];
  text:string; sub:boolean;
};

export function effectiveApiModel({
  choice,defaultModel,available,text,sub,
}:ModelChoiceInput):string{
  if(choice && choice!=="auto")return choice;
  if(choice!=="auto")return defaultModel;
  // Opt-in automatic selection; the exact result is shown BEFORE Send.
  // Do not claim a listed model is approved for tools or cheap to run.
  const demanding=sub || text.length>450 ||
    /复杂|多步骤|跨模块|架构|体系|深入|研究|科研|重构|调研|审计/.test(text);
  if(demanding && available.includes("gpt-5.6-terra"))return "gpt-5.6-terra";
  return defaultModel;
}

/** The provider can recognize a saved legacy alias even when the raw model
 * catalog lists only its newer canonical name. This never authorizes a
 * different, unlisted model or claims that an inference has succeeded. */
export function catalogModelUnavailable({
  selectedModel,savedModel,available,catalogConnected,savedModelRecognized,
}:{
  selectedModel:string;savedModel:string;available:readonly string[];
  catalogConnected:boolean;savedModelRecognized:boolean;
}):boolean{
  return catalogConnected&&available.length>0&&
    !available.includes(selectedModel)&&
    !(selectedModel===savedModel&&savedModelRecognized);
}

export function modelOptionLabels(
  defaultModel:string,available:readonly string[],savedModelRecognized=false,
):Array<{
  id:string;label:string;
}>{
  const catalog=[...new Set(available)].sort();
  const entries=defaultModel?[defaultModel,...catalog.filter(id=>id!==defaultModel)]:catalog;
  return entries.map(id=>({
    id,label:catalog.includes(id)?id:
      id===defaultModel&&savedModelRecognized?id+"（连接检查已识别）":
      id+"（尚未从目录确认）",
  }));
}
