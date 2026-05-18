<script setup>
import { computed } from 'vue'

const props = defineProps({ signals: Object })

const longs  = computed(() => props.signals?.data?.filter(s => s.signal === 'LONG')  ?? [])
const shorts = computed(() => props.signals?.data?.filter(s => s.signal === 'SHORT') ?? [])
const cached = computed(() => props.signals?.cached)
</script>

<template>
  <div class="section">
    <div class="section-title">
      信号看板
      <span v-if="cached" class="cache-badge">缓存</span>
    </div>
    <div v-if="!signals" class="empty">加载中...</div>
    <div v-else-if="!longs.length && !shorts.length" class="empty">当前无 LONG / SHORT 信号</div>
    <div v-else class="signal-table-wrap">
      <table class="signal-table">
        <thead>
          <tr>
            <th>品种</th><th>方向</th><th>MFI</th><th>净买量比</th><th>RSI</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="s in [...longs, ...shorts]" :key="s.symbol">
            <td class="sym">{{ s.symbol }}</td>
            <td>
              <span :class="s.signal === 'LONG' ? 'long' : 'short'">
                {{ s.signal === 'LONG' ? '▲ LONG' : '▼ SHORT' }}
              </span>
            </td>
            <td :class="mfiClass(s.mfi)">{{ s.mfi?.toFixed(1) ?? '--' }}</td>
            <td :class="flowClass(s.net_flow_ratio)">
              {{ s.net_flow_ratio != null ? (s.net_flow_ratio * 100).toFixed(1) + '%' : '--' }}
            </td>
            <td :class="rsiClass(s.rsi)">{{ s.rsi?.toFixed(1) ?? '--' }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<script>
export default {
  methods: {
    mfiClass(v) {
      if (v == null) return ''
      if (v >= 70) return 'hot'
      if (v <= 30) return 'cold'
      return 'neutral'
    },
    flowClass(v) {
      if (v == null) return ''
      return v >= 0.5 ? 'long' : 'short'
    },
    rsiClass(v) {
      if (v == null) return ''
      if (v >= 70) return 'hot'
      if (v <= 30) return 'cold'
      return 'neutral'
    },
  },
}
</script>

<style scoped>
.section { margin-top: 24px; }
.section-title { font-size: 15px; font-weight: 600; color: #a0aec0; margin-bottom: 12px; letter-spacing: .5px; }
.cache-badge { font-size: 11px; background: #2a3044; color: #6b7a99; border-radius: 4px; padding: 1px 6px; margin-left: 8px; vertical-align: middle; }
.empty { color: #555; font-size: 14px; padding: 16px 0; }
.signal-table-wrap { overflow-x: auto; }
.signal-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.signal-table th { text-align: left; padding: 8px 12px; color: #6b7a99; border-bottom: 1px solid #2a3044; font-weight: 500; }
.signal-table td { padding: 9px 12px; border-bottom: 1px solid #1e2438; color: #d0d8e8; }
.signal-table tr:last-child td { border-bottom: none; }
.sym  { font-weight: 600; color: #7eb8f7; }
.long { color: #52c41a; font-weight: 600; }
.short { color: #ff4d4f; font-weight: 600; }
.hot  { color: #fa8c16; }
.cold { color: #40a9ff; }
.neutral { color: #d0d8e8; }
</style>
