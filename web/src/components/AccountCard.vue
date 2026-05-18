<script setup>
import { computed } from 'vue'

const props = defineProps({
  account: Object,
  status: Object,
})

const pnlClass = computed(() => {
  if (props.account?.unrealized_pnl == null) return ''
  return props.account.unrealized_pnl >= 0 ? 'profit' : 'loss'
})

const realizedClass = computed(() => {
  if (props.account?.realized_pnl == null) return ''
  return props.account.realized_pnl >= 0 ? 'profit' : 'loss'
})

const todayRealizedClass = computed(() => {
  if (props.account?.today_realized_pnl == null) return ''
  return props.account.today_realized_pnl >= 0 ? 'profit' : 'loss'
})

function fmt(val, digits = 2) {
  if (val == null) return '--'
  return (val >= 0 ? '+' : '') + val.toFixed(digits)
}
</script>

<template>
  <div class="card-row">
    <div class="card">
      <div class="card-label">总资产（本金）</div>
      <div class="card-value">{{ account?.wallet_balance?.toFixed(2) ?? '--' }} <span class="unit">USDT</span></div>
      <div class="card-sub muted">可用 {{ account?.balance?.toFixed(2) ?? '--' }} U</div>
    </div>
    <div class="card">
      <div class="card-label">未实现收益</div>
      <div class="card-value" :class="pnlClass">
        {{ fmt(account?.unrealized_pnl) }} <span class="unit">USDT</span>
      </div>
      <div class="card-sub" :class="pnlClass">{{ fmt(account?.unrealized_pct) }}%
        <span class="muted">/ 保证金 {{ account?.total_margin?.toFixed(2) ?? '--' }} U</span>
      </div>
    </div>
    <div class="card">
      <div class="card-label">已实现收益
        <span class="sub">{{ account?.started_at ? '(启动于 ' + account.started_at + ')' : '(启动至今)' }}</span>
      </div>
      <div class="card-value" :class="realizedClass">
        {{ fmt(account?.realized_pnl) }} <span class="unit">USDT</span>
      </div>
      <div class="card-sub" :class="realizedClass">{{ fmt(account?.realized_pct) }}%
        <span class="muted">/ 含 TP/SL 触发</span>
      </div>
    </div>
    <div class="card">
      <div class="card-label">当日已实现收益</div>
      <div class="card-value" :class="todayRealizedClass">
        {{ fmt(account?.today_realized_pnl) }} <span class="unit">USDT</span>
      </div>
      <div class="card-sub" :class="todayRealizedClass">{{ fmt(account?.today_realized_pct) }}%
        <span class="muted">/ 含 TP/SL 触发</span>
      </div>
    </div>
    <div class="card">
      <div class="card-label">当前持仓</div>
      <div class="card-value">{{ account?.position_count ?? '--' }} <span class="unit">/ {{ account?.max_positions ?? 5 }}</span></div>
    </div>
    <div class="card">
      <div class="card-label">环境</div>
      <div class="card-value" :class="account?.testnet ? 'tag-test' : 'tag-live'">
        {{ account?.testnet ? '测试网' : '真实环境' }}
      </div>
    </div>
  </div>
</template>

<style scoped>
.card-row { display: flex; gap: 16px; flex-wrap: wrap; }
.card {
  flex: 1; min-width: 140px;
  background: #1a1f2e; border: 1px solid #2a3044;
  border-radius: 10px; padding: 18px 20px;
}
.card-label { font-size: 12px; color: #8896b0; margin-bottom: 8px; }
.card-value { font-size: 22px; font-weight: 700; color: #e8eaf0; }
.unit { font-size: 13px; color: #8896b0; font-weight: 400; }
.tag-test { color: #faad14; font-size: 16px; }
.tag-live { color: #52c41a; font-size: 16px; }
.profit { color: #52c41a; }
.loss   { color: #ff4d4f; }
.sub    { font-size: 11px; color: #6b7a99; font-weight: 400; }
.card-sub { font-size: 12px; margin-top: 5px; }
.muted  { color: #6b7a99; font-weight: 400; }
</style>
