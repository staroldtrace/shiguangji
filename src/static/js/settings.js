/* ─── settings.js — Settings page + system info + logs ─── */

async function loadSettingsPage() {
  const data = await api('/api/settings');
  const setVal = (id, val) => { const el = document.getElementById(id); if (el) el.value = val || ''; };
  setVal('set-download-dir', data.download_dir);
  setVal('set-max-concurrent', data.max_concurrent || 2);
  setVal('set-speed-limit', data.speed_limit);
  setVal('set-proxy', data.proxy);
  setVal('set-cookie-browser', data.cookie_browser);
  setVal('set-cookie', data.cookie_file);
  setVal('set-ffmpeg', data.ffmpeg_path);
  setVal('set-output-template', data.output_template || '${日期}-${视频标题}');
  updateTemplatePreview();
  // AI settings
  setVal('set-ai-provider', data.ai_provider || 'minimax');
  setVal('set-minimax-api-key', data.minimax_api_key);
  setVal('set-deepseek-api-key', data.deepseek_api_key);
  setVal('set-openrouter-api-key', data.openrouter_api_key);
  setVal('set-ai-base-url', data.ai_base_url);
  setVal('set-ai-model', data.ai_model);
  toggleAiProviderFields();
}

async function saveSettings() {
  await api('/api/settings', {
    method: 'POST',
    body: {
      download_dir: document.getElementById('set-download-dir').value,
      max_concurrent: document.getElementById('set-max-concurrent').value,
      speed_limit: document.getElementById('set-speed-limit').value,
      proxy: document.getElementById('set-proxy').value,
      cookie_browser: document.getElementById('set-cookie-browser').value,
      cookie_file: document.getElementById('set-cookie').value,
      ffmpeg_path: document.getElementById('set-ffmpeg').value,
      output_template: document.getElementById('set-output-template').value,
      ai_provider: document.getElementById('set-ai-provider').value,
      minimax_api_key: document.getElementById('set-minimax-api-key').value,
      deepseek_api_key: document.getElementById('set-deepseek-api-key').value,
      openrouter_api_key: document.getElementById('set-openrouter-api-key').value,
      ai_base_url: document.getElementById('set-ai-base-url').value,
      ai_model: document.getElementById('set-ai-model').value,
    }
  });
  showMsg('settings-msg', '设置已保存', 'success');
  autoHideMsg('settings-msg', 'success');
}

/* ─── Cookie Test ──────────────────────────────────── */
async function testCookie() {
  const btn = document.getElementById('btn-test-cookie');
  btn.disabled = true;
  btn.textContent = '测试中...';
  showMsg('cookie-test-msg', '正在测试 Cookie（可能需要 10-30 秒）...', 'info');
  try {
    const res = await api('/api/test-cookie', { method: 'POST', body: {} });
    if (res.ok) {
      showMsg('cookie-test-msg', res.message, 'success');
    } else {
      let msg = res.error || '未知错误';
      if (res.debug) msg += '\n\n\u2500\u2500 yt-dlp 原始输出 \u2500\u2500\n' + res.debug;
      showMsg('cookie-test-msg', msg, 'error');
    }
  } catch (e) {
    showMsg('cookie-test-msg', '测试请求失败: ' + e.message, 'error');
  } finally {
    btn.disabled = false;
    btn.textContent = '测试 Cookie 是否生效';
  }
}

/* ─── System Info Modal ────────────────────────────── */
async function showSystemInfo() {
  const info = await api('/api/system');
  alert(
    `Python: ${info.python}\n` +
    `yt-dlp 目录: ${info.yt_dlp_dir}\n` +
    `ffmpeg: ${info.ffmpeg}\n` +
    `平台: ${info.platform}\n` +
    (info.downloads_size_human ? `已下载: ${info.downloads_size_human}` : '')
  );
}

/* ─── Log Viewer ───────────────────────────────────── */
function openLogViewer() {
  openModal('log-modal');
  refreshLogs();
}

