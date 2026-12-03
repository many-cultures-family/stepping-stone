// 서술형 답변 검토 API (F-06, US-05, L3). 기준: REVIEW-PRIVACY-API.md 항목 1·2·3·5 (서버 backend/app/review.py).
// LLM 은 서버에서만 부른다.
// - 사용자 답변·제안 결정은 서버에 저장하지 않는다 (no-server-storage-user-input.md).
//   답변은 브라우저 보관소(utils/browserStore.js 가상 작성 입력값)에서 칸 id 로 짝지어 쓰고, 검토를 요청할 때 가린 답변만 본문으로 보낸다.
// - 서버는 제안 위치를 주지 않는다. 제안은 칸(form_field_id)에만 붙는다.
// - 작성 건마다 AI 검토는 5번까지다. 횟수는 서버가 세고(draft.review_count), 남은 횟수는 알려 주지 않는다.
//   다 쓰면 409 REVIEW_LIMIT_EXCEEDED 로만 알 수 있다.
// 공통 실패: 401 LOGIN_REQUIRED, 403 FORBIDDEN_DRAFT, 404 DRAFT_NOT_FOUND,
//            409 DRAFT_NOT_EDITABLE(status 가 수정이 아님) / DRAFT_STEP_INVALID(단계가 다름)
import { request } from './client.js'

/**
 * 검토 시작 POST /api/drafts/{id}/review:start (항목 1)
 * writing → review. 입력 항목을 확정한 작성 건만. 서버는 reviewed_at 을 비운다.
 * → { draft: { id, status: '수정', step: 'review' } }
 * 실패: 공통 + 409 FIELDS_NOT_CONFIRMED
 */
export function startReview(draftId) {
  return request(`/drafts/${draftId}/review:start`, { method: 'POST' })
}

/**
 * 검토 화면 정보 GET /api/drafts/{id}/review (항목 2)
 * → { fields: [{ id(form_field id), label, guide }] } — 서술형(long_text) 칸만, id 순.
 *   답변은 서버에 없으므로 주지 않는다. 화면이 칸 id 로 브라우저 보관 값과 짝짓는다.
 * 실패: 공통
 */
export function getReview(draftId) {
  return request(`/drafts/${draftId}/review`)
}

/**
 * 검토 요청 POST /api/drafts/{id}/review:request (항목 3, L3)
 * 본문 { answers: [{ form_field_id, masked_text, tokens }] }
 *   - 서술형 칸을 빠짐없이 한 번씩 보낸다 (빠지거나 겹치면 400 ANSWERS_INCOMPLETE)
 *   - 비워 둔 선택 칸(required false)도 빈 masked_text 로 보낸다. 서버가 L3 에서 뺀다. 빈 필수 칸은 400 ANSWER_EMPTY
 *     (AI-plan docs/decisions/l1-direction-and-optional-long-text.md 2절, 서버 반영은 t52)
 *   - masked_text: 개인정보를 가린 답변. tokens: masked_text 에 넣은 토큰 목록 ([전화번호1]·[가림1] 모양)
 * → { suggestions: [{ form_field_id, kind, suggested_text, explanation }] }
 *   kind: 맞춤법 · 문법 · 질문 의도 · 보충. suggested_text 는 맞춤법·문법만 있고 나머지는 null
 *   서버는 보낸 목록에 없는 토큰이 든 제안을 버린다(⑦). 제안 id 는 주지 않는다
 * 실패: 공통 + 400 INVALID_REVIEW_REQUEST(본문 모양·토큰 이름) / ANSWERS_INCOMPLETE(field_ids) / ANSWER_EMPTY(빈 필수 칸),
 *       404 FIELD_NOT_FOUND, 409 REVIEW_LIMIT_EXCEEDED(5번 다 씀),
 *       422 PII_REMAINING(field_ids, 가리지 않은 개인정보가 남음), 502 LLM_CALL_FAILED
 */
export function requestReview(draftId, answers) {
  return request(`/drafts/${draftId}/review:request`, { method: 'POST', body: { answers } })
}

/**
 * 최종 확인 POST /api/drafts/{id}:complete (항목 5, review → 성공 / 반려)
 * 완성 조건은 브라우저가 센 숫자만 보낸다 (값은 보내지 않는다).
 * 본문 { remaining_required, unacknowledged_mismatches, undecided_suggestions, undecided_privacy }
 * → { draft: { id, status: '성공' | '반려', step: 'review', reject_reason? } }
 *   숫자 4개가 모두 0이면 성공, 하나라도 0이 아니면 반려(CONDITION_UNMET)
 * 실패: 공통 + 409 REVIEW_NOT_DONE(검토 요청을 통과한 적 없음), 400 INVALID_COMPLETE_REQUEST
 */
export function finishReview(draftId, counts) {
  return request(`/drafts/${draftId}:complete`, { method: 'POST', body: counts })
}
