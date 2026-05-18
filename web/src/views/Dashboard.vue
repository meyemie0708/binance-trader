<script setup>
import { ref, onMounted, onUnmounted } from 'vue'
import AccountCard   from '@/components/AccountCard.vue'
import PositionTable from '@/components/PositionTable.vue'
import OrderTable    from '@/components/OrderTable.vue'
import SignalBoard   from '@/components/SignalBoard.vue'
import BreakoutBoard from '@/components/BreakoutBoard.vue'
import TradeHistory  from '@/components/TradeHistory.vue'
import { getAccount, getPositions, getTrades, getSignals, getStatus, getOrders, getBreakout } from '@/api/index.js'

const account   = ref(null)
const positions = ref([])
const orders    = ref([])
const trades    = ref([])
const signals   = ref(null)
const breakout  = ref(null)
const status    = ref(null)
const loading   = ref(true)
const error     = ref('')
const lastUpdate = ref('')

let timer = null

async function fetchAll() {
  try {
    const [acc, pos, ord, trd, sig, brk, st] = await Promise.all([
      getAccount(), getPositions(), getOrders(), getTrades(20), getSignals(), getBreakout(), getStatus(),
    ])
    account.value   = acc
    positions.value = pos
    orders.value    = ord
    trades.value    = trd
    signals.value   = sig
    breakout.value  = brk
    status.value    = st
    lastUpdate.value = new Date().toLocaleTimeString()
    error.value = ''
  } catch (e) {
    error.value = '数据获取失败: ' + (e.message ?? '未知错误')
  } finally {
    loading.value = false
  }
}

function refresh() { loading.value = true; fetchAll() }

onMounted(() => {
  fetchAll()
  timer = setInterval(fetchAll, 30_000)
})
onUnmounted(() => clearInterval(timer))
</script>

<template>
  <div class="page">
    <header class="header">
      <div class="brand">Binance Trader</div>
      <div class="header-right">
        <span v-if="status?.running" class="badge-running">运行中</span>
        <span v-else class="badge-stopped">已停止</span>
        <span class="last-update">{{ lastUpdate ? '刷新于 ' + lastUpdate : '' }}</span>
        <button class="btn-refresh" @click="refresh">刷新</button>
      </div>
    </header>

    <main class="main">
      <div v-if="loading && !account" class="loading">数据加载中...</div>
      <div v-if="error" class="error">{{ error }}</div>

      <template v-if="account">
        <AccountCard :account="account" :status="status" />
        <PositionTable :positions="positions" @refresh="fetchAll" />
        <OrderTable :orders="orders" @refresh="fetchAll" />
        <SignalBoard :signals="signals" />
        <BreakoutBoard :breakout="breakout" />
        <TradeHistory :trades="trades" />
      </template>
    </main>
  </div>
</template>

<style scoped>
.page { min-height: 100vh; background: #0f1117; color: #e8eaf0; }
.header {
  display: flex; align-items: center; justify-content: space-between;
  padding: 16px 32px; background: #141824;
  border-bottom: 1px solid #2a3044; position: sticky; top: 0; z-index: 10;
}
.brand { font-size: 18px; font-weight: 700; color: #7eb8f7; letter-spacing: .5px; }
.header-right { display: flex; align-items: center; gap: 12px; }
.badge-running {
  font-size: 12px; background: #1a3a1a; color: #52c41a;
  border: 1px solid #264026; border-radius: 12px; padding: 2px 10px;
}
.badge-stopped {
  font-size: 12px; background: #3a1a1a; color: #ff4d4f;
  border: 1px solid #402626; border-radius: 12px; padding: 2px 10px;
}
.last-update { font-size: 12px; color: #6b7a99; }
.btn-refresh {
  background: #1e2a3e; color: #7eb8f7; border: 1px solid #2a4060;
  border-radius: 6px; padding: 5px 14px; cursor: pointer; font-size: 13px;
  transition: background .2s;
}
.btn-refresh:hover { background: #2a3a54; }
.main { max-width: 1200px; margin: 0 auto; padding: 24px 32px; }
.loading { color: #6b7a99; padding: 40px 0; text-align: center; }
.error   { color: #ff4d4f; background: #2e1a1a; border-radius: 8px; padding: 12px 16px; margin-bottom: 16px; }
</style>
