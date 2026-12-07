import {createElement, memo} from 'react';
import Markdown, {type Components} from 'react-markdown';
import remarkGfm from 'remark-gfm';

function safeUrl(url:string):string{
  try {const parsed=new URL(url);return ['https:','http:','mailto:'].includes(parsed.protocol)?parsed.href:'';}
  catch {return url.startsWith('#')?url:'';}
}
const components:Components={
  table:({children})=>createElement('div',{className:'studio-md-table-scroll'},createElement('table',null,children)),
  pre:({children})=>createElement('div',{className:'studio-md-code'},createElement('pre',null,children)),
  a:({children,href})=>href?createElement('a',{href,target:'_blank',rel:'noopener noreferrer'},children):createElement('span',null,children),
  // Model text must not silently request remote images or leak local context.
  img:({alt})=>createElement('span',{className:'studio-md-image-alt'},alt||'[图片未自动加载]'),
};
export const ChatMarkdown=memo(function ChatMarkdown({source}:{source:string}){
  return createElement('div',{className:'studio-chat-markdown','data-markdown-renderer':'commonmark-gfm'},
    createElement(Markdown,{remarkPlugins:[remarkGfm],skipHtml:true,urlTransform:safeUrl,components},source));
});
