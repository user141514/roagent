/** Known official API endpoints. A route never silently changes a user Key. */
export type ChatWireProtocol="responses"|"chat_completions"|"anthropic_messages";
export function recommendedProtocol(baseUrl:string, current:ChatWireProtocol):ChatWireProtocol {
  let route:URL;
  try{route=new URL(baseUrl);}catch{return current;}
  const path=route.pathname.replace(/\/$/,"");
  if(route.hostname==="api.deepseek.com"){
    if(path==="/anthropic"||path==="/anthropic/v1")return "anthropic_messages";
    if((path===""||path==="/v1")&&current==="anthropic_messages")return "responses";
  }
  if(route.hostname==="api.openai.com"&&current==="anthropic_messages")return "responses";
  return current;
}
export function protocolMismatch(baseUrl:string,protocol:ChatWireProtocol):string|null{
  const matched=recommendedProtocol(baseUrl,protocol);
  if(matched===protocol)return null;
  if(matched==="anthropic_messages")return "此 DeepSeek 地址使用 Anthropic Messages，不能以 Responses 协议发送。";
  return "当前地址应使用 Responses 或 Chat Completions 协议。";
}
