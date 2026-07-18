/* analytics.js — 数据看板与选题推荐（v3 闭环：反馈端 + 发现端） */

let _radarCache = {};

/* ── 数据看板主加载 ──────────────────────────────────── */
async function loadAnalytics() {
  loadMetricsOverview();
  loadHits();
  loadSouls();
  loadPatterns();
}

async function loadMetricsOverview() {
  const el = document.getElementById('metrics-overview');
  if (!el) return;
  const data = await api('/api/analytics/overview');
  if (!Array.isArray(data) || !data.length) {
    el.innerHTML = '<div class="card" style="color:var(--fg3)">暂无数据，点「灌入演示数据」开始</div>';
    return;
  }
  el.innerHTML = data.map(d => `
    <div class="card">
      <div style="font-weight:600;margin-bottom:6px">${esc(d.platform)}</div>
      <div style="font-size:12px;color:var(--fg3)">帖子 ${d.posts} · 爆款 ${d.hits || 0}</div>
      <div style="font-size:12px;margin-top:4px">浏览 ${d.views || 0} · 赞 ${d.likes || 0} · 藏 ${d.collects || 0}</div>
      <div style="font-size:12px;margin-top:4px">平均互动率 ${((d.avg_rate || 0) * 100).toFixed(2)}%</div>
    </div>`).join('');
}

async function loadHits() {
  const el = document.getElementById('hits-list');
  if (!el) return;
  const data = await api('/api/analytics/metrics?only_hits=true');
  if (!Array.isArray(data) || !data.length) {
    el.innerHTML = '<div class="card" style="color:var(--fg3)">暂无爆款，先「灌入演示数据」再「运行爆款分析」</div>';
    return;
  }
  el.innerHTML = data.map(h => `
    <div class="card">
      <div style="font-weight:600;margin-bottom:4px">${esc(h.post_title || '(无标题)')}</div>
      <div style="font-size:12px;color:var(--fg3)">${esc(h.platform)} · 互动率 ${((h.interaction_rate || 0) * 100).toFixed(2)}%</div>
      <div style="font-size:12px;margin-top:4px">浏览 ${h.views} · 赞 ${h.likes} · 藏 ${h.collects} · 评 ${h.comments}</div>
    </div>`).join('');
}

async function loadSouls() {
  const el = document.getElementById('souls-list');
  if (!el) return;
  const data = await api('/api/souls');
  if (!Array.isArray(data) || !data.length) {
    el.innerHTML = '<div class="card" style="color:var(--fg3)">暂无平台 Soul</div>';
    return;
  }
  el.innerHTML = data.map(s => `
    <div class="card">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px">
        <span style="font-weight:600">${esc(s.platform)}</span>
        <span style="font-size:11px;color:var(--fg3)">v${s.version}</span>
      </div>
      <div style="font-size:12px;color:var(--fg3);margin-bottom:4px">调性：${esc(s.tone || '—')}</div>
      <div style="font-size:12px;margin-bottom:8px;white-space:pre-wrap;max-height:90px;overflow:auto">${esc(s.auto_rules || '（待爆款分析填充）')}</div>
      <button class="btn btn-primary btn-sm" onclick="updateSoul('${esc(s.platform)}')">用爆款更新 Soul</button>
    </div>`).join('');
}

async function loadPatterns() {
  const el = document.getElementById('patterns-list');
  if (!el) return;
  const data = await api('/api/analytics/hits');
  if (!Array.isArray(data) || !data.length) {
    el.innerHTML = '<div class="card" style="color:var(--fg3)">暂无爆款特征，运行爆款分析后生成</div>';
    return;
  }
  el.innerHTML = data.map(p => `
    <div class="card">
      <div style="font-size:11px;color:var(--fg3);margin-bottom:4px">${esc(p.platform)} · ${esc(p.feature_type)}</div>
      <div style="font-size:13px">${esc(p.pattern_desc)}</div>
    </div>`).join('');
}

/* ── 操作按钮 ────────────────────────────────────────── */
async function seedDemoMetrics() {
  showMsg('analytics-msg', '灌入演示数据中…', 'info');
  const res = await api('/api/analytics/seed', { method: 'POST' });
  if (res.error) { showMsg('analytics-msg', res.error, 'error'); return; }
  showMsg('analytics-msg', `已灌入 ${res.seeded} 条演示数据`, 'success');
  autoHideMsg('analytics-msg', 'success');
  loadAnalytics();
}

async function runFindHits() {
  showMsg('analytics-msg', '爆款分析中…', 'info');
  const res = await api('/api/analytics/hits/find', { method: 'POST', body: {} });
  if (res.error) { showMsg('analytics-msg', res.error, 'error'); return; }
  if (res.reason) { showMsg('analytics-msg', res.reason, 'error'); return; }
  const summary = (res.platforms || []).map(p => `${p.platform}: ${p.hits}/${p.total} 爆款(阈值${p.threshold})`).join('；');
  showMsg('analytics-msg', `分析完成：${summary}`, 'success');
  autoHideMsg('analytics-msg', 'success');
  loadAnalytics();
}

async function updateSoul(platform) {
  showMsg('analytics-msg', `更新 ${platform} Soul 中…`, 'info');
  const res = await api(`/api/souls/${platform}/update`, { method: 'POST' });
  if (res.error) { showMsg('analytics-msg', res.error, 'error'); return; }
  if (res.reason) { showMsg('analytics-msg', res.reason, 'error'); return; }
  showMsg('analytics-msg', `${platform} Soul 已更新到 v${res.new_version}（基于 ${res.patterns_count} 条爆款特征）`, 'success');
  autoHideMsg('analytics-msg', 'success');
  loadSouls();
}

/* ── 选题推荐（发现端，渲染在创作页顶部）────────────── */
async function loadRadarTopics() {
  const el = document.getElementById('radar-topics');
  if (!el) return;
  const data = await api('/api/radar/topics?limit=5');
  if (!Array.isArray(data) || !data.length) {
    el.innerHTML = '';
    return;
  }
  _radarCache = {};
  data.forEach(t => { _radarCache[t.id] = t; });
  el.innerHTML = `
    <div style="border:1px solid var(--bd);border-radius:10px;padding:10px 12px;background:var(--bg2)">
      <div style="font-size:12px;color:var(--fg3);margin-bottom:6px">💡 选题推荐（发现端）</div>
      <div style="display:flex;gap:6px;flex-wrap:wrap">
        ${data.map(t => `
          <button class="btn btn-ghost btn-sm" title="${esc(t.summary || '')}" onclick="useRadarTopic(${t.id})" style="max-width:260px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">
            ${esc(t.title)}
          </button>`).join('')}
      </div>
    </div>`;
}

async function useRadarTopic(id) {
  const t = _radarCache[id];
  if (!t) return;
  await api(`/api/radar/topics/${id}/use`, { method: 'POST' });
  showMsg('whisper-msg', `已选用选题：${t.title}（可粘贴到新灵感）`, 'success');
  autoHideMsg('whisper-msg', 'success');
  loadRadarTopics();
}
