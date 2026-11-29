// 서술형 답변 검토 화면의 데이터와 상태 (F-06 + F-07).
// reviewStatus: 'idle' · 'checking'(개인정보 감지 중) · 'privacy'(사용자 결정 기다림) · 'loading'(L3 검토 중) · 'done' · 'error'
// R7: 감지된 개인정보를 사용자가 모두 정하기 전에는 requestReview(L3)를 부르지 않는다.
//     흐름: AI 검토 받기 → 브라우저 감지(서버 규칙) → (결정할 것이 있으면) 모달 → 결정 반영 → requestReview
// F-07 감지·결정은 브라우저에서만 한다. 서버에는 규칙만 받아 오고(GET /api/privacy-rules), 감지 결과·결정은 보내지 않는다
// (REVIEW-PRIVACY-API.md "F-07은 브라우저에서 한다").
// F-06 검토(api/review.js, REVIEW-PRIVACY-API.md 항목 2·3):
// - 서버는 서술형 칸 목록(id·label·guide)만 준다. 답변은 가상 작성 화면이 브라우저에 둔 값(loadDraftInput)을 칸 id 로 짝짓는다
// - 검토를 요청할 때 서술형 칸을 모두 { form_field_id, masked_text, tokens } 로 보낸다.
//   감지된 개인정보는 '유지'면 [종류N], '검토 제외'면 [가림N] 토큰으로 바꿔 보낸다 (utils/privacyDetect.js tokenizeAnswers).
//   토큰 ↔ 원래 값 대응표는 이 훅의 메모리에만 두고, 받은 제안 속 토큰을 원래 값으로 되돌려 보여 준다
// - 서버는 제안 위치·id 를 주지 않는다. 제안은 칸에만 붙고, id 는 화면이 만든다
// - 작성 건마다 5번까지 받을 수 있다. 서버가 남은 횟수를 주지 않으므로 409 REVIEW_LIMIT_EXCEEDED 를 받으면 그때 막는다
// - 제안 반영 여부는 서버에 저장하지 않는다. 화면(AnswerReviewPage)이 들고 있다가 완성하기 때 미결정 수만 보낸다
// 완성하기(항목 5 POST .../:complete): R9 조건 4개를 브라우저가 센 숫자로 보낸다.
// - 필수 칸·불일치 수는 가상 작성 칸 정보(GET .../form)와 브라우저 보관 값으로 센다 (utils/writingConditions.js)
// - 숫자가 하나라도 0이 아니면 서버는 작성 건을 '반려'로 끝낸다(되돌릴 수 없음). 그래서 화면이 모두 0일 때만 부른다
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { getPrivacyRules } from '../api/privacy.js'
import { getPriorInfo } from '../api/priorInfo.js'
import { finishReview, getReview, requestReview } from '../api/review.js'
import { getForm, getPriorInfoRules } from '../api/writing.js'
import { loadDraftInput } from '../utils/browserStore.js'
import { applyDecisions, compileRules, detectInAnswers, restoreTokens, tokenizeAnswers } from '../utils/privacyDetect.js'
import { countWritingConditions } from '../utils/writingConditions.js'

const undecided = (detections) => detections.filter((d) => !d.decision)

/** 서버 칸 목록 + 브라우저 보관 답변 → [{ id, label, guide, value }] */
function withSavedValues(fields, draftId) {
  const values = loadDraftInput(draftId)?.values ?? {}
  return fields.map((f) => ({ id: f.id, label: f.label, guide: f.guide, value: values[String(f.id)] ?? '' }))
}

/**
 * 서버 제안을 화면용으로 바꾼다. 서버는 id 를 주지 않으므로 받은 순서로 만들고,
 * 고친 문장·설명 속 토큰([전화번호1]·[가림1])은 그 칸의 대응표로 원래 값을 되돌린다
 */
function forScreen(suggestions, tokenMap) {
  return suggestions.map((s, i) => {
    const map = tokenMap[s.form_field_id]
    return {
      ...s,
      id: `${s.form_field_id}-${i}`,
      suggested_text: restoreTokens(s.suggested_text, map),
      explanation: restoreTokens(s.explanation, map),
      decision: '미결정',
    }
  })
}

