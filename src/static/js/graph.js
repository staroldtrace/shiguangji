/* ─── graph.js — Knowledge graph: visualization, CRUD ─── */

let graphNetwork = null;
let currentGraphId = null;
let allGraphs = [];
let allNodesCache = [];
let selectedNodeId = null;
let editingGraphId = null;
let editingNodeId = null;

/* ── Graph Selector ── */
async function loadGraphs() {
  try {
    allGraphs = await api('/api/graphs');
    const sel = document.getElementById('graph-select');
    if (!sel) return;
    sel.innerHTML = '<option value="">选择图谱...</option>' +
      allGraphs.map(g => `<option value="${esc(g.id)}">${esc(g.name)}${g.id === 'default' ? ' (默认)' : ''}</option>`).join('');
    if (currentGraphId) {
      sel.value = currentGraphId;
    } else if (allGraphs.length > 0) {
      const def = allGraphs.find(g => g.id === 'default') || allGraphs[0];
      sel.value = def.id;
      currentGraphId = def.id;
    }
    updateGraphButtons();
  } catch (e) { console.error('加载图谱列表失败', e); }
}

function onGraphChange() {
  currentGraphId = document.getElementById('graph-select').value || null;
  updateGraphButtons();
  loadGraphStats();
  loadGraphData();
}

function updateGraphButtons() {
  const has = !!currentGraphId;
  const editBtn = document.getElementById('btn-edit-graph');
  const delBtn = document.getElementById('btn-delete-graph');
  const relBtn = document.getElementById('btn-graph-relations');
  if (editBtn) editBtn.disabled = !has;
  if (delBtn) delBtn.disabled = !has || currentGraphId === 'default';
  if (relBtn) relBtn.disabled = !has;
}

async function loadGraphStats() {
  const el = document.getElementById('graph-stats');
  if (!el) return;
  if (!currentGraphId) { el.innerHTML = ''; return; }
  try {
    const g = await api(`/api/graphs/${currentGraphId}`);
    if (g.error) return;
    el.innerHTML =
      `<span>节点: <span class="count">${g.node_count || 0}</span></span>` +
      `<span>关系: <span class="count">${g.edge_count || 0}</span></span>` +
      `<span style="color:var(--fg3)">${esc(g.description || '')}</span>`;
  } catch (e) { /* ignore */ }
}

/* ── Graph CRUD ── */
function showCreateGraphModal() {
  editingGraphId = null;
  document.getElementById('graph-modal-title').textContent = '新建图谱';
  document.getElementById('graph-modal-save').textContent = '创建';
  document.getElementById('graph-modal-name').value = '';
  document.getElementById('graph-modal-desc').value = '';
  hideMsg('graph-modal-msg');
  openModal('graph-modal');
}

function showEditGraphModal() {
  if (!currentGraphId) return;
  const g = allGraphs.find(x => x.id === currentGraphId);
  editingGraphId = currentGraphId;
  document.getElementById('graph-modal-title').textContent = '编辑图谱';
  document.getElementById('graph-modal-save').textContent = '保存';
  document.getElementById('graph-modal-name').value = g?.name || '';
  document.getElementById('graph-modal-desc').value = g?.description || '';
  hideMsg('graph-modal-msg');
  openModal('graph-modal');
}

async function saveGraph() {
  const name = document.getElementById('graph-modal-name').value.trim();
  const desc = document.getElementById('graph-modal-desc').value.trim();
  if (!name) { showMsg('graph-modal-msg', '名称不能为空', 'error'); return; }
  try {
    if (editingGraphId) {
      const res = await api(`/api/graphs/${editingGraphId}`, { method: 'PUT', body: { name, description: desc } });
      if (res.error) { showMsg('graph-modal-msg', res.error, 'error'); return; }
      showMsg('graph-modal-msg', '已更新', 'success');
    } else {
      const res = await api('/api/graphs', { method: 'POST', body: { name, description: desc } });
      if (res.error) { showMsg('graph-modal-msg', res.error, 'error'); return; }
      currentGraphId = res.id;
      showMsg('graph-modal-msg', '已创建', 'success');
    }
    await loadGraphs();
    if (currentGraphId) {
      document.getElementById('graph-select').value = currentGraphId;
      loadGraphStats();
      loadGraphData();
    }
    setTimeout(() => closeModal('graph-modal'), 800);
  } catch (e) { showMsg('graph-modal-msg', '操作失败: ' + e.message, 'error'); }
}

