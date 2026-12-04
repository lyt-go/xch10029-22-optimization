<template>
  <section class="wf-panel" data-testid="relocation-workflow-panel">
    <header class="wf-panel-head">
      <div>
        <h3>搬迁完成办理 · 签收确认与回包恢复</h3>
        <p class="wf-hint">
          按家庭单核对实际签收；完成确认幂等办理；提交回包断开后可在此继续原申请，
          重复确认只认回先前一份结果与原时间，并取得同一笔隐患点保护交割凭单。
        </p>
      </div>
      <button class="btn" type="button" data-testid="relocation-panel-refresh" :disabled="loading" @click="refreshAll">
        {{ loading ? '刷新中…' : '刷新签收与确认' }}
      </button>
    </header>

    <article
      v-for="batch in batches()"
      :key="String(batch.id)"
      class="wf-card"
      :data-testid="`mv-batch-${batchCode(batch)}`"
    >
      <div class="wf-card-head">
        <div class="wf-title-line">
          <span class="wf-code" data-testid="batch-code">{{ batchCode(batch) }}</span>
          <strong>{{ text(batch['批次名称']) || '搬迁批次' }}</strong>
          <span class="wf-chip" :class="batch.status === '已安置' ? 'ok' : 'warn'">{{ batch.status }}</span>
        </div>
        <div class="wf-meta-line">
          <span>关联隐患点：<b>{{ text(batch['隐患点']) }}</b></span>
          <span>安置经办人：{{ text(batch['负责人']) }}</span>
          <span>{{ text(batch['搬迁进度']) }}</span>
        </div>
      </div>

      <div v-if="dropFlags[Number(batch.id)]" class="wf-banner warn" data-testid="drop-banner">
        <b>提交回包中断：</b>
        上次完成确认的响应未收到，但服务端可能已经办理并落库。请点击
        <button class="link" type="button" :data-testid="`resume-btn-${batch.id}`" @click="submitConfirm(batch, true)">继续恢复确认</button>
        ，系统将认回先前办理的一份结果与原时间，不会重复出具凭单。
      </div>

      <p v-if="messages[Number(batch.id)]" class="wf-message" :class="messages[Number(batch.id)]!.kind"
         :data-testid="`batch-message-${batch.id}`">
        {{ messages[Number(batch.id)]!.text }}
      </p>

      <h4 class="wf-subhead">家庭单与实际签收（刷新后可查）</h4>
      <div class="table-scroll wf-table-scroll">
        <table class="data-table wf-family-table" :data-testid="`family-table-${batch.id}`">
          <thead>
            <tr>
              <th>家庭编号</th><th>户主</th><th>签收状态</th><th>到达</th>
              <th>安置地点（真实去向）</th><th>原回执 / 签收时间</th><th>跟进说明</th><th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="f in familiesOf(batch)" :key="f.家庭编号" :data-testid="`family-row-${f.家庭编号}`">
              <td><b>{{ f.家庭编号 }}</b></td>
              <td>{{ f.户主 ?? '—' }}</td>
              <td><span class="wf-chip" :class="familyChipClass(f.签收状态)">{{ f.签收状态 }}</span></td>
              <td>{{ f.到达状态 ?? '—' }}</td>
              <td class="wf-location">{{ f.安置地点 || '—' }}</td>
              <td>
                <template v-if="f.签收回执编号">
                  <div>{{ f.签收回执编号 }}</div>
                  <div class="wf-muted">{{ f.签收时间 }}</div>
                  <div class="wf-muted">经办人：{{ f.签收经办人 ?? '—' }}</div>
                </template>
                <span v-else class="wf-muted">暂无回执</span>
              </td>
              <td class="wf-muted">{{ f.跟进说明 ?? '—' }}</td>
              <td class="row-actions">
                <template v-if="isSigned(f)">
                  <span class="wf-chip ok">已接续签收</span>
                </template>
                <template v-else>
                  <button class="link" type="button"
                          :data-testid="`sign-open-${f.家庭编号}`"
                          @click="openSignForm(f)">补登签收</button>
                  <div v-if="signForm(f.家庭编号).open" class="wf-sign-form">
                    <label>
                      <span>签收时间（留空取当前）</span>
                      <input v-model="signForm(f.家庭编号).time"
                             :data-testid="`sign-time-${f.家庭编号}`" placeholder="2026-12-04 19:05:00" />
                    </label>
                    <label>
                      <span>安置地点</span>
                      <input v-model="signForm(f.家庭编号).location"
                             :data-testid="`sign-location-${f.家庭编号}`" />
                    </label>
                    <p v-if="signForm(f.家庭编号).error" class="error-text">{{ signForm(f.家庭编号).error }}</p>
                    <div class="wf-form-actions">
                      <button class="btn primary" type="button"
                              :data-testid="`sign-submit-${f.家庭编号}`"
                              :disabled="signForm(f.家庭编号).busy"
                              @click="submitSign(batch, f.家庭编号)">
                        {{ signForm(f.家庭编号).busy ? '提交中…' : '确认补登' }}
                      </button>
                      <button class="btn ghost" type="button" @click="closeSignForm(f.家庭编号)">取消</button>
                    </div>
                  </div>
                </template>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <h4 class="wf-subhead">完成确认记录与同一笔交割凭单</h4>
      <div v-if="!stateOf(Number(batch.id))?.确认记录.length" class="wf-empty" data-testid="no-confirmation">
        尚未发起完成确认。HH-331 已有签收可直接办理；HH-332 在途，不会被纳入本次确认范围。
      </div>
      <div v-for="conf in stateOf(Number(batch.id))?.确认记录 ?? []" :key="conf.确认编号"
           class="wf-receipt" :data-testid="`confirmation-${conf.确认编号}`">
        <div class="wf-receipt-head">
          <span class="wf-code">{{ conf.确认编号 }}</span>
          <span class="wf-chip" :class="conf.交割状态 === '已交割' ? 'ok' : 'warn'">
            凭单{{ conf.交割状态 }}
          </span>
          <span class="wf-muted">确认时间（原时间）：<b>{{ conf.确认时间 }}</b></span>
          <span class="wf-muted">经办人：{{ conf.经办人 }}</span>
        </div>
        <div class="wf-receipt-body">
          <div>
            <span class="wf-label">确认范围：</span>
            <span v-for="code in conf.确认范围" :key="code" class="wf-chip mini ok">{{ code }}</span>
          </div>
          <div>
            <span class="wf-label">原回执：</span>
            <span v-for="r in conf.签收回执" :key="r.家庭编号" class="wf-receipt-line">
              {{ r.家庭编号 }} · {{ r.回执编号 }} · {{ r.签收时间 }} · {{ r.安置地点 }}
            </span>
          </div>
          <div>
            <span class="wf-label">保护交割凭单：</span>
            <b>{{ conf.凭单编号 }}</b>
            <span v-if="conf.交割时间" class="wf-muted"> · 隐患点交割时间 {{ conf.交割时间 }}</span>
          </div>
        </div>
      </div>

      <div v-if="stateOf(Number(batch.id))?.凭单.length" class="wf-voucher-list">
        <div v-for="v in stateOf(Number(batch.id))?.凭单 ?? []" :key="v.凭单编号"
             class="wf-voucher" :data-testid="`voucher-ref-${v.凭单编号}`">
          <div class="wf-receipt-head">
            <span class="wf-code">{{ v.凭单编号 }}</span>
            <span class="wf-chip" :class="v.状态 === '已交割' ? 'ok' : 'warn'">{{ v.状态 }}</span>
            <span class="wf-muted">出具 {{ v.出具时间 }}</span>
            <span v-if="v.交割时间" class="wf-muted">交割 {{ v.交割时间 }}（{{ v.交割经办人 }}）</span>
          </div>
          <div class="wf-muted">登记范围已冻结：</div>
          <ul class="wf-scope">
            <li v-for="s in v.登记范围" :key="s.家庭编号">
              {{ s.家庭编号 }}（{{ s.户主 }}）｜{{ s.安置地点 }}｜回执 {{ s.签收回执编号 }}@{{ s.签收时间 }}
            </li>
          </ul>
          <p v-if="v.交割说明" class="wf-muted">交割说明：{{ v.交割说明 }}</p>
        </div>
      </div>

      <div class="wf-actions">
        <button class="btn primary" type="button"
                :data-testid="batchCode(batch) === 'MV-632' ? 'mv632-confirm' : `confirm-btn-${batch.id}`"
                :disabled="busy[Number(batch.id)] || loading"
                @click="submitConfirm(batch, false)">
          {{ busy[Number(batch.id)] ? '提交中…' : '发起完成确认' }}
        </button>
        <button class="btn" type="button"
                :data-testid="batchCode(batch) === 'MV-632' ? 'mv632-resume' : `resume-existing-${batch.id}`"
                :disabled="busy[Number(batch.id)] || loading"
                @click="submitConfirm(batch, true)">
          继续恢复确认（认回原结果）
        </button>
        <button class="btn ghost" type="button"
                :data-testid="batchCode(batch) === 'MV-632' ? 'mv632-refresh' : `refresh-sign-${batch.id}`"
                :disabled="loading"
                @click="refreshBatch(batch)">
          从搬迁列表刷新实际签收
        </button>
      </div>
    </article>

    <p v-if="!batches().length" class="wf-empty" data-testid="no-batch">当前搬迁列表中没有带家庭单的完成确认批次（如 MV-632）。</p>
  </section>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref, watch } from 'vue'

