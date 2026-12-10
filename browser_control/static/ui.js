'use strict';
const $ = id => document.getElementById(id);
const showStatus = message => { $('status').textContent = message; };
let inflight = false;
let viewport = { width: 1280, height: 800 };
let pollTimer;
let wantLive = false;
let liveConnected = false;
let previewAllowed = false;
let previewTimer;
let snapshotPending = false;
let manualOwned = false;
let privacyActive = false;
let secureActive = false;
let manualTimer;
let manualBusy = false;
let gesture = null;
let scrollBusy = false;
let addressDirty = false;
let navigating = false;
let currentPage = null;
let statusLatencyMs = null;
let frameReady = false;
let frameTarget = null;
let previewRevision = null;
let viewerEpoch = 0;
let commandBusy = false;
let snapshotStarted = 0;
let snapshotMs = null;
let adaptiveQuality = 65;
let fastFrames = 0;
let filesBusy = false;
let pendingTransfers = false;
let reconnectFailures = 0;
let checkpointTabs = [];

async function api(path, options = {}) {
  const res = await fetch(path, { credentials: 'same-origin', cache: 'no-store', ...options });
  if (res.status === 401) { location.assign('/login'); throw new Error('Authentication required'); }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || body.error || `HTTP ${res.status}`);
  }
  return res;
}
async function command(op, args = {}) {
  return (await api('/api/command', {
    method: 'POST', headers: { 'Content-Type':'application/json', 'X-STARS-BROWSER-UI':'1', ...(manualOwned ? {'X-Stars-Manual':'1'} : {}) },
    body: JSON.stringify({ op, ...args, ...(['click','scroll'].includes(op) && ('x' in args || 'y' in args) ? {preview_revision:previewRevision} : {}) })
  })).json();
}
async function execute(op, args = {}) {
  if (commandBusy || navigating || manualBusy) return;
  commandBusy = true;
  const epoch = viewerEpoch;
  try {
    const result=await command(op, args);
    if (epoch !== viewerEpoch) return;
    stopPreview();
    if (['tab_new','tab_select','tab_close','back','forward','reload','viewport'].includes(op)) {
      frameReady = false;
      stopPreview();
      addressDirty = false;
    }
    await refresh();
    if (epoch === viewerEpoch && result.resource_warning) showStatus(result.resource_warning);
    return epoch === viewerEpoch;
  }
  catch (err) { if (epoch === viewerEpoch) showStatus(`Error: ${err.message}`); return false; }
  finally { commandBusy = false; }
}
function clearViewerContent() {
  previewRevision = null;
  currentPage = null;
  checkpointTabs = [];
  $('checkpointsList').replaceChildren();
  $('bookmarksList').replaceChildren();
  $('diagnosticsText').textContent = 'Unavailable';
  $('screenText').textContent = '';
  if ($('textDialog').open) $('textDialog').close();
  $('files').replaceChildren();
  $('filesCount').textContent = '0';
  $('transferCapacity').textContent = 'Transfer capacity unavailable';
  pendingTransfers = false;
  $('url').value = '';
  $('typing').value = '';
  $('uploadFile').value = '';
  addressDirty = false;
  $('tabs').replaceChildren();
}
async function refresh() {
  if (inflight || document.hidden) return;
  inflight = true;
  const epoch = viewerEpoch;
  const abort = new AbortController();
  const timeout = setTimeout(() => abort.abort(), 12000);
  try {
    const started = performance.now();
    const data = await (await api('/api/status', {signal:abort.signal})).json();
    if (epoch !== viewerEpoch || document.hidden) return;
    statusLatencyMs = Math.round(performance.now()-started);
    const recovered = reconnectFailures > 0 || document.documentElement.dataset.connection !== 'online';
    reconnectFailures=0;
    document.documentElement.dataset.connection = 'online';
    $('connectionBadge').textContent = 'Connected';
    const privacyChanged = privacyActive !== (data.privacy_active === true) ||
      secureActive !== (data.secure_active === true) || (manualOwned && data.manual_owned !== true);
    if (privacyChanged) {
      viewerEpoch += 1;
      previewAllowed = false;
      clearViewerContent();
      stopPreview();
    }
    privacyActive = data.privacy_active === true;
    secureActive = data.secure_active === true;
    if (privacyActive && !data.manual_owned) {
      if (manualOwned) finishManualUI();
      $('aiPill').textContent = secureActive ? 'Privacy locked' : 'AI waiting for you';
      previewAllowed = false;
      clearViewerContent();
      $('diagnosticsText').textContent = 'Private handoff';
      stopPreview();
      syncLive();
      showStatus(secureActive ? 'Secure sign-in remains paused. Choose Secure sign-in to regain control.' : 'AI paused. Tap Take control to continue, or Secure sign-in for sensitive input.');
      return;
    }
    const nextViewport = data.viewport || viewport;
    previewRevision = typeof data.preview_revision==='string' ? data.preview_revision : null;
    const nextTarget = JSON.stringify([data.tab,data.url,nextViewport.width,nextViewport.height,previewRevision]);
    if (frameTarget !== nextTarget) stopPreview();
    frameTarget = nextTarget;
    currentPage = {url:data.url,title:data.title || ''};
    checkpointTabs = data.tabs.map(t=>t.url).filter(u=>typeof u==='string');
    viewport = nextViewport;
    if (!addressDirty && !navigating && document.activeElement !== $('url')) {
      $('url').value = data.url === 'about:blank' ? '' : data.url;
    }
    const tabs = $('tabs');
    const labels = data.tabs.map(t => (t.label || t.title || 'New tab').slice(0, 30));
    if (tabs.options.length !== labels.length || labels.some((v, i) => tabs.options[i]?.text !== v)) {
      tabs.replaceChildren();
      for (const [i, label] of labels.entries()) {
        const opt = document.createElement('option'); opt.value = String(i); opt.textContent = label; tabs.add(opt);
      }
    }
    tabs.value = String(data.tab);
    $('viewport').textContent = data.view_mode === 'compact' ? 'Compact' : 'Desktop';
    const remaining = Math.max(0, Number(data.mcp_grant_remaining) || 0);
    if (manualOwned && !data.manual_owned) finishManualUI();
    const unattended = data.mcp_unattended === true;
    document.documentElement.dataset.aiGrant = unattended || remaining > 0 ? 'active' : 'locked';
    $('grantStatus').textContent = unattended ? 'Unattended · until revoked' : remaining > 0 ? ('Enabled · ' + Math.ceil(remaining / 60) + ' min remaining') : 'Locked · permission required';
    $('aiPill').textContent = secureActive ? 'Private sign-in' : privacyActive ? 'AI paused · human control' : unattended ? 'AI unattended' : remaining > 0 ? 'AI enabled' : 'AI locked';
    $('resumeUnattended').hidden = !data.mcp_unattended_configured || unattended;
    showStatus(`${data.title || 'New tab'} · ${data.url}`);
    previewAllowed = !privacyActive || manualOwned;
    syncLive();
    if (recovered) {
      listFiles();
      if ($('bookmarksPanel').open) refreshBookmarks();
      if ($('checkpointsPanel').open) refreshCheckpoints();
      if ($('diagnosticsPanel').open) refreshDiagnostics();
    }
  } catch(err) {
    if (epoch !== viewerEpoch) return;
    previewAllowed = false;
    clearViewerContent();
    stopPreview();
    syncLive();
    document.documentElement.dataset.connection = 'offline';
    reconnectFailures += 1;
    $('connectionBadge').textContent = 'Reconnecting';
    try {
      const signal=AbortSignal.timeout(3000);
      const response=await fetch('/healthz',{cache:'no-store',credentials:'same-origin',signal});
      if (epoch === viewerEpoch && !document.hidden) {
        $('connectionBadge').textContent=response.status===503 ? 'Browser unavailable' :
          response.ok ? 'Viewer unavailable' : 'Disconnected';
      }
    } catch (_) {
      if (epoch===viewerEpoch) $('connectionBadge').textContent='Disconnected';
    }
    if (epoch === viewerEpoch) showStatus('Connection unavailable; retrying status only. No actions replayed.');
  }
  finally {
    clearTimeout(timeout);
    inflight = false;
    if (epoch !== viewerEpoch && !document.hidden) refresh();
  }
}
const bind = (id, op, args = () => ({})) => $(id).addEventListener('click', () => execute(op, args()));
bind('back','back'); bind('forward','forward'); bind('refresh','reload');
$('url').addEventListener('input', () => { addressDirty = true; });
$('go').addEventListener('click', () => navigateAddress($('url').value.trim()));
$('searchWeb').addEventListener('click', () => {
  const query = $('url').value.trim();
  if (!query || query.length > 500) { showStatus('Enter a search of 1–500 characters'); return; }
  if (privacyActive) { showStatus('Search unavailable during private handoff'); return; }
  if (confirm('Search DuckDuckGo for the entered text?')) {
    navigateAddress('https://duckduckgo.com/?q=' + encodeURIComponent(query));
  }
});
async function navigateAddress(address) {
  if (navigating || commandBusy || manualBusy) return;
  if (!address) { showStatus('Enter a website address'); return; }
  navigating = true;
  const epoch = viewerEpoch;
  $('go').disabled = true;
  $('url').readOnly = true;
  try {
    const result = await command('navigate', {url:address});
    if (epoch !== viewerEpoch) return;
    stopPreview();
    $('url').value = result.url === 'about:blank' ? '' : result.url;
    addressDirty = false;
    await refresh();
    if (epoch !== viewerEpoch) return;
    if (result.download_started) {
      await listFiles();
      if (epoch === viewerEpoch) showStatus('Download started · see File transfers');
    } else if (Number.isInteger(result.http_status) && result.http_status>=400) {
      showStatus('Website returned HTTP '+result.http_status);
    }
  } catch (err) {
    if (epoch === viewerEpoch) {
      addressDirty = true;
      showStatus(`Error: ${err.message}`);
    }
  } finally {
    navigating = false;
    $('go').disabled = false;
    $('url').readOnly = false;
  }
}
bind('new','tab_new'); bind('close','tab_close');
$('renameTab').addEventListener('click', () => {
  if (privacyActive || !currentPage || commandBusy || navigating || manualBusy) return;
  const label=prompt('Name active tab (empty clears name, maximum 60 characters)');
  if (label!==null && label.length<=60) execute('tab_rename',{label});
});
$('send').addEventListener('click', async () => {
  const text = $('typing').value;
  if (!text || commandBusy || navigating || manualBusy) return;
  const epoch = viewerEpoch;
  if (await execute('type', {text}) && epoch === viewerEpoch && $('typing').value === text) {
    $('typing').value = '';
  }
});
bind('enter','press', () => ({ key:'Enter' }));
bind('tab','press', () => ({ key:'Tab' }));
bind('bksp','press', () => ({ key:'Backspace' }));
bind('esc','press', () => ({ key:'Escape' }));
bind('up','scroll', () => ({ dy:-650 }));
bind('down','scroll', () => ({ dy:650 }));
$('viewport').addEventListener('click', () => execute('viewport',{mode:$('viewport').textContent === 'Desktop' ? 'compact':'desktop'}));
$('tabs').addEventListener('change', () => execute('tab_select',{index:Number($('tabs').value)}));
$('url').addEventListener('keydown', e => {
  if(e.key === 'Enter') { e.preventDefault(); $('go').click(); }
  if(e.key === 'Escape') { addressDirty = false; $('url').blur(); refresh(); }
});
$('typing').addEventListener('keydown', e => { if(e.key === 'Enter') $('send').click(); });
$('snapshot').addEventListener('click', () => {
  if (previewAllowed && !document.hidden && !wantLive) requestSnapshot();
  refresh();
});
function canPreview() {
  return previewAllowed && !!previewRevision && !document.hidden && (!privacyActive || manualOwned);
}
function stopPreview() {
  clearTimeout(previewTimer);
  liveConnected = false;
  snapshotPending = false;
  frameReady = false;
  $('screen').removeAttribute('src');
}
function previewLabel(message, live = false) {
  $('liveSwitch').textContent = wantLive ? 'Stop live' : 'Start live';
  $('liveState').textContent = message;
  $('livePill').textContent = live ? 'LIVE' : 'PREVIEW';
  $('livePill').classList.toggle('is-paused', !live);
}
function previewQuality() {
  const choice=$('previewQuality').value;
  return choice==='auto' ? adaptiveQuality : Number(choice);
}
function requestSnapshot() {
  if (!canPreview() || wantLive || snapshotPending) return;
  snapshotPending = true;
  frameReady = false;
  // Same-origin image; never introduce a blob URL or weaken CSP.
  snapshotStarted=performance.now();
  $('screen').src = '/api/screenshot?format=jpeg&refresh=' + Date.now() + '&quality=' + previewQuality() + '&revision=' + encodeURIComponent(previewRevision);
  previewTimer = setTimeout(() => {
    if (snapshotPending) {
      stopPreview();
      previewLabel('Preview timed out · retrying');
    }
  }, 18000);
}
function fallbackLive() {
  if (!liveConnected) return;
  stopPreview();
  wantLive = false;
  previewLabel('Live unavailable · JPEG preview');
  requestSnapshot();
}
function syncLive() {
  if (!canPreview()) {
    stopPreview();
    previewLabel('Preview paused');
    return;
  }
  if (wantLive) {
    if (liveConnected) return;
    stopPreview();
    liveConnected = true;
    previewLabel('Connecting live…');
    $('screen').src = `/api/live?fps=${Number($('liveFps').value)}&quality=${previewQuality()}&revision=${encodeURIComponent(previewRevision)}`;
    previewTimer = setTimeout(() => {
      if (!liveConnected || !canPreview()) return;
      if ($('screen').naturalWidth > 0) {
        frameReady = true;
        previewLabel('Live JPEG stream', true);
      } else fallbackLive();
    }, 8000);
  } else {
    if (liveConnected) stopPreview();
    requestSnapshot();
  }
}
$('liveSwitch').addEventListener('click', () => {
  wantLive = !wantLive;
  stopPreview();
  syncLive();
});
$('liveFps').addEventListener('change', () => {
  if (wantLive) { stopPreview(); syncLive(); }
});
$('previewQuality').addEventListener('change', () => { stopPreview(); syncLive(); });
$('screen').addEventListener('load', () => {
  if (!canPreview()) { stopPreview(); return; }
  if (!$('screen').naturalWidth) return;
  if (liveConnected) {
    clearTimeout(previewTimer);
    frameReady = true;
    previewLabel('Live JPEG stream', true);
  } else if (snapshotPending) {
    clearTimeout(previewTimer);
    snapshotPending = false;
    frameReady = true;
    snapshotMs=Math.round(performance.now()-snapshotStarted);
    if (snapshotMs>1800) { adaptiveQuality=45; fastFrames=0; }
    else if (snapshotMs<500) {
      if (++fastFrames>=3) {adaptiveQuality=adaptiveQuality===45?65:80;fastFrames=0;}
    } else {adaptiveQuality=65;fastFrames=0;}
    previewLabel('JPEG preview · '+snapshotMs+' ms');
  }
});
$('screen').addEventListener('error', () => {
  if (liveConnected) { fallbackLive(); return; }
  if (snapshotPending) {
    clearTimeout(previewTimer);
    snapshotPending = false;
    previewLabel('Preview unavailable · retrying');
  }
});