async function deleteCurrentGraph() {
  if (!currentGraphId || currentGraphId === 'default') return;
  const g = allGraphs.find(x => x.id === currentGraphId);
  if (!confirm(`确定删除图谱「${g?.name || currentGraphId}」？\n这将同时删除该图谱的所有节点和关系。`)) return;
  try {
    const res = await api(`/api/graphs/${currentGraphId}`, { method: 'DELETE' });
    if (res.error) { showMsg('graph-msg', res.error, 'error'); return; }
    currentGraphId = 'default';
    await loadGraphs();
    document.getElementById('graph-select').value = currentGraphId;
    loadGraphStats();
    loadGraphData();
    showMsg('graph-msg', '图谱已删除', 'success');
  } catch (e) { showMsg('graph-msg', '删除失败: ' + e.message, 'error'); }
}

/* ── Graph Relations ── */
async function showGraphRelationsModal() {
  if (!currentGraphId) return;
  try {
    const rels = await api(`/api/graphs/${currentGraphId}/relations`);
    const list = document.getElementById('graph-rel-list');
    if (!rels.length) {
      list.innerHTML = '<div style="color:var(--fg3);font-size:13px">暂无关系</div>';
    } else {
      list.innerHTML = rels.map(r => {
        const isSource = r.source_graph_id === currentGraphId;
        const otherId = isSource ? r.target_graph_id : r.source_graph_id;
        const otherName = allGraphs.find(g => g.id === otherId)?.name || otherId;
        const dir = isSource ? '\u2192' : '\u2190';
        return `<div class="edge-item">
          <span class="edge-rel">${dir} ${esc(r.relationship)}</span>
          <span class="edge-target">${esc(otherName)}</span>
          <button class="btn btn-danger btn-sm" onclick="deleteGraphRelation('${esc(r.source_graph_id)}','${esc(r.target_graph_id)}','${esc(r.relationship)}')">删除</button>
        </div>`;
      }).join('');
    }
    const targetSel = document.getElementById('rel-target-graph');
    targetSel.innerHTML = allGraphs.filter(g => g.id !== currentGraphId)
      .map(g => `<option value="${esc(g.id)}">${esc(g.name)}</option>`).join('');
    hideMsg('graph-rel-msg');
    openModal('graph-rel-modal');
  } catch (e) { console.error(e); }
}

async function addGraphRelation() {
  const targetId = document.getElementById('rel-target-graph').value;
  const relType = document.getElementById('rel-type').value;
  if (!targetId) { showMsg('graph-rel-msg', '请选择目标图谱', 'error'); return; }
  try {
    const res = await api(`/api/graphs/${currentGraphId}/relations`, { method: 'POST', body: { target_graph_id: targetId, relationship: relType } });
    if (res.error) { showMsg('graph-rel-msg', res.error, 'error'); return; }
    showMsg('graph-rel-msg', '关系已添加', 'success');
    showGraphRelationsModal();
  } catch (e) { showMsg('graph-rel-msg', '添加失败', 'error'); }
}

async function deleteGraphRelation(src, tgt, rel) {
  if (!confirm('确定删除此关系？')) return;
  try {
    await api(`/api/graphs/${src}/relations/${tgt}/${rel}`, { method: 'DELETE' });
    showGraphRelationsModal();
  } catch (e) { console.error(e); }
}

/* ── Node CRUD ── */
function showAddNodeModal() {
  if (!currentGraphId) { showMsg('graph-msg', '请先选择一个图谱', 'error'); return; }
  editingNodeId = null;
  document.getElementById('node-modal-title').textContent = '添加节点';
  document.getElementById('node-modal-save').textContent = '添加';
  document.getElementById('node-modal-label').value = '';
  document.getElementById('node-modal-type').value = 'topic';
  document.getElementById('node-modal-path').value = '';
  document.getElementById('node-modal-file').value = '';
  document.getElementById('node-modal-props').innerHTML = '<div class="kv-row"><input type="text" placeholder="键" class="kv-key"><input type="text" placeholder="值" class="kv-val"><button onclick="this.parentElement.remove()" title="删除">&times;</button></div>';
  hideMsg('node-modal-msg');
  openModal('node-modal');
}

