<template>
  <section class="wf-panel" data-testid="hazard-handover-panel">
    <header class="wf-panel-head">
      <div>
        <h3>隐患点保护交割 · 凭单办理与保护对象</h3>
        <p class="wf-hint">
          隐患点使用搬迁完成确认出具的《隐患点保护交割凭单》办理保护对象交割：
          只退掉凭单登记确认的范围；没有真实安置去向、仍在途中的家庭继续留在册并注明原因。
        </p>
      </div>
      <button class="btn" type="button" data-testid="protection-panel-refresh" :disabled="loading" @click="load">
        {{ loading ? '刷新中…' : '刷新保护对象' }}
      </button>
    </header>

    <p v-if="loadError" class="wf-banner err" role="alert">{{ loadError }}</p>

    <h4 class="wf-subhead">同一笔隐患点保护交割凭单（搬迁侧出具，两边共用）</h4>
    <div v-if="!vouchers.length && !loading" class="wf-empty" data-testid="no-voucher">
      暂无交割凭单。请先在「避让搬迁」工作台对 MV-632 发起完成确认，凭单会同步到本隐患点工作台。
    </div>

    <article v-for="v in vouchers" :key="v.凭单编号" class="wf-card wf-voucher-card"
             :data-testid="`voucher-card-${v.凭单编号}`">
      <div class="wf-card-head">
        <div class="wf-title-line">
          <span class="wf-code" :data-testid="`voucher-no-${v.凭单编号}`">{{ v.凭单编号 }}</span>
          <span class="wf-chip" :class="v.状态 === '已交割' ? 'ok' : 'warn'" data-testid="voucher-status">
            {{ v.状态 }}
          </span>
          <strong>{{ v.凭单类型 }}</strong>
        </div>
        <div class="wf-meta-line">
          <span>批次：<b>{{ v.批次编号 }}</b></span>
          <span>隐患点：<b>{{ v.隐患点编号 }}</b></span>
          <span>出具时间：{{ v.出具时间 }}</span>
          <span v-if="v.交割时间">交割时间：{{ v.交割时间 }}（{{ v.交割经办人 }}）</span>
        </div>
      </div>

      <div class="table-scroll wf-table-scroll">
        <table class="data-table wf-scope-table">
          <thead>
            <tr><th>凭单登记住户</th><th>户主</th><th>登记安置地点（冻结）</th><th>原回执</th><th>签收时间</th></tr>
          </thead>
          <tbody>
            <tr v-for="s in v.登记范围" :key="s.家庭编号" :data-testid="`voucher-scope-${s.家庭编号}`">
              <td><b>{{ s.家庭编号 }}</b></td>
              <td>{{ s.户主 ?? '—' }}</td>
              <td class="wf-location">{{ s.安置地点 }}</td>
              <td>{{ s.签收回执编号 || '—' }}</td>
              <td>{{ s.签收时间 || '—' }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <p class="wf-freeze">{{ v.冻结说明 || '凭单登记范围一经出具即冻结，后续补到家庭另开新凭单。' }}</p>
      <p v-if="v.交割说明" class="wf-muted" data-testid="voucher-delivery-note">交割说明：{{ v.交割说明 }}</p>

      <div v-if="v.留册家庭 && v.留册家庭.length" class="wf-remain">
        <span class="wf-label">本笔凭单未退、仍留在册的家庭及原因：</span>
        <ul>
          <li v-for="r in v.留册家庭" :key="r.家庭编号" :data-testid="`voucher-remain-${r.家庭编号}`">
            <b>{{ r.家庭编号 }}</b>：{{ r.原因 }}
          </li>
        </ul>
      </div>

      <p v-if="messages[v.凭单编号]" class="wf-message"
         :class="messages[v.凭单编号].kind" :data-testid="`handover-message-${v.凭单编号}`">
        {{ messages[v.凭单编号].text }}
      </p>

      <div class="wf-actions">
        <button v-if="v.状态 !== '已交割'" class="btn primary" type="button"
                :data-testid="`handover-${v.凭单编号}`"
                :disabled="busyVoucher === v.凭单编号"
                @click="doHandover(v)">
          {{ busyVoucher === v.凭单编号 ? '交割办理中…' : '办理保护交割' }}
        </button>
        <button v-else class="btn" type="button"
                :data-testid="`handover-replay-${v.凭单编号}`"
                :disabled="busyVoucher === v.凭单编号"
                @click="doHandover(v)">
          再次核验交割（幂等认回原时间）
        </button>
      </div>
    </article>

    <h4 class="wf-subhead">隐患点保护对象责任册（用关联家庭单更新，避免与安置确认矛盾）</h4>
    <div v-for="item in overviewItems" :key="item.id" class="wf-card"
         :data-testid="`protection-board-${item.隐患点编号}`">
      <div class="wf-card-head">
        <div class="wf-title-line">
          <span class="wf-code">{{ item.隐患点编号 }}</span>
          <strong>{{ item.地理位置 }}</strong>
        </div>
        <div class="wf-meta-line">
          <span class="wf-chip ok">已解除 {{ item.已解除户数 }} 户</span>
          <span class="wf-chip warn">在册保护 {{ item.在册户数 }} 户</span>
        </div>
      </div>
      <div class="table-scroll wf-table-scroll">
        <table class="data-table">
          <thead>
            <tr><th>家庭编号</th><th>户主</th><th>当前保护责任</th><th>交割凭单</th><th>交割时间</th><th>安置去向</th></tr>
          </thead>
          <tbody>
            <tr v-for="o in item.保护对象" :key="o.家庭编号" :data-testid="`protection-object-${o.家庭编号}`">
              <td><b>{{ o.家庭编号 }}</b></td>
              <td>{{ o.户主 ?? '—' }}</td>
              <td>
                <span class="wf-chip" :class="o.保护状态 === '已交割解除' ? 'ok' : 'warn'">{{ o.保护状态 }}</span>
                <div class="wf-muted">{{ o.保护责任 }}</div>
              </td>
              <td>{{ o.交割凭单 || '—' }}</td>
              <td>{{ o.交割时间 || '—' }}</td>
              <td class="wf-location">{{ o.安置去向 ?? '—' }}</td>
            </tr>
            <tr v-if="!item.保护对象.length">
              <td colspan="6" class="empty-state">该隐患点暂无关联家庭单保护对象</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'

import {
  handoverProtection,
  protectionOverview,
  type HandoverVoucher,
  type ProtectionOverviewItem,
} from '@/api/backend-service'

const emit = defineEmits<{ (e: 'changed'): void }>()

type Message = { kind: 'ok' | 'warn' | 'err'; text: string }

const loading = ref(false)
const loadError = ref('')
const overviewItems = ref<ProtectionOverviewItem[]>([])
const busyVoucher = ref('')
const messages = reactive<Record<string, Message>>({})

const vouchers = computed<HandoverVoucher[]>(() =>
  overviewItems.value.flatMap((item) => item.凭单),
)

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const result = await protectionOverview()
    overviewItems.value = result.items ?? []
  } catch (error) {
    loadError.value = error instanceof Error ? error.message : '保护对象读取失败'
  } finally {
    loading.value = false
  }
}

