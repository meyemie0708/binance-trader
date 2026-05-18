<script setup>
import { ref, computed } from 'vue'

const props = defineProps({ trades: Array })

const PAGE_SIZE = 20
const page = ref(1)

const total      = computed(() => props.trades?.length ?? 0)
const totalPages = computed(() => Math.ceil(total.value / PAGE_SIZE))
const pageData   = computed(() => {
  const start = (page.value - 1) * PAGE_SIZE
  return (props.trades ?? []).slice(start, start + PAGE_SIZE)
})

function prev() { if (page.value > 1) page.value-- }
function next() { if (page.value < totalPages.value) page.value++ }
function goPage(n) { page.value = n }

// trades 更新时回到第一页
import { watch } from 'vue'
watch(() => props.trades, () => { page.value = 1 })

function fmtPrice(v) {
  if (!v || +v === 0) return '-'
  const n = +v
  return n >= 100 ? n.toFixed(2) : n.toFixed(4)
}
function fmtPnl(v) {
  if (v == null) return '-'
  return (v >= 0 ? '+' : '') + v.toFixed(4)
}

// 分页页码列表（最多显示5个）
const pages = computed(() => {
  const t = totalPages.value
  if (t <= 5) return Array.from({ length: t }, (_, i) => i + 1)
  const cur = page.value
  let start = Math.max(1, cur - 2)
  let end   = Math.min(t, start + 4)
  start = Math.max(1, end - 4)
  return Array.from({ length: end - start + 1 }, (_, i) => start + i)
})
</script>

<template>
  <div class="section">
    <div class="section-title">
      今日交易记录
      <span class="sub">（含止盈止损自动触发，今日共 {{ total }} 条）</span>
    </div>
    <div v-if="!trades?.length" class="empty">暂无交易记录</div>
    <template v-else>
      <table class="table">
        <thead>
          <tr>
            <th>时间</th><th>品种</th><th>操作</th><th>方向</th>
            <th>数量</th><th>价格</th><th>已实现盈亏</th><th>手续费</th><th>备注</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(t, i) in pageData" :key="i">
            <td class="time">{{ t.time }}</td>
            <td class="symbol">
              {{ t.symbol }}
              <span v-if="t.type === 'breakout'" class="tag-breakout">突破</span>
            </td>
            <td>
              <span :class="t.action === 'open' ? 'open' : t.action === 'add' ? 'add' : 'close'">
                {{ t.action === 'open' ? '开仓' : t.action === 'add' ? '加仓' : '平仓' }}
              </span>
            </td>
            <td>
              <span :class="t.side === 'LONG' ? 'long' : 'short'">{{ t.side === 'LONG' ? '做多' : '做空' }}</span>
            </td>
            <td>{{ t.quantity }}</td>
            <td>{{ fmtPrice(t.price) }}</td>
            <td :class="t.realized_pnl > 0 ? 'profit' : t.realized_pnl < 0 ? 'loss' : 'muted'">
              {{ fmtPnl(t.realized_pnl) }}
            </td>
            <td class="muted">-{{ t.commission }}</td>
            <td>
              <span v-if="t.note === 'tp_sl_failed'" class="note-failed">挂单失败</span>
              <span v-else-if="t.note === 'signal_reverse'" class="note-reverse">反向平仓</span>
              <span v-else-if="t.note" class="muted">{{ t.note }}</span>
            </td>
          </tr>
        </tbody>
      </table>

      <div class="pagination">
        <button class="pg-btn" :disabled="page === 1" @click="prev">‹</button>
        <button
          v-for="n in pages" :key="n"
          class="pg-btn" :class="{ active: n === page }"
          @click="goPage(n)"
        >{{ n }}</button>
        <button class="pg-btn" :disabled="page === totalPages" @click="next">›</button>
        <span class="pg-info">{{ page }} / {{ totalPages }} 页</span>
      </div>
    </template>
  </div>
</template>

<style scoped>
.section { margin-top: 24px; }
.section-title { font-size: 15px; font-weight: 600; color: #a0aec0; margin-bottom: 12px; letter-spacing: .5px; }
.sub  { font-size: 11px; color: #6b7a99; font-weight: 400; }
.empty { color: #555; font-size: 14px; padding: 16px 0; }
.table { width: 100%; border-collapse: collapse; font-size: 13px; }
.table th { text-align: left; padding: 8px 12px; color: #6b7a99; border-bottom: 1px solid #2a3044; font-weight: 500; }
.table td { padding: 9px 12px; border-bottom: 1px solid #1e2438; color: #d0d8e8; }
.table tr:last-child td { border-bottom: none; }
.time   { color: #6b7a99; font-size: 12px; }
.symbol { font-weight: 600; color: #7eb8f7; }
.muted  { color: #6b7a99; font-size: 12px; }
.open   { color: #52c41a; }
.add    { color: #40a9ff; }
.close  { color: #ff7875; }
.long   { color: #52c41a; font-weight: 600; }
.short  { color: #ff4d4f; font-weight: 600; }
.profit { color: #52c41a; }
.loss   { color: #ff4d4f; }

.pagination {
  display: flex; align-items: center; gap: 6px;
  margin-top: 14px; justify-content: center;
}
.pg-btn {
  min-width: 32px; height: 30px; padding: 0 8px;
  background: #1a1f2e; color: #a0aec0;
  border: 1px solid #2a3044; border-radius: 6px;
  cursor: pointer; font-size: 13px; transition: all .15s;
}
.pg-btn:hover:not(:disabled) { background: #2a3a54; color: #7eb8f7; border-color: #3a5070; }
.pg-btn.active { background: #1e3a5a; color: #7eb8f7; border-color: #3a6090; font-weight: 600; }
.pg-btn:disabled { opacity: .3; cursor: not-allowed; }
.pg-info { font-size: 12px; color: #6b7a99; margin-left: 4px; }
.note-failed  { font-size: 11px; color: #ff4d4f; background: rgba(255,77,79,.12); padding: 2px 6px; border-radius: 4px; }
.note-reverse { font-size: 11px; color: #faad14; background: rgba(250,173,20,.12); padding: 2px 6px; border-radius: 4px; }
.tag-breakout { font-size: 10px; color: #9254de; background: rgba(146,84,222,.15); border: 1px solid rgba(146,84,222,.3); padding: 1px 5px; border-radius: 3px; margin-left: 5px; vertical-align: middle; }
</style>
