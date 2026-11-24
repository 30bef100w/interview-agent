// Filter example rows locally. Full business logic stays in the existing frontend.
const historySearch = document.getElementById('historySearch');
const historyStatus = document.getElementById('historyStatus');
function filterHistory() {
  const query = historySearch.value.trim().toLowerCase();
  const status = historyStatus.value;
  let count = 0;
  document.querySelectorAll('[data-history-row]').forEach(row => {
    row.hidden = !(row.dataset.search.toLowerCase().includes(query) && (!status || row.dataset.status === status));
    if (!row.hidden) count++;
  });
  document.getElementById('historyCount').textContent = `展示 ${count} 条示例记录`;
  document.getElementById('historyEmpty').hidden = count !== 0;
}
if (historySearch && historyStatus) {
  historySearch.addEventListener('input', filterHistory);
  historyStatus.addEventListener('change', filterHistory);
}
document.addEventListener('click', event => {
  if (!event.target.closest('[data-action="api-preview"]')) return;
  openPanel({title:'自定义 API 配置', intro:'在完整设置页中编辑局部配置。', body:'<div class="modal-info"><b>服务商、模型与 API 连接</b><p>正式设置支持自定义服务。这里仅展示交互层级，不采集密钥。</p></div>'});
});