function showEditNodeModal() {
  if (!selectedNodeId) return;
  const node = allNodesCache.find(n => n.id === selectedNodeId);
  if (!node) return;
  editingNodeId = selectedNodeId;
  document.getElementById('node-modal-title').textContent = '编辑节点';
  document.getElementById('node-modal-save').textContent = '保存';
  document.getElementById('node-modal-label').value = node.label || '';
  document.getElementById('node-modal-type').value = node.type || 'topic';
  const props = node.properties || {};
  document.getElementById('node-modal-path').value = props.path || '';
  document.getElementById('node-modal-file').value = props.file_path || '';
  const propsEl = document.getElementById('node-modal-props');
  propsEl.innerHTML = '';
  const skipKeys = new Set(['path', 'file_path']);
  for (const [k, v] of Object.entries(props)) {
    if (skipKeys.has(k)) continue;
    const row = document.createElement('div');
    row.className = 'kv-row';
    row.innerHTML = `<input type="text" placeholder="键" class="kv-key" value="${esc(k)}"><input type="text" placeholder="值" class="kv-val" value="${esc(String(v))}"><button onclick="this.parentElement.remove()" title="删除">&times;</button>`;
    propsEl.appendChild(row);
  }
  if (propsEl.children.length === 0) addKvRow();
  hideMsg('node-modal-msg');
  closeModal('node-detail-panel');
  openModal('node-modal');
}

function addKvRow() {
  const propsEl = document.getElementById('node-modal-props');
  const row = document.createElement('div');
  row.className = 'kv-row';
  row.innerHTML = '<input type="text" placeholder="键" class="kv-key"><input type="text" placeholder="值" class="kv-val"><button onclick="this.parentElement.remove()" title="删除">&times;</button>';
  propsEl.appendChild(row);
}

function collectProps() {
  const props = {};
  const path = document.getElementById('node-modal-path').value.trim();
  const file = document.getElementById('node-modal-file').value.trim();
  if (path) props.path = path;
  if (file) props.file_path = file;
  document.querySelectorAll('#node-modal-props .kv-row').forEach(row => {
    const k = row.querySelector('.kv-key')?.value?.trim();
    const v = row.querySelector('.kv-val')?.value?.trim();
    if (k) props[k] = v;
  });
  return props;
}

async function saveNode() {
  const label = document.getElementById('node-modal-label').value.trim();
  const type = document.getElementById('node-modal-type').value;
  const props = collectProps();
  if (!label) { showMsg('node-modal-msg', '名称不能为空', 'error'); return; }
  try {
    if (editingNodeId) {
      const res = await api(`/api/graph/nodes/${editingNodeId}`, { method: 'PUT', body: { label, type, properties: props } });
      if (res.error) { showMsg('node-modal-msg', res.error, 'error'); return; }
      showMsg('node-modal-msg', '节点已更新', 'success');
    } else {
      const res = await api('/api/graph/nodes', { method: 'POST', body: { label, type, properties: props, graph_id: currentGraphId } });
      if (res.error) { showMsg('node-modal-msg', res.error, 'error'); return; }
      showMsg('node-modal-msg', '节点已添加', 'success');
    }
    setTimeout(() => { closeModal('node-modal'); loadGraphData(); loadGraphStats(); }, 600);
  } catch (e) { showMsg('node-modal-msg', '操作失败: ' + e.message, 'error'); }
}

async function deleteCurrentNode() {
  if (!selectedNodeId) return;
  const node = allNodesCache.find(n => n.id === selectedNodeId);
  if (!confirm(`确定删除节点「${node?.label || selectedNodeId}」？\n关联的关系也会一并删除。`)) return;
  try {
    const res = await api(`/api/graph/nodes/${selectedNodeId}`, { method: 'DELETE' });
    if (res.error) { showMsg('graph-msg', res.error, 'error'); return; }
    closeNodeDetail();
    loadGraphData();
    loadGraphStats();
    showMsg('graph-msg', '节点已删除', 'success');
  } catch (e) { showMsg('graph-msg', '删除失败', 'error'); }
}

