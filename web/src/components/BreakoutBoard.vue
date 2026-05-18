<script setup>
defineProps({ breakout: Object })
</script>

<template>
  <div class="section">
    <div class="section-title">突破品种</div>
    <div v-if="!breakout" class="empty">加载中...</div>
    <div v-else-if="!breakout.data?.length" class="empty">本轮无突破品种</div>
    <div v-else class="signal-table-wrap">
      <table class="signal-table">
        <thead>
          <tr>
            <th>品种</th><th>方向</th><th>量能倍数</th><th>NFR</th><th>24h 涨跌</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="b in breakout.data" :key="b.symbol">
            <td class="sym">{{ b.symbol }}</td>
            <td>
              <span :class="b.direction === 'LONG' ? 'long' : 'short'">
                {{ b.direction === 'LONG' ? '▲ LONG' : '▼ SHORT' }}
              </span>
            </td>
            <td class="neutral">{{ b.spike_ratio }}x</td>
            <td :class="b.nfr >= 0.5 ? 'long' : 'short'">
              {{ (b.nfr * 100).toFixed(1) }}%
            </td>
            <td :class="b.price_change_pct >= 0 ? 'long' : 'short'">
              {{ b.price_change_pct >= 0 ? '+' : '' }}{{ b.price_change_pct?.toFixed(2) }}%
            </td>
          </tr>
        </tbody>
      </table>
      <div v-if="breakout.updated_at" class="updated-at">更新于 {{ breakout.updated_at }}</div>
    </div>
  </div>
</template>

<style scoped>
.section { margin-top: 24px; }
.section-title { font-size: 15px; font-weight: 600; color: #a0aec0; margin-bottom: 12px; letter-spacing: .5px; }
.empty { color: #555; font-size: 14px; padding: 16px 0; }
.signal-table-wrap { overflow-x: auto; }
.signal-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.signal-table th { text-align: left; padding: 8px 12px; color: #6b7a99; border-bottom: 1px solid #2a3044; font-weight: 500; }
.signal-table td { padding: 9px 12px; border-bottom: 1px solid #1e2438; color: #d0d8e8; }
.signal-table tr:last-child td { border-bottom: none; }
.sym  { font-weight: 600; color: #7eb8f7; }
.long { color: #52c41a; font-weight: 600; }
.short { color: #ff4d4f; font-weight: 600; }
.neutral { color: #d0d8e8; }
.updated-at { font-size: 11px; color: #6b7a99; margin-top: 8px; text-align: right; }
</style>