export function useAnswerReview(draftId) {
  const [answers, setAnswers] = useState([])
  const [suggestions, setSuggestions] = useState([])
  const [detections, setDetections] = useState([])
  const [reviewStatus, setReviewStatus] = useState('idle')
  const [errorCode, setErrorCode] = useState(null)
  const [privacyError, setPrivacyError] = useState(null)
  // 422 PII_REMAINING 이 가리킨 칸 id (서버는 걸린 글자·위치는 주지 않는다)
  const [errorFieldIds, setErrorFieldIds] = useState([])
  const [loaded, setLoaded] = useState(false)
  // 이 작성 건의 검토 횟수(5번)를 다 썼는지. 서버가 409 REVIEW_LIMIT_EXCEEDED 를 줄 때만 안다
  const [limitReached, setLimitReached] = useState(false)
  // 완성 조건을 셀 가상 작성 정보 { fields, values, acks, prior, rules }. 화면을 열 때 한 번 읽는다
  const [writing, setWriting] = useState(null)
  // 컴파일한 감지 규칙. 화면을 열 때 한 번 받는다 (REVIEW-PRIVACY-API.md 항목 4 '화면이 쓰는 곳')
  const rules = useRef(null)
  // 모달을 닫으면 검토 요청 전 상태(처음이면 idle, 이미 검토했으면 done)로 돌아간다
  const statusBeforeRequest = useRef('idle')

  useEffect(() => {
    let alive = true
    // 규칙을 못 받으면 개인정보를 찾을 수 없으므로 검토도 시작하지 않는다
    // 가상 작성 칸 정보(form)는 완성 조건을 세는 데 쓴다. 사전 정보·불일치 규칙을 못 읽으면 가상 작성 화면처럼 불일치만 세지 않는다
    Promise.all([
      getReview(draftId),
      getPrivacyRules(),
      getForm(draftId),
      getPriorInfo().catch(() => ({})),
      getPriorInfoRules().catch(() => null),
    ])
      .then(([data, privacy, form, prior, priorRules]) => {
        if (!alive) return
        rules.current = compileRules(privacy.rules)
        const saved = loadDraftInput(draftId)
        setWriting({ fields: form.fields ?? [], values: saved?.values ?? {}, acks: saved?.acks ?? {}, prior: prior ?? {}, rules: priorRules })
        setAnswers(withSavedValues(data.fields ?? [], draftId))
        setLoaded(true)
      })
      .catch((e) => {
        if (!alive) return
        setErrorCode(e.code ?? null)
        setReviewStatus('error')
        setLoaded(true)
      })
    return () => {
      alive = false
    }
  }, [draftId])

  // L3 검토. 이 함수는 결정 전 개인정보가 없을 때만 불린다 (아래 request·confirmPrivacy)
  // 상태 갱신 전에 불리므로 보낼 답변·감지를 인자로 받는다
  const runReview = useCallback(
    async (currentAnswers, currentDetections) => {
      setReviewStatus('loading')
      // 대응표는 이 함수 안에서만 쓰고 버린다 (서버에 보내지 않음)
      const { body, tokenMap } = tokenizeAnswers(currentAnswers, currentDetections)
      try {
        const data = await requestReview(draftId, body)
        setSuggestions(forScreen(data.suggestions ?? [], tokenMap))
        setReviewStatus('done')
      } catch (e) {
        if (e.code === 'REVIEW_LIMIT_EXCEEDED') setLimitReached(true)
        setErrorFieldIds(e.code === 'PII_REMAINING' ? (e.fieldIds ?? []) : [])
        setErrorCode(e.code ?? null)
        setReviewStatus('error')
      }
    },
    [draftId],
  )

  const request = useCallback(async () => {
    setReviewStatus((prev) => {
      statusBeforeRequest.current = prev === 'done' ? 'done' : 'idle'
      return 'checking'
    })
    setErrorCode(null)
    setErrorFieldIds([])
    setPrivacyError(null)
    // 지금 답변을 다시 훑는다. 답변이 안 바뀐 곳은 예전 결정을 이어 쓴다
    const found = detectInAnswers(answers, rules.current, detections)
    setDetections(found)
    if (undecided(found).length > 0) {
      setReviewStatus('privacy')
      return
    }
    await runReview(answers, found)
  }, [answers, detections, runReview])

  // decisions: [{ id, decision }] — 모달에서 고른 결정 전부. '삭제'는 화면의 답변에서 지운다 (서버에는 보내지 않는다)
  const confirmPrivacy = useCallback(
    async (decisions) => {
      setPrivacyError(null)
      const next = applyDecisions(answers, detections, decisions)
      if (undecided(next.detections).length > 0) {
        // 아직 정하지 않은 것이 있으면 보내지 않는다 (R7)
        setPrivacyError('PRIVACY_UNDECIDED')
        return
      }
      setAnswers(next.answers)
      setDetections(next.detections)
      await runReview(next.answers, next.detections)
    },
    [answers, detections, runReview],
  )

  const cancelPrivacy = useCallback(() => {
    setPrivacyError(null)
    setReviewStatus(statusBeforeRequest.current)
  }, [])

  // 가상 작성 쪽 완성 조건 (필수 칸·확인 안 한 불일치). 서술형 답변은 이 화면의 값(answers)이 최신이므로 덮어 센다
  const writingCounts = useMemo(() => {
    if (!writing) return null
    const values = { ...writing.values }
    for (const a of answers) values[String(a.id)] = a.value
    return countWritingConditions(writing.fields, values, writing.acks, writing.prior, writing.rules)
  }, [writing, answers])

  // 완성하기 (항목 5, review → 성공). 미결정 제안 수는 화면이 센 값을 받는다. → 서버 응답의 draft
  // 숫자가 하나라도 0이 아니면 부르지 않는다 (서버가 '반려'로 끝내 버린다). 화면도 그때는 버튼을 끈다
  const finish = useCallback(
    async (undecidedSuggestions = 0) => {
      const counts = {
        remaining_required: writingCounts?.remaining_required ?? 0,
        unacknowledged_mismatches: writingCounts?.unacknowledged_mismatches ?? 0,
        undecided_suggestions: undecidedSuggestions,
        undecided_privacy: undecided(detections).length,
      }
      if (!writingCounts || Object.values(counts).some((n) => n > 0)) {
        const e = new Error('CONDITION_UNMET')
        e.code = 'CONDITION_UNMET'
        throw e
      }
      // 서술형 칸이 없는 작성 건: 빈 검토 요청을 보내면 서버가 L3 없이 검토를 마친 것으로 본다(횟수는 세지 않음, 항목 3)
      if (answers.length === 0) await requestReview(draftId, [])
      const data = await finishReview(draftId, counts)
      return data.draft
    },
    [draftId, answers, detections, writingCounts],
  )

  return {
    loaded,
    answers,
    suggestions,
    detections,
    pendingDetections: undecided(detections),
    reviewStatus,
    limitReached,
    writingCounts,
    errorCode,
    errorFieldIds,
    privacyError,
    request,
    confirmPrivacy,
    cancelPrivacy,
    finish,
  }
}