import {
  confirmCompletion,
  getCompletion,
  resumeCompletion,
  signFamilyOrder,
  type CompletionState,
  type FamilyOrder,
} from '@/api/backend-service'
import type { EntryRow } from '@/data/types'

type EntryRowLike = EntryRow

const props = defineProps<{ rows: EntryRowLike[] }>()
const emit = defineEmits<{ (e: 'changed'): void }>()

type Message = { kind: 'ok' | 'warn' | 'err'; text: string }
type SignForm = { open: boolean; busy: boolean; time: string; location: string; error: string }

const loading = ref(false)
const states = reactive<Record<number, CompletionState>>({})
const messages = reactive<Record<number, Message>>({})
const busy = reactive<Record<number, boolean>>({})
const dropFlags = reactive<Record<number, boolean>>({})
const requestIds = reactive<Record<number, string>>({})
const signForms = reactive<Record<string, SignForm>>({})

function text(value: unknown): string {
  return value === undefined || value === null ? '' : String(value)
}

function batchCode(row: EntryRowLike): string {
  return String(row['搬迁编号'] ?? '').trim()
}

function batches(): EntryRowLike[] {
  return props.rows.filter(
    (row) => Boolean(batchCode(row)) || Array.isArray(row['家庭单']),
  )
}

function familiesOf(row: EntryRowLike): FamilyOrder[] {
  const value = row['家庭单']
  return Array.isArray(value) ? (value as FamilyOrder[]) : []
}