function fileRow(file) {
  const li = document.createElement('li');
  li.className = 'file-item';
  const head = document.createElement('div');
  head.className = 'file-head';
  const name = document.createElement('span');
  name.className = 'file-name';
  name.textContent = file.name;
  const meta = document.createElement('span');
  meta.className = 'file-meta';
  const size = Number(file.size) || 0;
  meta.textContent = (size < 1024 ? (size + ' B') : ((size / 1024).toFixed(1) + ' KiB')) + ' · ' + file.state;
  head.append(name, meta);
  li.appendChild(head);
  if (file.state === 'pending') {
    const progress=document.createElement('progress');
    progress.setAttribute('aria-label',file.direction==='download'?'Download in progress; total unknown':'Upload staged so far');
    // No invented percentage for browser downloads with unknown total.
    if (file.direction==='upload') {progress.max=16*1024*1024;progress.value=size;}
    li.appendChild(progress);
  }
  if (file.state === 'ready' && /^[0-9a-f]{32}$/.test(file.id)) {
    const actions = document.createElement('div');
    actions.className = 'file-actions';
    if (file.direction === 'download') {
      const link = document.createElement('a');
      link.href = '/api/files/' + file.id;
      link.textContent = '↓ Save to device';
      link.setAttribute('aria-label', 'Save ' + file.name + ' to this device');
      actions.appendChild(link);
    } else {
      const attach = document.createElement('button');
      attach.type = 'button';
      attach.textContent = 'Attach to page';
      attach.addEventListener('click', () => execute('attach_file', {file_id:file.id, selector:$('fileSelector').value}));
      actions.appendChild(attach);
      if (file.inspection_available === true && !privacyActive && !manualOwned) {
        for (const allow of [true, false]) {
          const button = document.createElement('button');
          button.type = 'button';
          button.textContent = allow ? 'Allow AI image preview once' : 'Revoke image preview';
          button.addEventListener('click', async () => {
            if (privacyActive || manualOwned || document.hidden) return;
            if (allow && !confirm('Allow the AI to receive one bounded image preview of this file within two minutes?')) return;
            const epoch = viewerEpoch;
            button.disabled = true;
            try {
              await api('/api/files/' + file.id + '/inspection', {
                method:'POST', headers:{'Content-Type':'application/json','X-STARS-BROWSER-UI':'1'},
                body:JSON.stringify({allow})
              });
              if (epoch === viewerEpoch) showStatus(allow ? 'Image preview approved once for 2 minutes' : 'Image preview approval revoked');
            } catch (err) {
              if (epoch === viewerEpoch) showStatus('File inspection: ' + err.message);
            } finally { button.disabled = false; }
          });
          actions.appendChild(button);
        }
      }
    }
    const remove = document.createElement('button');
    remove.type = 'button';
    remove.textContent = 'Remove';
    remove.addEventListener('click', async () => {
      try { await api('/api/files/' + file.id, {method:'DELETE',headers:{'X-STARS-BROWSER-UI':'1'}}); await listFiles(); }
      catch (err) { showStatus('File error: ' + err.message); }
    });
    actions.appendChild(remove);
    li.appendChild(actions);
  }
  return li;
}
async function listFiles() {
  if (filesBusy || document.hidden || (privacyActive && !manualOwned)) return;
  filesBusy=true;
  const epoch = viewerEpoch;
  try {
    const files = await (await api('/api/files')).json();
    if (epoch !== viewerEpoch || (privacyActive && !manualOwned) ||
        document.documentElement.dataset.connection !== 'online') return;
    $('files').replaceChildren(...files.map(fileRow));
    $('filesCount').textContent = String(files.length);
    pendingTransfers=files.some(f=>f.state==='pending');
    const staged=files.reduce((sum,f)=>sum+Math.max(0,Number(f.size)||0),0);
    $('transferCapacity').textContent=(staged/1048576).toFixed(2)+' / 64 MiB recorded · '+files.length+' / 12 slots'+
      (pendingTransfers?' · pending download totals may be unknown':'');
    if (!files.length) {
      const li = document.createElement('li');
      li.className = 'empty-files';
      li.textContent = 'No transfers yet. Downloads you make in the remote browser appear here.';
      $('files').appendChild(li);
    }
  } catch (err) { if (epoch===viewerEpoch) showStatus(`File error: ${err.message}`); }
  finally {filesBusy=false;}
}
$('refreshFiles').addEventListener('click', listFiles);
$('stageFile').addEventListener('click', async () => {
  const file = $('uploadFile').files[0];
  if (!file) { showStatus('Choose a file first'); return; }
  if (file.size > 16 * 1024 * 1024) { showStatus('File must be 16 MiB or smaller'); return; }
  const form = new FormData(); form.append('file', file, file.name);
  try {
    await api('/api/files/upload', {method:'POST',headers:{'X-STARS-BROWSER-UI':'1'},body:form});
    $('uploadFile').value = '';
    await listFiles();
    showStatus('Upload staged; choose Attach to page to fill the site file input');
  } catch (err) { showStatus(`Upload error: ${err.message}`); }
});