/* ── Edge CRUD ── */
async function showAddEdgeModal() {
  if (!currentGraphId) { showMsg('graph-msg', '请先选择一个图谱', 'error'); return; }
  try {
    const nodes = await api(`/api/graph/nodes?graph_id=${currentGraphId}&limit=500`);
    if (!nodes.length) { showMsg('graph-msg', '当前图谱没有节点，请先添加节点', 'error'); return; }
    const opts = nodes.map(n => `<option value="${esc(n.id)}">${esc(n.label)} (${esc(n.type)})</option>`).join('');
    document.getElementById('edge-source').innerHTML = opts;
    document.getElementById('edge-target').innerHTML = opts;
    document.getElementById('edge-rel-type').value = 'related_to';
    document.getElementById('edge-weight').value = '1';
    hideMsg('edge-modal-msg');
    openModal('edge-modal');
  } catch (e) { showMsg('graph-msg', '加载节点失败', 'error'); }
}

async function saveEdge() {
  const source = document.getElementById('edge-source').value;
  const target = document.getElementById('edge-target').value;
  const rel = document.getElementById('edge-rel-type').value.trim();
  const weight = parseFloat(document.getElementById('edge-weight').value) || 1;
  if (!source || !target || !rel) { showMsg('edge-modal-msg', '请填写完整', 'error'); return; }
  if (source === target) { showMsg('edge-modal-msg', '源和目标不能相同', 'error'); return; }
  try {
    const res = await api('/api/graph/edges', { method: 'POST', body: { source, target, relationship: rel, weight, graph_id: currentGraphId } });
    if (res.error) { showMsg('edge-modal-msg', res.error, 'error'); return; }
    showMsg('edge-modal-msg', '关系已添加', 'success');
    setTimeout(() => { closeModal('edge-modal'); loadGraphData(); loadGraphStats(); }, 600);
  } catch (e) { showMsg('edge-modal-msg', '添加失败', 'error'); }
}

/* ── Node Detail Panel ── */
async function showNodeDetail(nodeId) {
  selectedNodeId = nodeId;
  try {
    const res = await api(`/api/graph/nodes/${nodeId}`);
    if (res.error) return;
    const node = res.node;
    const edges = res.edges || [];
    document.getElementById('node-detail-title').textContent = node.label;
    const typeLabels = { video: '视频', creator: 'UP主', topic: '主题', tag: '标签', custom: '自定义' };
    const props = node.properties || {};
    let html = `
      <div class="detail-row"><div class="detail-label">ID</div><div class="detail-value" style="font-family:monospace;font-size:11px">${esc(node.id)}</div></div>
      <div class="detail-row"><div class="detail-label">类型</div><div class="detail-value">${esc(typeLabels[node.type] || node.type)}</div></div>
      <div class="detail-row"><div class="detail-label">名称</div><div class="detail-value">${esc(node.label)}</div></div>`;
    if (props.path) html += `<div class="detail-row"><div class="detail-label">路径</div><div class="detail-value" style="font-family:monospace">${esc(props.path)}</div></div>`;
    if (props.file_path) html += `<div class="detail-row"><div class="detail-label">关联文件</div><div class="detail-value" style="font-family:monospace">${esc(props.file_path)}</div></div>`;
    const otherProps = Object.entries(props).filter(([k]) => !['path', 'file_path'].includes(k));
    if (otherProps.length > 0) {
      html += '<div class="detail-row"><div class="detail-label">自定义属性</div>';
      otherProps.forEach(([k, v]) => {
        html += `<div class="detail-value" style="font-size:12px"><span style="color:var(--accent2)">${esc(k)}</span>: ${esc(String(v))}</div>`;
      });
      html += '</div>';
    }
    if (edges.length > 0) {
      html += '<div class="edge-list"><div class="detail-label" style="margin-bottom:6px">关联关系</div>';
      edges.forEach(e => {
        const isSource = e.source === nodeId;
        const otherLabel = isSource
          ? (allNodesCache.find(n => n.id === e.target)?.label || e.target)
          : (allNodesCache.find(n => n.id === e.source)?.label || e.source);
        const dir = isSource ? '\u2192' : '\u2190';
        html += `<div class="edge-item">
          <span class="edge-rel">${dir} ${esc(e.relationship)}</span>
          <span class="edge-target">${esc(otherLabel)}</span>
          <button class="btn btn-danger btn-sm" onclick="deleteEdge('${esc(e.source)}','${esc(e.target)}','${esc(e.relationship)}')" style="padding:2px 6px;font-size:10px">\u00d7</button>
        </div>`;
      });
      html += '</div>';
    }
    document.getElementById('node-detail-body').innerHTML = html;
    document.getElementById('node-detail-panel').classList.add('show');
  } catch (e) { console.error('加载节点详情失败', e); }
}

