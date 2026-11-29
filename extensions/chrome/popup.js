'use strict';
const originEl=document.getElementById('origin'), status=document.getElementById('status');
const button=document.getElementById('preview');
let selected=null;
chrome.tabs.query({active:true,currentWindow:true}).then(([tab])=>{
  try {
    const url=new URL(tab.url);
    if(url.protocol!=='https:' || url.username || url.password) return;
    selected=url.origin;
    originEl.textContent=selected;
    button.disabled=false;
  } catch {}
});
button.addEventListener('click',async()=>{
  if(!selected) return;
  try {
    const result=await chrome.runtime.sendNativeMessage('us.npfs.stars_browser_preview',{op:'preview',origin:selected});
    status.textContent=result?.accepted===true ? 'Local host verified; no AI connection.' : 'Local host rejected preview.';
  } catch {
    status.textContent='Local host unavailable; no AI connection.';
  }
});