function stateOf(id: number): CompletionState | undefined {
  return states[id]
}

function isSigned(f: FamilyOrder): boolean {
  return f.签收状态 === '已签收' && Boolean(f.签收时间) && Boolean(f.安置地点)
}

function familyChipClass(status: string): string {
  if (status === '已签收') return 'ok'
  if (status === '途中' || status === '在途') return 'warn'
  return ''
}

function cleanLocation(raw: string): string {
  return raw.replace(/[（(][^（）()]*计划[^（）()]*[）)]/g, '').trim()
}

function signForm(code: string): SignForm {
  if (!signForms[code]) {
    signForms[code] = { open: false, busy: false, time: '', location: '', error: '' }
  }
  return signForms[code]
}

function openSignForm(f: FamilyOrder) {
  const form = signForm(f.家庭编号)
  form.open = true
  form.error = ''
  form.time = ''
  form.location = cleanLocation(f.安置地点 ?? '')
}

function closeSignForm(code: string) {
  const form = signForm(code)
  if (form) form.open = false
}

function newRequestId(id: number): string {
  if (!requestIds[id]) {
    const uuid = typeof crypto !== 'undefined' && 'randomUUID' in crypto
      ? crypto.randomUUID()
      : `req-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
    requestIds[id] = uuid
  }
  return requestIds[id]
}

async function loadAll() {
  loading.value = true
  try {
    await Promise.all(
      batches().map(async (row) => {
        const id = Number(row.id)
        try {
          states[id] = await getCompletion(id)
        } catch (error) {
          messages[id] = {
            kind: 'err',
            text: error instanceof Error ? error.message : '完成状态读取失败',
          }
        }
      }),
    )
  } finally {
    loading.value = false
  }
}

async function refreshBatch(row: EntryRowLike) {
  await loadAll()
  emit('changed')
}

async function refreshAll() {
  await loadAll()
  emit('changed')
}

async function submitConfirm(row: EntryRowLike, resume: boolean) {
  const id = Number(row.id)
  if (busy[id]) return
  busy[id] = true
  delete messages[id]
  try {
    const requestId = newRequestId(id)
    const result = resume
      ? await resumeCompletion(id, { request_id: requestId })
      : await confirmCompletion(id, { request_id: requestId })
    if (!result.ok) {
      messages[id] = { kind: 'err', text: result.message || '完成确认未办理' }
      return
    }
    dropFlags[id] = false
    messages[id] = {
      kind: result.replayed ? 'warn' : 'ok',
      text: result.replayed ? `已认回先前办理结果：${result.message}` : result.message,
    }
    await loadAll()
    emit('changed')
  } catch (error) {
    // 典型场景：请求已到服务端并提交，但回包在断开的连接上丢失。
    dropFlags[id] = true
    messages[id] = {
      kind: 'warn',
      text: `提交回包中断：${error instanceof Error ? error.message : '网络异常'}。请点击“继续恢复确认”接续原申请。`,
    }
  } finally {
    busy[id] = false
  }
}

async function submitSign(row: EntryRowLike, code: string) {
  const id = Number(row.id)
  const form = signForm(code)
  if (form.busy) return
  if (!form.location.trim()) {
    form.error = '请填写真实安置地点后再补登签收'
    return
  }
  form.busy = true
  form.error = ''
  try {
    const result = await signFamilyOrder(id, code, {
      signed_at: form.time.trim() || undefined,
      location: form.location.trim(),
    })
    if (!result.ok) {
      form.error = result.message || '补登签收失败'
      return
    }
    form.open = false
    messages[id] = { kind: result.replayed ? 'warn' : 'ok', text: result.message }
    await loadAll()
    emit('changed')
  } catch (error) {
    form.error = error instanceof Error ? error.message : '补登签收失败'
  } finally {
    form.busy = false
  }
}

onMounted(loadAll)
watch(() => props.rows, () => void loadAll())
</script>