function closeNodeDetail() {
  selectedNodeId = null;
  const panel = document.getElementById('node-detail-panel');
  if (panel) panel.classList.remove('show');
}

async function deleteEdge(source, target, relationship) {
  if (!confirm(`删除关系: ${relationship}？`)) return;
  try {
    await api(`/api/graph/edges/${source}/${target}/${relationship}`, { method: 'DELETE' });
    if (selectedNodeId) showNodeDetail(selectedNodeId);
    loadGraphData();
    loadGraphStats();
  } catch (e) { console.error(e); }
}

/* ── Graph Visualization ── */
async function loadGraphData() {
  const container = document.getElementById('graph-container');
  if (!container) return;
  if (!currentGraphId) {
    container.innerHTML = '<div style="padding:40px;text-align:center;color:var(--fg3)">请先选择一个图谱</div>';
    return;
  }
  const typeEl = document.getElementById('graph-filter-type');
  const searchEl = document.getElementById('graph-search');
  const type = typeEl?.value || '';
  const search = searchEl?.value || '';
  const params = new URLSearchParams();
  params.set('graph_id', currentGraphId);
  if (type) params.set('node_type', type);
  if (search) params.set('search', search);
  try {
    const res = await api(`/api/graph/data?${params}`);
    allNodesCache = res.nodes || [];
    if (res.error || !res.nodes?.length) {
      container.innerHTML = '<div style="padding:40px;text-align:center;color:var(--fg3)">当前图谱暂无数据。点击"+ 节点"添加第一个节点。</div>';
      return;
    }
    renderGraph(res);
  } catch (e) {
    console.error('加载图谱失败', e);
  }
}

function renderGraph(data) {
  const colorMap = { video: '#74b9ff', creator: '#fdcb6e', topic: '#00b894', tag: '#a29bfe', custom: '#e17055' };
  const shapeMap = { video: 'dot', creator: 'diamond', topic: 'triangle', tag: 'box', custom: 'star' };
  const nodes = new vis.DataSet(data.nodes.map(n => ({
    id: n.id,
    label: n.label?.length > 20 ? n.label.slice(0, 18) + '...' : n.label,
    title: `${n.type}: ${n.label}`,
    color: colorMap[n.type] || '#999',
    shape: shapeMap[n.type] || 'dot',
    size: 15,
    font: { color: '#e4e4ed', size: 12 },
    _data: n,
  })));
  const edges = new vis.DataSet(data.edges.map((e, i) => ({
    id: `e${i}`,
    from: e.source,
    to: e.target,
    label: e.relationship === 'created_by' ? '作者' : e.relationship === 'belongs_to' ? '属于' : e.relationship === 'tagged_with' ? '标签' : e.relationship === 'related_to' ? '' : e.relationship,
    arrows: 'to',
    color: { color: '#3d3d5d', highlight: '#6c5ce7' },
    font: { color: '#6a6a7d', size: 10, strokeWidth: 0 },
    smooth: { type: 'continuous' },
  })));
  const container = document.getElementById('graph-container');
  const options = {
    physics: {
      solver: 'forceAtlas2Based',
      forceAtlas2Based: { gravitationalConstant: -50, springLength: 100, springConstant: 0.04 },
      stabilization: { iterations: 100 },
    },
    interaction: { hover: true, tooltipDelay: 200 },
    nodes: { borderWidth: 1, borderWidthSelected: 2 },
    edges: { width: 1, selectionWidth: 2 },
  };
  if (graphNetwork) graphNetwork.destroy();
  graphNetwork = new vis.Network(container, { nodes, edges }, options);
  graphNetwork.on('click', async (params) => {
    if (params.nodes.length === 1) showNodeDetail(params.nodes[0]);
    else closeNodeDetail();
  });
  graphNetwork.on('doubleClick', async (params) => {
    if (params.nodes.length === 1) {
      const nodeId = params.nodes[0];
      const res = await api(`/api/graph/data?center=${nodeId}&depth=2&graph_id=${currentGraphId}`);
      if (res.nodes?.length) {
        allNodesCache = res.nodes;
        renderGraph(res);
      }
    }
  });
}