async function refreshLogs() {
  const el = document.getElementById('log-content');
  const info = document.getElementById('log-info');
  el.textContent = '加载中...';
  try {
    const data = await api('/api/logs?lines=300');
    if (data.error) { el.textContent = '错误: ' + data.error; return; }
    info.textContent = `日志文件: ${data.file}  |  总行数: ${data.total_lines}  |  显示最近 ${data.lines.length} 行`;
    el.innerHTML = data.lines.map(line => {
      const escaped = esc(line);
      if (line.includes('[ERROR]') || line.includes(' ERROR: '))
        return `<span style="color:var(--red)">${escaped}</span>`;
      if (line.includes('[WARNING]'))
        return `<span style="color:var(--orange)">${escaped}</span>`;
      if (line.includes('[解析] 成功') || line.includes('[下载] 完成'))
        return `<span style="color:var(--green)">${escaped}</span>`;
      return escaped;
    }).join('\n');
    el.scrollTop = el.scrollHeight;
  } catch (e) {
    el.textContent = '加载失败: ' + e.message;
  }
}

/* ─── License ──────────────────────────────────────── */
async function loadLicenseStatus() {
  try {
    const status = await api('/api/license/status');
    const el = document.getElementById('license-tier');
    if (el) el.textContent = status.tier === 'pro' ? 'Pro' : 'Free';
    const mid = document.getElementById('machine-id');
    if (mid) mid.textContent = status.machine_id;
    const limit = document.getElementById('node-limit');
    if (limit) limit.textContent = status.tier === 'pro' ? '无限制' : `${status.node_limit} 个节点`;
  } catch (e) { /* ignore */ }
}

async function activateLicense() {
  const key = document.getElementById('license-key-input').value.trim();
  if (!key) { showMsg('license-msg', '请输入许可证密钥', 'error'); return; }
  try {
    const res = await api('/api/license/activate', { method: 'POST', body: { key } });
    if (res.error) { showMsg('license-msg', res.error, 'error'); return; }
    showMsg('license-msg', res.ok ? '激活成功！当前等级: ' + res.tier : '激活失败', res.ok ? 'success' : 'error');
    if (res.ok) loadLicenseStatus();
  } catch (e) {
    showMsg('license-msg', '激活请求失败: ' + e.message, 'error');
  }
}

/* ─── Template Variable Helpers ───────────────────── */
function insertTemplateVar(varName) {
  const input = document.getElementById('set-output-template');
  if (!input) return;
  const start = input.selectionStart;
  const end = input.selectionEnd;
  const text = input.value;
  input.value = text.substring(0, start) + varName + text.substring(end);
  input.focus();
  input.selectionStart = input.selectionEnd = start + varName.length;
  updateTemplatePreview();
}

function updateTemplatePreview() {
  const input = document.getElementById('set-output-template');
  const preview = document.getElementById('template-preview');
  if (!input || !preview) return;
  const template = input.value || '${日期}-${视频标题}';
  const examples = {
    '${视频标题}': '如何学习Python',
    '${日期}': '20260707',
    '${平台}': 'Bilibili',
    '${UP主}': '某UP主',
    '${时长}': '10:30',
  };
  let result = template;
  for (const [varName, example] of Object.entries(examples)) {
    result = result.split(varName).join(example);
  }
  if (!result.includes('.')) result += '.m4a';
  preview.textContent = '预览: ' + result;
}

/* ─── AI Provider Toggle ──────────────────────────── */
function toggleAiProviderFields() {
  const provider = document.getElementById('set-ai-provider')?.value || 'minimax';
  const show = (id, visible) => { const el = document.getElementById(id); if (el) el.style.display = visible ? '' : 'none'; };
  show('row-minimax-key', provider === 'minimax');
  show('row-deepseek-key', provider === 'deepseek');
  show('row-openrouter-key', provider === 'openrouter_minimax');
}
