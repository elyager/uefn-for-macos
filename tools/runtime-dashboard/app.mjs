const $ = id => document.getElementById(id);
const escape = value => String(value ?? '').replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
const number = value => new Intl.NumberFormat().format(value);
const date = (value, options = {}) => value ? new Date(value).toLocaleString(undefined, {month:'short', day:'numeric', hour:'2-digit', minute:'2-digit', ...options}) : 'Time not recorded';
const clock = value => value ? new Date(value).toLocaleTimeString(undefined, {hour12:false, hour:'2-digit', minute:'2-digit', second:'2-digit'}) : 'Not recorded';
const duration = seconds => {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds)) return '—';
  if (seconds < 1) return '<1s';
  if (seconds < 60) return `${Math.floor(seconds)}s`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ${Math.floor(seconds % 60)}s`;
  return `${Math.floor(seconds / 3600)}h ${Math.floor(seconds % 3600 / 60)}m`;
};
const profileName = value => ({'apple-silicon':'Apple Silicon', 'metalsharp-arm64':'MetalSharp · ARM64', 'metalsharp-rosetta':'MetalSharp · Rosetta', 'rosetta':'Rosetta'}[value] || 'Unknown runtime');
const statusName = run => ({running:'Running', exited:'Exited · 0', failed:`Exit · ${run.exit_code}`, stopped:`Stopped · ${run.stopped_for}`, unfinished:'Unfinished'}[run.status] || 'Unknown');
const badge = (label, kind = 'neutral') => `<span class="badge ${escape(kind)}">${escape(label)}</span>`;
const empty = (message, icon = '◇') => `<div class="empty-state"><span class="empty-icon" aria-hidden="true">${icon}</span>${escape(message)}</div>`;
const state = {snapshot:null, detail:null, runId:null, decisionId:null, filter:'all', live:true, loading:false, generation:0};

$('timezone-note').textContent = `Times in ${Intl.DateTimeFormat().resolvedOptions().timeZone}`;

async function getJSON(path) {
  const response = await fetch(path, {cache:'no-store'});
  if (!response.ok) throw new Error(`Could not read telemetry (${response.status}).`);
  return response.json();
}

function setNotice(message = '') {
  $('notice').textContent = message;
  $('notice').hidden = !message;
}

function setConnection(ok) {
  $('connection-dot').classList.toggle('offline', !ok);
  $('connection-label').textContent = ok ? 'Local server connected' : 'Connection interrupted';
}

async function refresh() {
  if (state.loading) return;
  state.loading = true;
  $('refresh').disabled = true;
  try {
    const snapshot = await getJSON('/api/snapshot');
    state.snapshot = snapshot;
    setConnection(true);
    setNotice(snapshot.process_issue || '');
    if (!snapshot.runs.some(run => run.id === state.runId)) {
      state.runId = snapshot.runs[0]?.id || null;
      state.detail = null;
      state.decisionId = null;
    }
    renderSnapshot();
    if (state.runId) await loadRun(state.runId);
    else renderNoRuns();
  } catch (error) {
    setConnection(false);
    setNotice(`${error.message} Keep the local dashboard server running. Displayed data may be stale.`);
    $('last-sync').textContent = 'Telemetry unavailable';
  } finally {
    state.loading = false;
    $('refresh').disabled = false;
  }
}

async function loadRun(id) {
  const generation = ++state.generation;
  try {
    const detail = await getJSON(`/api/run?id=${encodeURIComponent(id)}`);
    if (generation !== state.generation || id !== state.runId) return;
    state.detail = detail;
    renderDecisions();
    renderLogs();
    renderFlow();
  } catch (error) {
    if (generation !== state.generation) return;
    state.detail = null;
    $('timeline').innerHTML = empty('This run is no longer available. Refresh to update the run list.');
    $('inspector').innerHTML = empty('Decision evidence could not be read.');
    $('log-output').innerHTML = empty('Log evidence could not be read.');
    $('log-summary').textContent = '';
    $('log-note').textContent = '';
    setNotice(error.message);
  }
}

function renderSnapshot() {
  const snapshot = state.snapshot;
  const active = snapshot.processes;
  const runs = snapshot.runs;
  const total = runs.reduce((sum, run) => sum + run.decisions, 0);
  const recorded = runs.reduce((sum, run) => sum + run.recorded_decisions, 0);
  $('editor-status').textContent = snapshot.process_issue ? 'Unknown' : active.length ? 'Active' : 'Idle';
  $('editor-status').classList.toggle('active', active.length > 0);
  $('editor-note').textContent = snapshot.process_issue ? 'Process inspection unavailable' : active.length ? `Editor PID ${active.map(p => p.pid).join(', ')}` : 'No editor process detected';
  $('run-count').textContent = number(runs.length);
  $('run-note').textContent = `${runs.filter(run => run.exit_code !== null).length} with a recorded exit code`;
  $('decision-count').textContent = number(total);
  $('decision-note').textContent = `${recorded} recorded · ${total - recorded} reconstructed`;
  $('nav-decision-count').textContent = number(total);
  $('latest-duration').textContent = duration(runs[0]?.duration_seconds);
  $('latest-note').textContent = runs[0] ? `${profileName(runs[0].profile)} · ${statusName(runs[0])}` : 'No launches found yet';
  $('host-label').textContent = `${snapshot.host.system} ${snapshot.host.version} · ${snapshot.host.architecture}`;
  $('last-sync').textContent = `Synced ${clock(snapshot.generated_at)}`;
  $('export').disabled = false;
  const currentOptions = [...$('run-select').options].map(option => option.value).join(',');
  if (currentOptions !== runs.map(run => run.id).join(',')) {
    $('run-select').innerHTML = runs.length ? runs.map(run => `<option value="${escape(run.id)}">${escape(date(run.started_at))} · ${escape(profileName(run.profile))}</option>`).join('') : '<option value="">No runs available</option>';
  }
  $('run-select').value = state.runId || '';
  $('run-select').disabled = !runs.length;
  $('history-coverage').textContent = snapshot.coverage;
  renderSelectedRun();
  renderHistory();
  renderResources();
}

function renderSelectedRun() {
  const run = state.snapshot?.runs.find(run => run.id === state.runId);
  $('selected-run-status').className = `badge ${run?.status || 'neutral'}`;
  $('selected-run-status').textContent = run ? statusName(run) : 'No run selected';
  $('selected-run-date').textContent = run?.started_at ? date(run.started_at, {hour12:false}) : '';
}

function filteredDecisions() {
  return (state.detail?.decisions || []).filter(item => state.filter === 'all' || (state.filter === 'recorded') === item.recorded);
}

function renderDecisions() {
  const items = filteredDecisions();
  const all = state.detail?.decisions || [];
  if (!items.some(item => item.id === state.decisionId)) state.decisionId = items[0]?.id || null;
  $('decision-visible-count').textContent = `${items.length} of ${all.length}`;
  $('timeline').innerHTML = items.length ? items.map(item => {
    const index = all.findIndex(candidate => candidate.id === item.id);
    return `<button class="decision-row ${item.id === state.decisionId ? 'selected' : ''}" data-decision="${escape(item.id)}" aria-pressed="${item.id === state.decisionId}"><span class="decision-number">${String(index + 1).padStart(2,'0')}</span><span><span class="decision-title">${escape(item.title)}</span><span class="decision-result"><span aria-hidden="true">↳</span><b>${escape(item.selected)}</b></span><span class="decision-meta">${badge(item.recorded ? 'Recorded' : 'Reconstructed', item.recorded ? 'recorded' : 'reconstructed')}<span class="subtle">${escape(item.stage)}</span></span></span><span class="decision-time">${escape(clock(item.timestamp))}<small>${item.elapsed_ms !== null ? `+${(item.elapsed_ms / 1000).toFixed(2)}s from receipt start` : 'Choice time unavailable'}</small></span></button>`;
  }).join('') : empty(all.length ? 'No decisions match this filter.' : 'This run has no recorded decisions or recoverable settings. New launches will write decision receipts.');
  const recorded = all.filter(item => item.recorded).length;
  $('timeline-footer').textContent = `${recorded} recorded · ${all.length - recorded} reconstructed · Select a row to inspect.`;
  renderInspector();
}

function renderInspector() {
  const all = state.detail?.decisions || [];
  const index = all.findIndex(item => item.id === state.decisionId);
  const item = all[index];
  $('decision-index').textContent = item ? `${String(index + 1).padStart(2,'0')} / ${String(all.length).padStart(2,'0')}` : '—';
  if (!item) {
    $('inspector').innerHTML = empty('Select an available decision to inspect its alternatives.');
    return;
  }
  $('inspector').innerHTML = `<div class="inspector-content"><div class="inspector-stage">${escape(item.stage)}</div><h3>${escape(item.title)}</h3>${badge(item.recorded ? 'Recorded setting' : 'Reconstructed setting', item.recorded ? 'recorded' : 'reconstructed')}<div class="selected-choice"><strong>${escape(item.selected)}</strong><span>✓ SELECTED</span></div><div class="field-label">WHY THIS CHOICE</div><p class="reason">${escape(item.reason)}</p><div class="field-label">${item.recorded ? 'DECLARED OPTIONS' : 'KNOWN LAUNCHER OPTIONS'} · ${item.options.length}</div><div class="option-list">${item.options.map(option => `<div class="option-row ${option === item.selected ? 'chosen' : ''}"><span>${escape(option)}</span><span>${option === item.selected ? '✓ Chosen' : 'Alternative'}</span></div>`).join('')}</div><div class="time-metadata"><div><span>APPLIED / RECORDED AT</span>${escape(clock(item.timestamp))}</div><div><span>ELAPSED FROM RECEIPT START</span>${item.elapsed_ms !== null ? `${(item.elapsed_ms / 1000).toFixed(3)}s` : 'Unavailable'}</div></div><div class="evidence-field">EVIDENCE<code>${escape(item.source)}</code></div></div>`;
}

function renderHistory() {
  const filter = $('profile-filter').value;
  const runs = (state.snapshot?.runs || []).filter(run => filter === 'all' || (filter === 'rosetta' ? run.profile.includes('rosetta') : ['apple-silicon','metalsharp-arm64'].includes(run.profile)));
  $('history-body').innerHTML = runs.length ? runs.map(run => `<tr class="${run.id === state.runId ? 'selected-history' : ''}"><td><button class="run-name" data-run="${escape(run.id)}">${escape(run.name)}</button><span class="run-date">${escape(date(run.started_at))}</span></td><td>${escape(profileName(run.profile))}</td><td class="mono">${escape(duration(run.duration_seconds))}</td><td>${badge(statusName(run), run.status)}</td></tr>`).join('') : '<tr><td colspan="4"><div class="empty-state">No runs match this runtime.</div></td></tr>';
  const complete = runs.filter(run => run.duration_seconds !== null).slice(0, 8).reverse();
  if (!complete.length) {
    $('duration-chart').innerHTML = empty('Run durations appear when start and finish times are recorded.', '◷');
    return;
  }
  const max = Math.max(1, ...complete.map(run => run.duration_seconds));
  const width = 600, height = 126, chartHeight = 76, gap = 16;
  const column = (width - 52) / complete.length;
  $('duration-chart').innerHTML = `<svg viewBox="0 0 ${width} ${height}" role="img" aria-label="Completed run durations; maximum ${escape(duration(max))}"><line class="chart-grid" x1="35" x2="600" y1="10" y2="10"/><line class="chart-grid" x1="35" x2="600" y1="48" y2="48"/><line class="chart-grid" x1="35" x2="600" y1="86" y2="86"/><text class="chart-axis" x="0" y="13">${escape(duration(max))}</text><text class="chart-axis" x="8" y="89">0</text>${complete.map((run, index) => {
    const barHeight = Math.max(1, run.duration_seconds / max * chartHeight), x = 43 + index * column;
    return `<rect class="chart-bar ${run.id === state.runId ? 'selected' : ''}" x="${x}" y="${86 - barHeight}" width="${Math.max(5, column - gap)}" height="${barHeight}" rx="3"><title>${escape(run.name)} · ${escape(duration(run.duration_seconds))}</title></rect><text class="chart-axis" x="${x + (column - gap) / 2}" y="106" text-anchor="middle">${escape(run.started_at ? new Date(run.started_at).toLocaleDateString(undefined, {month:'short',day:'numeric'}) : 'Unknown')}</text>`;
  }).join('')}</svg>`;
}

function renderResources() {
  const snapshot = state.snapshot;
  const active = snapshot.processes.length > 0;
  const latest = snapshot.samples.at(-1);
  $('cpu-value').innerHTML = `${active && latest.cpu_percent !== null ? escape(latest.cpu_percent.toFixed(1)) : '—'}<small>%</small>`;
  $('memory-value').innerHTML = `${active && latest.memory_gib !== null ? escape(latest.memory_gib.toFixed(2)) : '—'}<small>GiB</small>`;
  $('resource-state').textContent = active ? `${snapshot.processes.length} editor process${snapshot.processes.length === 1 ? '' : 'es'}` : snapshot.process_issue ? 'Unavailable' : 'No active editor';
  $('resource-state').className = `badge ${active ? 'running' : 'neutral'}`;
  $('disk-value').textContent = `${number(snapshot.host.disk_free_gib)} GiB`;
  $('disk-status').textContent = snapshot.host.disk_free_gib < 6 ? 'Below native launch threshold' : 'Above 6 GiB native threshold';
  $('disk-status').className = `badge ${snapshot.host.disk_free_gib < 6 ? 'failed' : 'neutral'}`;
  const samples = snapshot.samples;
  const valid = samples.filter(sample => sample.memory_gib !== null);
  $('sample-start').textContent = samples.length ? `${clock(samples[0].timestamp)} · server session` : 'Server-session samples';
  if (valid.length < 2) {
    $('resource-chart').innerHTML = empty(active ? 'Collecting live memory samples…' : 'No editor detected. Memory samples appear during a launch.', '⌁');
    return;
  }
  const max = Math.max(.1, ...valid.map(sample => sample.memory_gib)) * 1.15;
  const start = new Date(samples[0].timestamp).getTime();
  const span = Math.max(1, new Date(samples.at(-1).timestamp).getTime() - start);
  const points = samples.map(sample => sample.memory_gib === null ? null : [10 + (new Date(sample.timestamp).getTime() - start) / span * 430, 95 - sample.memory_gib / max * 82]);
  let path = '', connected = false;
  for (const point of points) {
    if (!point) { connected = false; continue; }
    path += `${connected ? 'L' : 'M'}${point[0].toFixed(1)},${point[1].toFixed(1)} `;
    connected = true;
  }
  $('resource-chart').innerHTML = `<svg viewBox="0 0 450 108" role="img" aria-label="Editor resident memory, up to ${max.toFixed(1)} GiB"><line class="chart-grid" x1="0" x2="450" y1="15" y2="15"/><line class="chart-grid" x1="0" x2="450" y1="55" y2="55"/><line class="chart-grid" x1="0" x2="450" y1="95" y2="95"/><path class="chart-line" d="${path}"/><text class="chart-axis" x="400" y="11">${max.toFixed(1)} GiB</text></svg>`;
}

function renderFlow() {
  const run = state.snapshot?.runs.find(run => run.id === state.runId);
  const profile = run?.profile || '';
  const known = ['apple-silicon','metalsharp-arm64','metalsharp-rosetta','rosetta'].includes(profile);
  const rosetta = profile.includes('rosetta');
  const madeira = profile === 'apple-silicon';
  const graphics = rosetta ? 'D3DMetal' : madeira ? 'Madeira' : known ? 'Mullion' : 'graphics bridge';
  const steps = [
    ['Launcher', 'Configuration & checks', 'Selects the install, checks the prepared runtime, and applies launch flags. Decision receipts record settings as they are applied.'],
    ['Wine + translation', known ? rosetta ? 'x86_64 host · Rosetta 2' : 'ARM64 host · FEX' : 'Runtime not identified', 'Wine provides the Windows environment. CPU translation runs the Windows x64 editor. The runtime shown here follows the selected launch record.'],
    [`D3D12 → ${graphics}`, 'Graphics translation', `The editor uses D3D12. ${graphics} bridges graphics to Metal. A configured route is separate from a verified, usable viewport.`],
    ['UEFN editor', 'Edit · save · reopen', 'A usable editor must open a project, accept an edit, save it, and preserve the edit after reopening. Process exits and startup logs do not verify this.'],
  ];
  $('flow-profile').textContent = run ? `${profileName(profile)} · configured route` : 'No run selected';
  $('flow').innerHTML = steps.map(([name, subtitle, description], index) => `<details class="flow-step"><summary><span class="step-number">0${index + 1}</span><strong>${escape(name)}</strong><small>${escape(subtitle)}</small></summary><p>${escape(description)}</p></details>`).join('');
  $('verification-note').textContent = state.detail?.verification_note || 'Launch records describe configuration and process outcomes. Editing, saving, and reopening require separate verification.';
}

function renderLogs() {
  const detail = state.detail;
  if (!detail) return;
  const level = $('log-level').value, query = $('log-search').value.trim().toLowerCase();
  const matches = detail.logs.filter(line => (level === 'all' || line.level === level) && (!query || `${line.message} ${line.source}`.toLowerCase().includes(query)));
  const output = $('log-output');
  const atBottom = output.scrollHeight - output.scrollTop - output.clientHeight < 40;
  const scroll = output.scrollTop;
  output.innerHTML = matches.length ? matches.map(line => `<div class="log-line ${escape(line.level)}"><time title="${escape(line.timestamp || 'Timestamp not present in source')}">${line.timestamp ? escape(clock(line.timestamp)) : '—'}</time><span class="log-level">${escape(line.level)}</span><span class="log-message"><span class="log-source">${escape(line.source)}</span>${escape(line.message)}</span></div>`).join('') : empty(detail.logs.length ? 'No log lines match these filters.' : 'No log output is available for this run.');
  output.scrollTop = atBottom ? output.scrollHeight : scroll;
  const counts = detail.log_counts;
  $('log-summary').innerHTML = `<span class="errors">${number(counts.error)} errors</span><span class="warnings">${number(counts.warning)} warnings</span><span>${number(counts.info)} info</span><span>·</span><b>${matches.length} matching viewer lines</b>${detail.signals.map(signal => badge(signal)).join('')}`;
  $('log-note').textContent = detail.log_note;
}

function renderNoRuns() {
  $('timeline').innerHTML = empty('No launch records found. Start UEFN with a project launcher, then refresh this dashboard.');
  $('inspector').innerHTML = empty('Decision details will appear after a launch.');
  $('timeline-footer').textContent = 'Watching the checkout and standard launcher data folders.';
  $('decision-visible-count').textContent = '0 decisions';
  $('log-output').innerHTML = empty('Logs will appear after the first launch.');
  $('log-summary').textContent = '';
  $('log-note').textContent = 'No logs loaded.';
  renderFlow();
}

async function selectRun(id) {
  if (!state.snapshot?.runs.some(run => run.id === id)) return;
  state.runId = id;
  state.decisionId = null;
  state.detail = null;
  $('run-select').value = id;
  $('timeline').innerHTML = empty('Reading this run’s decision evidence…');
  $('inspector').innerHTML = empty('Reading decision details…');
  $('log-output').innerHTML = empty('Reading this run’s logs…');
  $('log-summary').textContent = '';
  $('log-note').textContent = '';
  renderSelectedRun();
  renderHistory();
  renderFlow();
  await loadRun(id);
}

$('refresh').addEventListener('click', refresh);
$('auto-refresh').addEventListener('click', () => {
  state.live = !state.live;
  $('auto-refresh').setAttribute('aria-pressed', String(state.live));
  $('auto-label').textContent = state.live ? 'Live updates' : 'Updates paused';
  $('auto-refresh').querySelector('.dot').classList.toggle('muted', !state.live);
  if (state.live) refresh();
});
$('run-select').addEventListener('change', event => selectRun(event.target.value));
$('profile-filter').addEventListener('change', renderHistory);
$('history-body').addEventListener('click', event => {
  const button = event.target.closest('[data-run]');
  if (button) { selectRun(button.dataset.run); $('decisions').scrollIntoView({behavior:'smooth',block:'start'}); }
});
$('timeline').addEventListener('click', event => {
  const row = event.target.closest('[data-decision]');
  if (!row) return;
  state.decisionId = row.dataset.decision;
  // Keep keyboard focus in the selected row across the render.
  const focused = document.activeElement === row;
  renderDecisions();
  if (focused) $('timeline').querySelector(`[data-decision="${CSS.escape(state.decisionId)}"]`)?.focus({preventScroll:true});
});
$('decision-filters').addEventListener('click', event => {
  const button = event.target.closest('[data-filter]');
  if (!button) return;
  state.filter = button.dataset.filter;
  for (const candidate of $('decision-filters').querySelectorAll('button')) {
    candidate.classList.toggle('active', candidate === button);
    candidate.setAttribute('aria-pressed', String(candidate === button));
  }
  renderDecisions();
});
$('log-search').addEventListener('input', renderLogs);
$('log-level').addEventListener('change', renderLogs);
$('export').addEventListener('click', () => {
  if (!state.snapshot) return;
  const blob = new Blob([JSON.stringify({snapshot:state.snapshot, selected_run:state.detail}, null, 2)], {type:'application/json'});
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = `metalsharp-observatory-${new Date().toISOString().slice(0,10)}.json`;
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});
document.querySelectorAll('.nav-link').forEach(link => link.addEventListener('click', () => {
  document.querySelectorAll('.nav-link').forEach(candidate => candidate.classList.toggle('active', candidate === link));
}));
// Re-sample when the page is visible; an idle background tab does not need polling.
setInterval(() => { if (state.live && !document.hidden) refresh(); }, 5000);
document.addEventListener('visibilitychange', () => { if (!document.hidden && state.live) refresh(); });
renderFlow();
refresh();
