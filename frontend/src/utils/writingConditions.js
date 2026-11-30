// 완성 조건(R9) 중 가상 작성 화면 쪽 숫자 2개를 브라우저 보관 값으로 센다 (REVIEW-PRIVACY-API.md 항목 5 입력).
// 입력값은 서버에 없으므로(no-server-storage-user-input.md) 서버는 이 숫자가 맞는지 확인할 수 없다. 그래서 판정은
// 가상 작성 화면(WritingPage)과 똑같이 한다: 서명 칸은 빼고, 형식이 틀린 값은 불일치로 세지 않고,
// '그대로 둘게요'로 확인한 값(acks)은 그 값 그대로일 때만 확인된 것으로 본다.
import { isMismatch } from './priorMismatch.js'
import { formatError, isInput } from './writingLayout.js'

/**
 * fields: GET /api/drafts/{id}/form 의 fields · values·acks: 브라우저 보관 값 { [field_id]: 값 }
 * prior: 사전 정보 · rules: 불일치 규칙 (못 받았으면 null → 불일치는 세지 않는다, 가상 작성 화면과 같음)
 * → { remaining_required, unacknowledged_mismatches }
 */
export function countWritingConditions(fields, values = {}, acks = {}, prior = {}, rules = null) {
  let remaining = 0
  let mismatches = 0
  for (const f of fields.filter(isInput)) {
    const v = values[f.field_id]
    const trimmed = v?.trim()
    if (f.required && !trimmed) remaining += 1
    if (formatError(f, trimmed) || !isMismatch(f, v, prior, rules)) continue
    if (!(f.field_id in acks && acks[f.field_id] === v)) mismatches += 1
  }
  return { remaining_required: remaining, unacknowledged_mismatches: mismatches }
}