function remotePoint(event) {
  if (!canPreview() || !frameReady || navigating || commandBusy || manualBusy) return null;
  const image = $('screen');
  // Never apply a click using dimensions from a different responsive viewport.
  if (image.naturalWidth !== viewport.width || image.naturalHeight !== viewport.height) return null;
  const r = $('screen').getBoundingClientRect();
  if (!r.width || !r.height) return null;
  const scale = Math.min(r.width / viewport.width, r.height / viewport.height);
  const w = viewport.width * scale, h = viewport.height * scale;
  const x = (event.clientX - r.left - (r.width - w)/2) / scale;
  const y = (event.clientY - r.top - (r.height - h)/2) / scale;
  if (x < 0 || y < 0 || x >= viewport.width || y >= viewport.height) return null;
  return {x, y};
}
$('screen').addEventListener('click', event => {
  if (manualOwned) return;
  const point = remotePoint(event);
  if (point) execute('click', point);
});
$('screen').addEventListener('pointerdown', event => {
  if (!manualOwned || !event.isPrimary) return;
  const point = remotePoint(event);
  if (!point) return;
  event.preventDefault();
  $('screen').setPointerCapture(event.pointerId);
  gesture = {id:event.pointerId, x:event.clientX, y:event.clientY, point};
});
$('screen').addEventListener('pointerup', event => {
  if (!gesture || gesture.id !== event.pointerId) return;
  const g = gesture; gesture = null;
  if (!manualOwned) return;
  const dy = g.y - event.clientY, dx = g.x - event.clientX;
  if (Math.abs(dy) > 12 && Math.abs(dy) > Math.abs(dx)) {
    const scale = Math.min($('screen').clientWidth / viewport.width, $('screen').clientHeight / viewport.height);
    const amount = Math.max(-1600, Math.min(1600, Math.round(dy / scale)));
    if (!scrollBusy) {
      scrollBusy = true;
      execute('scroll', {...g.point,dy:amount}).finally(() => { scrollBusy = false; });
    }
  } else if (Math.abs(dx) < 12 && Math.abs(dy) < 12) execute('click', g.point);
});
$('screen').addEventListener('pointercancel', () => { gesture = null; });
$('screen').addEventListener('wheel', event => {
  if (!manualOwned) return;
  const point = remotePoint(event);
  if (!point) return;
  event.preventDefault();
  const dy = Math.max(-1600, Math.min(1600, Math.round(event.deltaY)));
  if (!scrollBusy) {
    scrollBusy = true;
    execute('scroll', {...point,dy}).finally(() => { scrollBusy = false; });
  }
}, {passive:false});
async function manualAction(action) {
  return (await api('/api/manual', {method:'POST',headers:{'Content-Type':'application/json','X-STARS-BROWSER-UI':'1'},body:JSON.stringify({action})})).json();
}
function finishManualUI() {
  manualOwned = false;
  if (privacyActive) {
    previewAllowed = false;
    stopPreview();
  }
  clearInterval(manualTimer);
  gesture = null;
  delete document.documentElement.dataset.manual;
  delete document.documentElement.dataset.keyboard;
  $('manualToolbar').hidden = true;
  $('typing').value = ''; $('typing').type = 'text'; $('typing').blur();
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
}
async function takeControl(secure) {
  if (manualBusy || (manualOwned && !secure)) return;
  manualBusy = true;
  // Must request native fullscreen while this trusted click is active.
  if (document.documentElement.requestFullscreen && !document.fullscreenElement) document.documentElement.requestFullscreen().catch(() => {});
  try {
    const state = await manualAction(secure ? 'secure_take' : 'take');
    viewerEpoch += 1;
    stopPreview();
    if (!state.manual_owned) throw new Error('Manual lease not granted');
    manualOwned = true;
    privacyActive = state.privacy_active === true;
    secureActive = state.secure_active === true;
    $('manualLabel').textContent = secureActive ? 'AI paused · private sign-in' : 'AI paused · human control';
    $('releaseControl').textContent = secureActive ? 'End private sign-in' : 'Return to AI';
    $('secureStart').hidden = secureActive;
    $('typing').type = secureActive ? 'password' : 'text';
    clearInterval(manualTimer);
    previewAllowed = true;
    syncLive();
    document.documentElement.dataset.manual = 'active';
    $('manualToolbar').hidden = false;
    manualTimer = setInterval(async () => {
      if (document.hidden || !manualOwned) return;
      try { await manualAction('renew'); }
      catch (err) { finishManualUI(); showStatus(err.message); }
    }, 25000);
    await refresh();
  } catch (err) { finishManualUI(); showStatus(err.message); }
  finally { manualBusy = false; }
}
$('takeControl').addEventListener('click', () => takeControl(false));
$('secureControl').addEventListener('click', () => takeControl(true));
$('secureStart').addEventListener('click', () => takeControl(true));
$('releaseControl').addEventListener('click', async () => {
  if (manualBusy) return;
  manualBusy = true;
  try {
    if (secureActive && !confirm('End private sign-in? All remote tabs and temporary transfers will be cleared. Save wanted files first. Website cookies remain in the shared profile and AI can access them after you resume.')) return;
    if (!secureActive && !confirm('Return this same page to AI? Only continue if the website permits AI access and no sensitive input or private files are exposed. For sign-in, use Private sign-in instead.')) return;
    await manualAction(secureActive ? 'secure_release' : 'release');
    viewerEpoch += 1;
    previewAllowed = false;
    clearViewerContent();
    stopPreview();
    privacyActive = false; secureActive = false; finishManualUI(); await refresh();
  }
  catch(err) { showStatus(err.message); }
  finally { manualBusy = false; }
});
$('manualKeyboard').addEventListener('click', () => {
  const root = document.documentElement;
  if (root.dataset.keyboard === 'open') { delete root.dataset.keyboard; $('typing').blur(); }
  else { root.dataset.keyboard = 'open'; $('typing').focus({preventScroll:true}); }
});
$('manualCompact').addEventListener('click', () => execute('viewport', {mode:$('viewport').textContent === 'Desktop' ? 'compact':'desktop'}));
$('pageText').addEventListener('click', async () => {
  const epoch = viewerEpoch;
  try {
    const content = await (await api('/api/snapshot')).text();
    if (epoch !== viewerEpoch || !canPreview()) return;
    $('screenText').textContent = content;
    $('textDialog').showModal();
  }
  catch (err) { showStatus(`Error: ${err.message}`); }
});
$('closeText').addEventListener('click', () => $('textDialog').close());
async function grant(seconds) {
  try {
    await api('/api/grant', {method:'POST', headers:{'Content-Type':'application/json','X-STARS-BROWSER-UI':'1'},body:JSON.stringify({seconds})});
    await refresh();
  } catch(err) { showStatus(`Grant error: ${err.message}`); }
}
$('grant').addEventListener('click', () => grant(Number($('grantLength').value)));
$('revoke').addEventListener('click', () => grant(0));
$('resumeUnattended').addEventListener('click', () => {
  if (confirm('Resume unattended access for the separately authenticated AI browser connection until revoked?')) grant(-1);
});
async function refreshDiagnostics() {
  if (document.hidden || (privacyActive && !manualOwned)) return;
  const epoch = viewerEpoch;
  try {
    const d = await (await api('/api/diagnostics')).json();
    if (epoch !== viewerEpoch || (privacyActive && !manualOwned) ||
        document.documentElement.dataset.connection !== 'online') return;
    const usage = (used, limit, scale, unit) => Number.isFinite(used) && Number.isFinite(limit)
      ? (used/scale).toFixed(0) + '/' + (limit/scale).toFixed(0) + ' ' + unit : 'Unavailable';
    const mcp = d.last_authenticated_mcp_seconds === null ? 'not observed since start' : d.last_authenticated_mcp_seconds + 's ago';
    $('diagnosticsText').textContent = [
      'Version ' + (d.version || 'unknown'),
      d.browser_ready ? 'Browser ready' : 'Browser unavailable', d.render_mode,
      'Memory ' + usage(d.memory_current,d.memory_max,1048576,'MiB'),
      'Tasks ' + usage(d.pids_current,d.pids_max,1,'tasks'),
      (d.memory_warning || d.pids_warning) ? 'Resource warning' : 'Resource use within warning threshold',
      'Viewer status latency ' + (statusLatencyMs ?? 'unknown') + ' ms',
      'Preview load ' + (snapshotMs ?? 'unknown') + ' ms',
      'Last navigation ' + (d.operation_metrics?.navigate?.last_ms ?? 'unknown') + ' ms',
      'Recoveries ' + (d.operation_metrics?.recovery?.count ?? 'unknown'),
      'Memory trend ' + (d.memory_trend?.growth_warning ? 'sustained growth; investigate' : (d.memory_trend?.samples ?? 0)+' samples'),
      'Last authenticated MCP activity: ' + mcp, 'Tunnel connection itself not measured'
    ].join(' · ');
  } catch (_) { $('diagnosticsText').textContent = 'Diagnostics unavailable'; }
}
async function refreshBookmarks() {
  if (privacyActive || document.hidden) return;
  const epoch = viewerEpoch;
  try {
    const rows = await (await api('/api/bookmarks')).json();
    if (epoch !== viewerEpoch || privacyActive ||
        document.documentElement.dataset.connection !== 'online') return;
    $('bookmarksList').replaceChildren(...rows.map(item => {
      const li = document.createElement('li');
      const open = document.createElement('button');
      open.type = 'button'; open.textContent = item.title;
      open.addEventListener('click', () => navigateAddress(item.url));
      const remove = document.createElement('button');
      remove.type = 'button'; remove.textContent = 'Remove';
      remove.addEventListener('click', () => changeBookmark({action:'remove',url:item.url}));
      li.append(open,remove);
      return li;
    }));
  } catch (_) { showStatus('Bookmarks unavailable'); }
}
async function changeBookmark(cmd) {
  if (privacyActive) return;
  try {
    await api('/api/bookmarks',{method:'POST',headers:{'Content-Type':'application/json','X-STARS-BROWSER-UI':'1'},body:JSON.stringify(cmd)});
    await refreshBookmarks();
  } catch (err) { showStatus('Bookmark error: ' + err.message); }
}
$('saveBookmark').addEventListener('click', () => {
  if (!currentPage || privacyActive) return;
  if (confirm('Save this public page as a shared bookmark (without query or fragment)?')) {
    changeBookmark({action:'save',url:currentPage.url,title:currentPage.title.slice(0,100)});
  }
});
$('bookmarksPanel').addEventListener('toggle', () => { if ($('bookmarksPanel').open) refreshBookmarks(); });
async function refreshCheckpoints() {
  if (privacyActive || document.hidden || document.documentElement.dataset.connection!=='online') return;
  const epoch=viewerEpoch;
  try {
    const rows=await (await api('/api/checkpoints')).json();
    if (epoch!==viewerEpoch || privacyActive || document.documentElement.dataset.connection!=='online') return;
    $('checkpointsList').replaceChildren(...rows.map(row=>{
      const li=document.createElement('li'), label=document.createElement('strong');
      label.textContent=row.name;li.append(label);
      for(const url of row.urls) {
        const button=document.createElement('button');
        button.type='button';button.textContent=url;
        button.addEventListener('click',()=>{if(!privacyActive && confirm('Open this saved page in the current tab?')) navigateAddress(url);});
        li.append(button);
      }
      const remove=document.createElement('button');remove.type='button';remove.textContent='Remove';
      remove.addEventListener('click',()=>changeCheckpoint({action:'remove',ident:row.id}));
      li.append(remove);return li;
    }));
  } catch (_) { showStatus('Checkpoints unavailable'); }
}
async function changeCheckpoint(cmd) {
  if(privacyActive || document.documentElement.dataset.connection!=='online')return;
  const epoch=viewerEpoch;
  try{
    await api('/api/checkpoints',{method:'POST',headers:{'Content-Type':'application/json','X-STARS-BROWSER-UI':'1'},body:JSON.stringify(cmd)});
    if(epoch===viewerEpoch) await refreshCheckpoints();
  }catch(err){if(epoch===viewerEpoch)showStatus('Checkpoint error: '+err.message);}
}
$('saveCheckpoint').addEventListener('click',()=>{
  if(privacyActive || commandBusy || navigating || manualBusy || document.documentElement.dataset.connection!=='online')return;
  const urls=[];
  for(const raw of checkpointTabs.slice(0,5)){
    try{
      const u=new URL(raw);
      if(!['http:','https:'].includes(u.protocol)||u.username||u.password)continue;
      u.search='';u.hash='';
      if(!urls.includes(u.href))urls.push(u.href);
    }catch(_){}
  }
  if(!urls.length){showStatus('No public HTTP(S) pages to save');return;}
  const name=prompt('Checkpoint name (1–60 characters)');
  if(name===null||!name.trim()||name.length>60)return;
  if(confirm('Save these exact shared addresses? Paths may contain private data.\n\n'+urls.join('\n')))changeCheckpoint({action:'save',name,urls});
});
$('checkpointsPanel').addEventListener('toggle',()=>{if($('checkpointsPanel').open)refreshCheckpoints();});
$('diagnosticsPanel').addEventListener('toggle', () => { if ($('diagnosticsPanel').open) refreshDiagnostics(); });
$('refreshDiagnostics').addEventListener('click', refreshDiagnostics);
function openPanel(id) {
  const panel = $(id);
  panel.open = true;
  panel.scrollIntoView({ behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'start' });
}
$('jumpFiles').addEventListener('click', () => { openPanel('filesPanel'); listFiles(); });
$('jumpGrant').addEventListener('click', () => openPanel('accessPanel'));
$('filesPanel').addEventListener('toggle', () => { if ($('filesPanel').open) listFiles(); });
// Keep expanded transfers fresh without hammering the server when the phone is hidden.
setInterval(() => { if (!document.hidden && $('filesPanel').open && pendingTransfers) listFiles(); }, 3000);
setInterval(() => { if (!document.hidden && $('filesPanel').open && !pendingTransfers) listFiles(); }, 15000);
// Only refresh when the phone is looking at the browser. No permanent rapid screenshot stream.
document.addEventListener('visibilitychange', () => {
  viewerEpoch += 1;
  previewAllowed = false;
  stopPreview();
  if(!document.hidden) refresh();
});
window.addEventListener('pagehide', () => {
  // Disconnect or lease expiry must never resume AI; explicit release is required.
  viewerEpoch += 1;
  previewAllowed = false;
  clearViewerContent();
  stopPreview();
});
pollTimer = setInterval(refresh, 7000);
previewLabel('Waiting for browser status');
refresh();
listFiles();