function hazardIdOf(voucher: HandoverVoucher): number | undefined {
  return overviewItems.value.find((item) => item.隐患点编号 === voucher.隐患点编号)?.id
}

async function doHandover(voucher: HandoverVoucher) {
  const hazardId = hazardIdOf(voucher)
  if (hazardId === undefined) {
    messages[voucher.凭单编号] = { kind: 'err', text: `找不到凭单 ${voucher.凭单编号} 关联的隐患点档案` }
    return
  }
  busyVoucher.value = voucher.凭单编号
  delete messages[voucher.凭单编号]
  try {
    const result = await handoverProtection(hazardId, { voucher_no: voucher.凭单编号 })
    if (!result.ok) {
      messages[voucher.凭单编号] = { kind: 'err', text: result.message || '保护交割未办理' }
      return
    }
    messages[voucher.凭单编号] = {
      kind: result.replayed ? 'warn' : 'ok',
      text: result.replayed ? `重复办理已认回原交割记录：${result.message}` : result.message,
    }
    await load()
    emit('changed')
  } catch (error) {
    messages[voucher.凭单编号] = {
      kind: 'err',
      text: error instanceof Error ? error.message : '保护交割请求失败',
    }
  } finally {
    busyVoucher.value = ''
  }
}

onMounted(load)
</script>
