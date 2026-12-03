"use strict";
const UI_REVISION = "20261110-stream3";
const $ = (id) => document.getElementById(id);
const state = {sid: localStorage.getItem("zhiyi-session"), turns: [], busy: false, ready: false, docs: [], health: null};
const initialEvidence = $("evidence-content").cloneNode(true);
const routeNames = {web:"联网增强",retrieve:"知识库问答", general:"通用对话", social:"日常交流", boundary:"科普边界", urgent:"紧急提醒", out_of_scope:"超出范围", insufficient:"依据不足"};
function node(tag, className, value) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (value !== undefined) el.textContent = value;
  return el;
}
function icon(id) {
  const el = document.createElementNS("http://www.w3.org/2000/svg","svg");
  const use = document.createElementNS("http://www.w3.org/2000/svg","use");
  use.setAttribute("href", "#i-" + id); el.append(use); return el;
}
async function api(path, options = {}) {
  const response = await fetch(path, options);
  let data;
  try { data = await response.json(); } catch { throw new Error("服务返回了无效响应，请检查启动窗口。"); }
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "请求参数不合法，请检查输入。");
  return data;
}
function error(message) {
  $("global-error").textContent = message;
  $("global-error").classList.toggle("hidden", !message);
}
function setView(view) {
  for (const id of ["chat","library","about"]) $(id+"-view").classList.toggle("hidden", id !== view);
  document.querySelectorAll(".nav-item").forEach(el => el.classList.toggle("active", el.dataset.view === view));
  $("page-name").textContent = {chat:"连续对话",library:"知识库",about:"项目说明"}[view];
  if (view === "library") loadLibrary();
}
document.querySelectorAll("[data-view]").forEach(el => el.addEventListener("click", () => setView(el.dataset.view)));
function setBusy(value) {
  state.busy = value;
  $("stop").classList.toggle("hidden", !value);
  $("send").disabled = value || !state.ready;
  $("new-chat").disabled = value;
  $("question").disabled = value;
  $("mode").disabled = value;
  document.querySelectorAll("[data-question]").forEach(el => el.disabled = value || !state.ready);
}
function scrollBottom() {
  const el = $("chat-scroll");
  el.scrollTop = el.scrollHeight;
}
function renderTurn(turn) {
  $("welcome").classList.add("hidden");
  const root = node("article","turn");
  const question = node("div","question-row");
  question.append(node("div","question-bubble",turn.question)); root.append(question);
  const label = node("div","answer-label");
  label.append(node("span","brand-mark","✳"), node("span","","知医"));
  const modeNames = {web:"Tavily 联网参考 · 本地模型回答",grounded:"基于资料生成 · 可核对原文", general:"本地模型回答", ollama:"原文证据选择", extractive:"原文摘录", unavailable:"模型暂不可用"};
  label.append(node("span","answer-mode", modeNames[turn.mode] || routeNames[turn.route]));
  root.append(label);
  const body = node("div","answer-body");
  if (turn.points.length) {
    body.append(node("p","","根据知识库中的资料："));
    for (const point of turn.points) {
      const p = node("p","",point.quote);
      const cite = node("button","cite-button","["+point.citation+"]");
      cite.type = "button";
      cite.setAttribute("aria-label","查看引用 "+point.citation);
      cite.addEventListener("click", () => {
        showEvidence(turn);
        const card = $("source-"+point.citation);
        if (card) { card.classList.add("highlight"); card.scrollIntoView({behavior:"smooth", block:"nearest"}); }
      });
      p.append(cite); body.append(p);
    }
  } else if (["grounded", "web"].includes(turn.mode)) {
    for (const part of turn.answer.split(/(\[\d+\])/g)) {
      const number = /^\[(\d+)\]$/.exec(part);
      if (number && turn.citations.some(c => c.number === Number(number[1]))) {
        const cite = node("button","cite-button",part);
        cite.type = "button";
        cite.setAttribute("aria-label","查看引用 "+number[1]);
        cite.addEventListener("click", () => {
          showEvidence(turn);
          const card = $("source-"+number[1]);
          if (card) { card.classList.add("highlight"); card.scrollIntoView({behavior:"smooth", block:"nearest"}); }
        });
        body.append(cite);
      } else body.append(document.createTextNode(part));
    }
  } else body.textContent = turn.answer;
  root.append(body);
  if (turn.notice) root.append(node("div","answer-notice",turn.notice));
  const footer = node("div","answer-footer");
  footer.append(node("span","",routeNames[turn.route] || turn.route),
    node("span","",(turn.elapsed_ms/1000).toFixed(2)+" 秒"),
    node("span","",turn.citations.length+" 条参考证据"));
  const source = node("button","text-button","查看依据与过程 ↗");
  source.addEventListener("click", () => {
    showEvidence(turn);
    if (window.innerWidth <= 640) $("evidence-content").scrollIntoView({behavior:"smooth"});
  });
  footer.append(source); root.append(footer);
  root.append(node("p","answer-disclaimer",turn.disclaimer));
  $("messages").append(root);
}
function showEvidence(turn) {
  const area = $("evidence-content"); area.replaceChildren();
  area.append(node("p","evidence-meta",turn.search ? turn.search.detail : turn.citations.length ? "参考资料 · 点击来源可核对原文" : "本次没有可引用的外部资料。"));
  if (turn.resolved_question !== turn.question) area.append(node("div","answer-notice","本次搜索词："+turn.resolved_question));
  for (const citation of turn.citations) {
    const card = node("article","source-card"); card.id = "source-"+citation.number;
    const header = node("header");
    header.append(node("span","source-number",String(citation.number)),node("strong","",citation.title));
    card.append(header, node("h4","",citation.section+" · 第 "+citation.page+" 页/网页"),
      node("p","",citation.text));
    if (citation.source_url && /^https?:\/\//.test(citation.source_url)) {
      const a = node("a","","查看来源网页 ↗");
      a.href = citation.source_url; a.target = "_blank"; a.rel = "noopener noreferrer"; card.append(a);
    } else card.append(node("h4","","用户上传资料 · 未经医学审核"));
    if(citation.document_id){
      const open = node("button","text-button","浏览本地文档");
      open.addEventListener("click",()=>openDocument(citation.document_id)); card.append(open);
    }
    if(citation.searched_at)card.append(node("small","","搜索时间："+new Date(citation.searched_at).toLocaleString("zh-CN")));
    area.append(card);
  }
  const details = node("details","trace"); details.open = true;
  details.append(node("summary","","本次处理过程"));
  const ol = node("ol");
  for (const step of turn.trace) {
    const li = node("li","",step.step); li.append(node("small","",step.detail)); ol.append(li);
  }
  details.append(ol); area.append(details);
}
async function streamChat(payload, signal, onEvent, onActivity) {
  const response = await fetch("/api/chat/stream", {method:"POST", headers:{"Content-Type":"application/json","X-Chat-UI":UI_REVISION}, body:JSON.stringify(payload), signal});
  if(!response.ok){
    const data=await response.json();
    throw new Error(typeof data.detail === "string" ? data.detail : "请求参数不合法。");
  }
  const reader=response.body.getReader();
  const decoder=new TextDecoder();
  let buffer="";
  try {
    while(true){
      const {value,done}=await reader.read();
      if(done)break;
      onActivity();
      buffer+=decoder.decode(value,{stream:true});
      let boundary;
      while((boundary=buffer.indexOf("\n"))>=0){
        const line=buffer.slice(0,boundary);buffer=buffer.slice(boundary+1);
        if(!line.trim())continue;
        const event=JSON.parse(line);
        if(event.type === "error")throw new Error(event.detail);
        if(event.type === "done")return event.result;
        onEvent(event);
      }
    }
    throw new Error("连接提前结束，尚未收到完整回答。请刷新查看会话或重试。");
  } finally { await reader.cancel().catch(()=>{}); }
}
async function submit(question) {
  if (state.busy || !state.ready || !question.trim()) return;
  setView("chat"); error(""); setBusy(true);
  $("welcome").classList.add("hidden");
  const pending=node("article","turn stream-turn");
  const questionRow=node("div","question-row");
  questionRow.append(node("div","question-bubble",question));
  const status=node("div","answer-notice","正在理解问题…");
  const body=node("div","answer-body");
  pending.append(questionRow,status,body);$("messages").append(pending);scrollBottom();
  const abort=new AbortController();state.controller=abort;state.cancelRequested=false;
  let timer;
  const started=performance.now();
  let stage="正在理解问题…";
  const updateProgress=()=>{
    const elapsed=Math.floor((performance.now()-started)/1000);
    status.textContent=stage+" · 已用时 "+elapsed+" 秒";
  };
  const progressTimer=setInterval(updateProgress,1000);
  const keepAlive=()=>{clearTimeout(timer);timer=setTimeout(()=>abort.abort(),120000);};
  keepAlive();
  try {
    const result=await streamChat({question,session_id:state.sid,mode:$("mode").value},abort.signal,event=>{
      if(event.type === "session"){
        state.sid=event.session_id;localStorage.setItem("zhiyi-session",state.sid);
      }else if(event.type === "status"){
        stage=event.detail;updateProgress();
      }else if(event.type === "sources"){
        showEvidence({question,resolved_question:event.resolved_question,search:event.search,
          citations:event.search.sources.map((source,index)=>({number:index+1,title:source.title,source_url:source.url,
            text:source.snippet,section:"Tavily 网页参考",page:1,searched_at:event.search.searched_at})),
          trace:[{step:event.search.status === "skipped" ? "本轮不搜索" : "搜索与筛选",detail:event.search.detail},{step:"本地模型",detail:"正在生成回答，可先查看来源。"}]});
      }else if(event.type === "token"){
        stage="正在生成回答";updateProgress();
        body.append(document.createTextNode(event.text));
        scrollBottom();
      }
    },keepAlive);
    state.sid=result.session_id;localStorage.setItem("zhiyi-session",state.sid);
    state.turns.push(result);pending.remove();renderTurn(result);showEvidence(result);$("question").value="";
  } catch (failure) {
    const message=failure.name === "AbortError" ? (state.cancelRequested ? "已停止本次生成，部分内容未作为完整回答保存。" : "服务长时间没有响应，请检查启动窗口后重试。") : failure.message;
    if(body.textContent){status.textContent=message;}else{pending.remove();}
    if(!state.cancelRequested)error(message);
    if(!state.turns.length && !body.textContent)$("welcome").classList.remove("hidden");
  } finally {clearTimeout(timer);clearInterval(progressTimer);state.controller=null;setBusy(false);$("question").focus();scrollBottom();}
}
$("stop").addEventListener("click",()=>{state.cancelRequested=true;state.controller?.abort();});
$("chat-form").addEventListener("submit",e=>{e.preventDefault(); submit($("question").value);});
$("question").addEventListener("keydown",e=>{
  if(e.key === "Enter" && !e.shiftKey && !e.isComposing) {e.preventDefault();submit($("question").value);}
});
document.querySelectorAll("[data-question]").forEach(el=>el.addEventListener("click",()=>{
  $("question").value=el.dataset.question;submit(el.dataset.question);
}));
$("new-chat").addEventListener("click",()=>{
  if(state.busy)return;
  state.sid=null;state.turns=[];localStorage.removeItem("zhiyi-session");
  $("messages").replaceChildren();$("welcome").classList.remove("hidden");
  $("evidence-content").replaceChildren(...Array.from(initialEvidence.cloneNode(true).childNodes));
  $("question").value="";error("");setView("chat");$("question").focus();
});
$("export").addEventListener("click",()=>{
  if(!state.turns.length){error("当前还没有对话。提问后即可导出包含引用的对话记录。");return;}
  const text = ["# 知医 · 科普问答记录", ...state.turns.map(t=>
    "## 问题\n"+t.question+"\n\n"+t.answer+"\n\n"+t.disclaimer+"\n\n"+
    t.citations.map(c=>"["+c.number+"] "+c.title+" / "+c.section+"\n"+(c.source_url || "用户上传资料")+"\n"+c.text).join("\n\n"))].join("\n\n");
  const url=URL.createObjectURL(new Blob([text],{type:"text/markdown;charset=utf-8"}));
  const a=node("a");a.href=url;a.download="知医-科普问答记录.md";a.click();setTimeout(()=>URL.revokeObjectURL(url),500);
});
async function loadLibrary(){
  try {
    state.docs=await api("/api/documents");
    $("nav-count").textContent=state.docs.length;
    $("document-count").textContent=state.docs.length;
    const stats=$("library-stats");stats.replaceChildren();
    for(const [value,label] of [[state.docs.length,"份科普资料"],[state.docs.reduce((n,d)=>n+d.chunk_count,0),"个可检索片段"],["本地","资料与向量持久化"]]){
      const box=node("div","stat");box.append(node("strong","",String(value)),node("span","",label));stats.append(box);
    }
    const area=$("document-list");area.replaceChildren();
    for(const doc of state.docs){
      const card=node("article","document-card");const badge=node("div","doc-icon");badge.append(icon("book"));
      card.append(badge,node("h3","",doc.title),node("p","",doc.publisher));
      card.append(node("p","",doc.builtin ? "本地快照 · 原文科普节选" : "用户上传 · 未经医学审核"));
      const footer=node("footer");footer.append(node("span","",doc.chunk_count+" 个片段"));
      const open=node("button","","查看资料 ↗");open.addEventListener("click",()=>openDocument(doc.id));footer.append(open);
      card.append(footer);area.append(card);
    }
  }catch(e){error(e.message);}
}
async function openDocument(id){
  try{
    const doc=await api("/api/documents/"+encodeURIComponent(id));
    const area=$("document-detail");area.replaceChildren();
    area.append(node("h2","",doc.title),node("p","",doc.publisher+" · "+doc.chunk_count+" 个片段"));
    if(doc.source_url && /^https:\/\//.test(doc.source_url)){
      const a=node("a","","打开原始网页 ↗");a.href=doc.source_url;a.target="_blank";a.rel="noopener noreferrer";area.append(a);
    }
    if(doc.retrieved_at)area.append(node("p","","获取时间："+new Date(doc.retrieved_at).toLocaleString("zh-CN")));
    if(doc.editorial_note)area.append(node("p","",doc.editorial_note));
    for(const c of doc.chunks)area.append(node("h3","",c.section+" · 第 "+c.page+" 页/网页"),node("p","",c.text));
    $("document-dialog").showModal();
  }catch(e){error(e.message);}
}
$("close-dialog").addEventListener("click",()=>$("document-dialog").close());
$("document-dialog").addEventListener("click",e=>{if(e.target===$("document-dialog"))$("document-dialog").close();});
$("upload").addEventListener("change",async e=>{
  const file=e.target.files[0];if(!file)return;
  if(file.size>5*1024*1024){$("upload-status").textContent="文件超过 5 MB，请拆分后上传。";e.target.value="";return;}
  const body=new FormData();body.append("file",file);
  e.target.disabled=true;$("upload-status").textContent="正在解析文档并生成向量，请稍候…";error("");
  try{
    const result=await api("/api/documents",{method:"POST",body});
    $("upload-status").textContent=result.duplicate ? "该资料已在知识库中，没有重复导入。" : "导入完成，新增 "+result.chunks+" 个可检索片段。";
    await loadLibrary();
  }catch(e){$("upload-status").textContent=e.message;}
  finally{e.target.disabled=false;e.target.value="";}
});
async function initialize(){
  setBusy(false);
  try{
    state.health=await api("/api/health");
    if(!state.health.chat_streaming)throw new Error("后台仍是旧版，请重启项目后再打开页面。");
    state.ready=true;
    $("system-dot").classList.add("ready");
    $("system-label").textContent=state.health.llm_available ? (state.health.search_status === "not_configured" ? "本地模型已就绪 · 待配置 Tavily" : "实时输出已启用 · Tavily 按需搜索") : "本地模型未就绪 · 请启动 Ollama";
    $("nav-count").textContent=state.health.documents;
    if(!state.health.llm_available)error("请启动 Ollama 并下载配置的模型后提问。");
    setBusy(false);
    if(state.sid){
      try{const data=await api("/api/sessions/"+encodeURIComponent(state.sid));state.turns=data.turns;
        for(const turn of data.turns)renderTurn(turn);
        if(data.turns.length){showEvidence(data.turns[data.turns.length-1]);scrollBottom();}
      }catch{localStorage.removeItem("zhiyi-session");state.sid=null;}
    }
  }catch(e){
    $("system-label").textContent="服务尚未就绪";error(e.message+" 请检查启动窗口；10 秒后自动重试。");
    setTimeout(()=>{error("");initialize();},10000);
  }
}
initialize();
