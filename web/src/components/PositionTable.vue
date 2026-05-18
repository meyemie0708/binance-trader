<script setup>
import { ref } from 'vue'
import { closePosition } from '@/api/index.js'

const props = defineProps({ positions: Array })
const emit  = defineEmits(['refresh'])

const closing = ref({})

async function handleClose(symbol) {
  if (!confirm(`确认平仓 ${symbol}？`)) return
  closing.value[symbol] = true
  try {
    await closePosition(symbol)
    emit('refresh')
  } catch (e) {
    alert('平仓失败: ' + (e.response?.data?.detail ?? e.message))
  } finally {
    closing.value[symbol] = false
  }
}
</script>

<template>
  <div class="section">
    <div class="section-title">当前持仓</div>
    <div v-if="!positions?.length" class="empty">暂无持仓</div>
    <table v-else class="table">
      <thead>
        <tr>
          <th>品种</th><th>方向</th><th>数量</th><th>杠杆</th>
          <th>入场价</th><th>当前价</th><th>浮盈 (USDT)</th><th>涨跌%</th><th>操作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="p in positions" :key="p.symbol">
          <td class="symbol">{{ p.symbol }}</td>
          <td>
            <span :class="p.side === 'LONG' ? 'long' : 'short'">
              {{ p.side === 'LONG' ? '▲ 多' : '▼ 空' }}
            </span>
          </td>
          <td>{{ p.quantity }}</td>
          <td class="leverage">{{ p.leverage }}x</td>
          <td>{{ p.entry_price.toFixed(4) }}</td>
          <td>{{ p.mark_price.toFixed(4) }}</td>
          <td :class="p.unrealized_pnl >= 0 ? 'profit' : 'loss'">
            {{ p.unrealized_pnl >= 0 ? '+' : '' }}{{ p.unrealized_pnl.toFixed(4) }}
          </td>
          <td :class="p.pnl_pct >= 0 ? 'profit' : 'loss'">
            {{ p.pnl_pct >= 0 ? '+' : '' }}{{ p.pnl_pct.toFixed(2) }}%
          </td>
          <td>
            <button class="btn-close" :disabled="closing[p.symbol]" @click="handleClose(p.symbol)">
              {{ closing[p.symbol] ? '...' : '平仓' }}
            </button>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<style scoped>
.section { margin-top: 24px; }
.section-title { font-size: 15px; font-weight: 600; color: #a0aec0; margin-bottom: 12px; letter-spacing: .5px; }
.empty { color: #555; font-size: 14px; padding: 16px 0; }
.table { width: 100%; border-collapse: collapse; font-size: 13px; }
.table th { text-align: left; padding: 8px 12px; color: #6b7a99; border-bottom: 1px solid #2a3044; font-weight: 500; }
.table td { padding: 10px 12px; border-bottom: 1px solid #1e2438; color: #d0d8e8; }
.table tr:last-child td { border-bottom: none; }
.symbol   { font-weight: 600; color: #7eb8f7; }
.leverage { color: #faad14; font-size: 12px; font-weight: 600; }
.long  { color: #52c41a; font-weight: 600; }
.short { color: #ff4d4f; font-weight: 600; }
.profit { color: #52c41a; }
.loss   { color: #ff4d4f; }
.btn-close {
  background: #2d1f1f; color: #ff4d4f; border: 1px solid #ff4d4f;
  border-radius: 4px; padding: 3px 10px; cursor: pointer; font-size: 12px;
  transition: background .2s;
}
.btn-close:hover:not(:disabled) { background: #ff4d4f; color: #fff; }
.btn-close:disabled { opacity: .5; cursor: not-allowed; }
</style>
