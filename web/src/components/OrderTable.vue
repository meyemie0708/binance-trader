<script setup>
import { ref } from 'vue'
import { cancelOrder } from '@/api/index.js'

const props = defineProps({ orders: Array })
const emit  = defineEmits(['refresh'])

const cancelling = ref({})

async function handleCancel(order) {
  const key = `${order.order_id}`
  if (!confirm(`确认撤销 ${order.symbol} ${order.type_label} 挂单？`)) return
  cancelling.value[key] = true
  try {
    await cancelOrder(order.order_id, order.symbol, order.is_algo)
    emit('refresh')
  } catch (e) {
    alert('撤单失败: ' + (e.response?.data?.detail ?? e.message))
  } finally {
    cancelling.value[key] = false
  }
}

function formatPrice(order) {
  if (order.type === 'TRAILING_STOP_MARKET') {
    const act = order.stop_price > 0 ? order.stop_price.toFixed(4) : '立即追踪'
    return `激活价 ${act}  回调 ${order.callback_rate}%`
  }
  return order.stop_price > 0 ? order.stop_price.toFixed(4) : '--'
}
</script>

<template>
  <div class="section">
    <div class="section-title">止盈止损挂单</div>
    <div v-if="!orders?.length" class="empty">暂无止盈止损挂单</div>
    <table v-else class="table">
      <thead>
        <tr>
          <th>品种</th><th>类型</th><th>方向</th><th>挂单价 / 参数</th><th>数量</th><th>操作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="o in orders" :key="o.order_id">
          <td class="symbol">{{ o.symbol }}</td>
          <td>
            <span :class="o.type === 'TAKE_PROFIT_MARKET' ? 'tag-tp' : o.type === 'TRAILING_STOP_MARKET' ? 'tag-trailing' : 'tag-sl'">
              {{ o.type_label }}
            </span>
          </td>
          <td>
            <span :class="o.side === 'BUY' ? 'long' : 'short'">
              {{ o.side === 'BUY' ? '▲ 买' : '▼ 卖' }}
            </span>
          </td>
          <td class="price">{{ formatPrice(o) }}</td>
          <td>{{ o.quantity }}</td>
          <td>
            <button
              class="btn-cancel"
              :disabled="cancelling[o.order_id]"
              @click="handleCancel(o)"
            >
              {{ cancelling[o.order_id] ? '...' : '撤销' }}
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
.symbol { font-weight: 600; color: #7eb8f7; }
.price  { font-family: monospace; color: #c8d8f0; }
.long   { color: #52c41a; font-weight: 600; }
.short  { color: #ff4d4f; font-weight: 600; }
.tag-sl {
  background: #2d1a1a; color: #ff7875; border: 1px solid #5c2a2a;
  border-radius: 4px; padding: 1px 7px; font-size: 11px;
}
.tag-tp {
  background: #1a2d1a; color: #73d13d; border: 1px solid #2a5c2a;
  border-radius: 4px; padding: 1px 7px; font-size: 11px;
}
.tag-trailing {
  background: #1a2238; color: #7eb8f7; border: 1px solid #2a4060;
  border-radius: 4px; padding: 1px 7px; font-size: 11px;
}
.btn-cancel {
  background: #1e2a3e; color: #8896b0; border: 1px solid #2a3a54;
  border-radius: 4px; padding: 3px 10px; cursor: pointer; font-size: 12px;
  transition: background .2s, color .2s;
}
.btn-cancel:hover:not(:disabled) { background: #2a3a54; color: #c8d8f0; }
.btn-cancel:disabled { opacity: .5; cursor: not-allowed; }
</style>
