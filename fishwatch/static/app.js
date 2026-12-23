const $=s=>document.querySelector(s);
async function api(path, options){const r=await fetch(path,options);if(!r.ok)throw new Error(await r.text());return r.json()}
async function loadStatus(){try{const s=await api('/api/status');$('#events').textContent=s.events;$('#cards').textContent=s.queued;$('#source-state').textContent=s.real_source==='未验证'?'未验证真实货源':'真实货源';}catch(e){console.error(e)}}
async function loadEvents(){
 const rows=await api('/api/events'); const q=$('#search').value.trim();
 $('#rows').innerHTML=rows.filter(r=>!q||JSON.stringify(r).includes(q)).map(r=>{
  const raw=r.raw||{}; const title=raw.title||'(无标题)';
  const price=raw.price_fen==null?'未知':`¥${(raw.price_fen/100).toFixed(2)}`;
  const hit=r.decision==='queued'; const cls=hit?'hit':r.decision==='duplicate'?'dup':'';
  const time=r.local_ms==null?'—':`${r.local_ms} ms`;
  return `<tr><td><b>${escapeHtml(title)}</b><br><small>${escapeHtml(raw.seller_name||'卖家未知')} · ${escapeHtml(raw.region||'地区未知')}</small></td><td class="price">${price}</td><td>${r.rule_ids.join(' | ')||'—'}</td><td><span class="pill ${cls}">${r.decision}</span></td><td>${r.send_state}</td><td>${time}</td></tr>`;
 }).join('');
}
function escapeHtml(v){return String(v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
$('#replay').addEventListener('click',async()=>{
 $('#replay').disabled=true; $('#replay').textContent='回放中…';
 try{const r=await api('/api/demo/start',{method:'POST'}); $('#cards').textContent=r.cards;$('#events').textContent=r.count;$('#p95').textContent=r.p95_local_ms==null?'N/A':`${r.p95_local_ms} ms`;$('#sync').textContent=new Date().toLocaleTimeString('zh-CN');await loadEvents()}finally{$('#replay').disabled=false;$('#replay').textContent='一键离线回放'}
});
$('#search').addEventListener('input',loadEvents);
loadStatus();loadEvents();

document.querySelectorAll('nav button').forEach(button=>{
  button.addEventListener('click',()=>{
    document.querySelectorAll('nav button').forEach(b=>b.classList.remove('active'));
    button.classList.add('active');
    const page=button.dataset.page;
    if(page==='monitor'){location.reload();return}
    if(page==='tasks') showTasks();
    if(page==='ding') showDing();
    if(page==='diagnostics') showDiagnostics();
  });
});

async function showTasks(){
  $('#title').textContent='关键词任务';
  $('#subtitle').textContent='规则保存后立即用于后续事件';
  const rules=await api('/api/rules');
  $('.table-card').innerHTML=`<div class="table-head"><b>规则与黑名单</b></div><div style="padding:16px">
    <textarea id="rules-json" style="width:100%;height:390px;font-family:Consolas,monospace;border:1px solid #e5e9f2;border-radius:8px;padding:12px">${escapeHtml(JSON.stringify(rules,null,2))}</textarea>
    <div style="margin-top:10px"><button id="save-rules" class="primary" style="border:0;background:#2563eb;color:#fff;padding:9px 12px;border-radius:7px">保存规则</button></div></div>`;
  $('#save-rules').addEventListener('click',async()=>{
    try{const cfg=JSON.parse($('#rules-json').value);await api('/api/rules',{method:'PUT',headers:{'content-type':'application/json'},body:JSON.stringify({rules:cfg.rules||[],blocked_sellers:cfg.blocked_sellers||[]})});alert('规则已保存')}catch(e){alert('JSON 或保存失败：'+e.message)}
  });
}

async function showDing(){
  $('#title').textContent='推送设置';
  $('#subtitle').textContent='生产转发默认关闭；测试只会由此按钮主动发送一条';
  $('.table-card').innerHTML=`<div class="table-head"><b>钉钉机器人</b></div><div style="padding:16px;display:grid;grid-template-columns:repeat(2,1fr);gap:10px">
    <label>机器人类型<select id="ding-kind"><option value="webhook">兼容 Webhook</option><option value="enterprise">企业机器人</option></select></label>
    <label>目标群标识<input id="ding-conversation" placeholder="企业 openConversationId"></label>
    <label>Webhook URL<input id="ding-webhook" type="password"></label>
    <label>加签密钥<input id="ding-secret" type="password"></label>
    <label>AppKey<input id="ding-appkey" type="password"></label>
    <label>AppSecret<input id="ding-appsecret" type="password"></label>
    <label>RobotCode<input id="ding-robot" type="password"></label>
    <div><button id="save-ding" style="padding:9px 12px;border:1px solid #e5e9f2;border-radius:7px;background:#fff">保存配置</button> <button id="test-ding" style="padding:9px 12px;border:0;border-radius:7px;background:#2563eb;color:#fff">发送 1 条测试消息</button></div>
  </div>`;
  document.querySelectorAll('.table-card input,.table-card select').forEach(e=>e.style.cssText='width:100%;margin-top:5px;padding:8px;border:1px solid #e5e9f2;border-radius:6px');
  document.querySelectorAll('.table-card label').forEach(e=>e.style.cssText='font-size:12px;color:#64748b');
  $('#save-ding').onclick=async()=>{
    const body={kind:$('#ding-kind').value,webhook_url:$('#ding-webhook').value,secret:$('#ding-secret').value,app_key:$('#ding-appkey').value,app_secret:$('#ding-appsecret').value,robot_code:$('#ding-robot').value,open_conversation_id:$('#ding-conversation').value};
    await api('/api/ding/config',{method:'PUT',headers:{'content-type':'application/json'},body:JSON.stringify(body)});alert('配置已保存');
  };
  $('#test-ding').onclick=async()=>{
    try{const r=await api('/api/ding/test',{method:'POST'});alert(r.success?'测试受理：'+(r.process_key||'已受理'):'测试失败：'+r.message)}catch(e){alert('测试未发送：'+e.message)}
  };
}

function showDiagnostics(){
  $('#title').textContent='诊断与验收';
  $('#subtitle').textContent='测试、真实来源、真实钉钉和手机到达必须分别核对';
  $('.table-card').innerHTML=`<div class="table-head"><b>验证状态</b></div><div style="padding:16px">
    <table><tbody>
      <tr><td>本地回放</td><td>已实现并有自动化证据</td></tr>
      <tr><td>真实商品来源</td><td>未验证：未取得授权</td></tr>
      <tr><td>真实钉钉发送</td><td>未验证：未包含真实凭据</td></tr>
      <tr><td>手机到达</td><td>未验证：需人工校时</td></tr>
    </tbody></table>
    <div style="margin-top:14px"><a href="/api/export/demo.csv" style="color:#2563eb">导出脱敏 demo.csv</a></div>
  </div>`;
}
