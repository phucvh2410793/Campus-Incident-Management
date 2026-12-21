/**
 * Task N6-NC9-01: Lưu nháp local theo người dùng có thời hạn (TTL)
 * - Cô lập tuyệt đối theo userId (cim_reporter_local_draft:<userId>).
 * - Tự động hết hạn sau TTL (mặc định 24 giờ) để tránh tồn đọng dữ liệu cũ.
 * - Tự động khôi phục sau khi refresh trình duyệt; tự động xóa khi gửi báo cáo hoặc đăng xuất.
 * - Không lưu tệp đính kèm nhị phân trong localStorage (chỉ lưu nội dung form).
 */

import type { DraftPayload, ServerDraft } from './reporter-experience-adapter.ts'

export const DEFAULT_LOCAL_DRAFT_TTL_MS = 24 * 60 * 60 * 1000 // 24 giờ

export interface LocalDraftRecord {
  owner_id: string
  saved_at: string
  expires_at: string
  payload: DraftPayload
  base?: Pick<ServerDraft, 'id' | 'version'> | null
}

export function draftFingerprint(payload: DraftPayload): string {
  return JSON.stringify([
    payload.category, payload.title, payload.building, payload.location_status ?? 'unknown',
    payload.location_detail, payload.description, payload.observed_at,
    Object.entries(payload.answers).sort(([a], [b]) => a.localeCompare(b)),
  ])
}

export function chooseDraft(local: LocalDraftRecord | null, server: ServerDraft | null) {
  if (!local) return 'server'
  if (!server) return local.base ? 'conflict' : 'local'
  if (draftFingerprint(local.payload) === draftFingerprint(server.payload)) return 'server'
  return local.base?.id === server.id && local.base.version === server.version ? 'local' : 'conflict'
}

interface StorageLike {
  getItem(key: string): string | null
  setItem(key: string, value: string): void
  removeItem(key: string): void
}

const memoryFallback = new Map<string, string>()

function getStorage(custom?: StorageLike): StorageLike {
  if (custom) return custom
  if (typeof window !== 'undefined' && window.localStorage) {
    return window.localStorage
  }
  return {
    getItem: (k) => memoryFallback.get(k) ?? null,
    setItem: (k, v) => {
      memoryFallback.set(k, v)
    },
    removeItem: (k) => {
      memoryFallback.delete(k)
    },
  }
}

export function localDraftKey(userId: string): string {
  return `cim_reporter_local_draft:${userId}`
}

export function saveLocalDraft(
  userId: string,
  payload: DraftPayload,
  options?: { ttlMs?: number; nowMs?: number; storage?: StorageLike; base?: LocalDraftRecord['base'] }
): LocalDraftRecord {
  const nowMs = options?.nowMs ?? Date.now()
  const ttlMs = options?.ttlMs ?? DEFAULT_LOCAL_DRAFT_TTL_MS
  const record: LocalDraftRecord = {
    owner_id: userId,
    saved_at: new Date(nowMs).toISOString(),
    expires_at: new Date(nowMs + ttlMs).toISOString(),
    payload: structuredClone(payload),
    base: options?.base,
  }
  const store = getStorage(options?.storage)
  try {
    store.setItem(localDraftKey(userId), JSON.stringify(record))
  } catch {
    // Bỏ qua nếu bộ nhớ trình duyệt đầy hoặc bị chặn
  }
  return record
}

export function loadLocalDraft(
  userId: string,
  options?: { nowMs?: number; storage?: StorageLike }
): LocalDraftRecord | null {
  const nowMs = options?.nowMs ?? Date.now()
  const store = getStorage(options?.storage)
  const raw = store.getItem(localDraftKey(userId))
  if (!raw) return null
  try {
    const parsed = JSON.parse(raw) as LocalDraftRecord
    if (!parsed || parsed.owner_id !== userId || !parsed.payload) {
      store.removeItem(localDraftKey(userId))
      return null
    }
    const exp = Date.parse(parsed.expires_at)
    if (!Number.isFinite(exp) || exp <= nowMs) {
      store.removeItem(localDraftKey(userId))
      return null
    }
    return parsed
  } catch {
    store.removeItem(localDraftKey(userId))
    return null
  }
}

export function clearLocalDraft(userId: string | null | undefined, options?: { storage?: StorageLike }): void {
  if (!userId) return
  const store = getStorage(options?.storage)
  try {
    store.removeItem(localDraftKey(userId))
  } catch {
    // Best effort
  }
}
