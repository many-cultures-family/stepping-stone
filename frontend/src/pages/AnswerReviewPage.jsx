import { useMemo, useState } from 'react'
import { Alert, Box, Button, CircularProgress, Stack, Typography } from '@mui/material'
import AnswerReviewCard from '../components/answer-review/AnswerReviewCard.jsx'
import PrivacyDecisionDialog from '../components/answer-review/PrivacyDecisionDialog.jsx'
import { SparkleIcon } from '../components/icons.jsx'
import PageHero from '../components/PageHero.jsx'
import { Container } from '../components/ui.jsx'
import { ds, radius, squircle } from '../theme.js'

// 오류 코드 → 문구 (DESIGN.md "오류" 상태, REVIEW-PRIVACY-API.md 항목 2·3·5 실패 응답)
const ERROR_TEXT = {
  PRIVACY_RULES_INVALID: '개인정보 확인 규칙을 불러오지 못해 검토를 시작할 수 없어요. 잠시 후 다시 열어 주세요.',
  LOGIN_REQUIRED: '로그인이 필요해요. 다시 로그인해 주세요.',
  LLM_CALL_FAILED: 'AI 검토를 받지 못했어요. 잠시 후 다시 시도해 주세요.',
  FORBIDDEN_DRAFT: '이 작성 건을 볼 수 있는 권한이 없어요.',
  DRAFT_NOT_FOUND: '작성 건을 찾을 수 없어요. 이미 지워졌을 수 있어요.',
  DRAFT_NOT_EDITABLE: '반려되었거나 끝난 작성 건이라 검토할 수 없어요.',
  DRAFT_STEP_INVALID: '이 작성 건은 지금 검토 단계가 아니에요. 내 작성 목록에서 다음 할 일을 확인해 주세요.',
  REVIEW_LIMIT_EXCEEDED: 'AI 검토는 한 작성 건에 5번까지 받을 수 있어요. 5번을 모두 받았어요. 남은 제안을 보고 직접 다듬어 주세요.',
  ANSWERS_INCOMPLETE: '서술형 칸 목록이 바뀌었어요. 화면을 새로 고친 뒤 다시 시도해 주세요.',
  FIELD_NOT_FOUND: '서술형 칸 목록이 바뀌었어요. 화면을 새로 고친 뒤 다시 시도해 주세요.',
  INVALID_REVIEW_REQUEST: '검토 요청을 보내지 못했어요. 화면을 새로 고친 뒤 다시 시도해 주세요.',
  PII_REMAINING: '가리지 않은 개인정보가 남아 있어 AI 검토를 보내지 않았어요. 아래 칸의 답변에서 번호·주소 같은 개인정보를 지운 뒤 다시 시도해 주세요.',
  ANSWER_EMPTY: '비어 있는 답변이 있어요. 작성 화면에서 답변을 먼저 써 주세요.',
  REVIEW_NOT_DONE: '아직 고르지 않은 제안이나 개인정보가 있어 검토를 마칠 수 없어요.',
  PRIVACY_UNDECIDED: '개인정보를 어떻게 할지 먼저 정해야 AI 검토를 받을 수 있어요.',
  NETWORK_ERROR: '서버 연결 실패. 잠시 후 다시 시도해 주세요.',
}
// 작성 건마다 AI 검토 횟수 (서버 review.py MAX_REVIEW_COUNT). 안내 문구에만 쓴다. 막는 것은 서버 409 로 한다
const REVIEW_LIMIT = 5

const errorText = (code) => ERROR_TEXT[code] ?? '문제가 생겼어요. 다시 시도해 주세요.'

// F-06 서술형 답변 검토 (US-05)
// - 데이터와 동작은 props 로 받는다. App.jsx 의 AnswerReviewRoute 가 hooks/useAnswerReview.js → api/review.js 로 연결한다.
//   경로·응답은 REVIEW-PRIVACY-API.md (서버 backend/app/review.py) 그대로다.
// - PageHero 의 단계 표시는 step={null} 로 숨긴다. Stepper 는 3단계(서류 올리기·입력 항목 확인·사전 정보 입력)뿐이라
//   4번째를 가리킬 수 없고, 전체 단계 구성이 정해질 때까지 '○단계' 문구도 쓰지 않는다.
// - 데이터 모양
//   answers:     [{ id(form_field id), label(칸 제목), guide(안내 문구), value(사용자 답변, 브라우저 보관 값) }]
//   suggestions: [{ id(화면이 만든 것), form_field_id, kind(맞춤법·문법·질문 의도·보충), suggested_text, explanation, decision }]
//     서버는 제안 위치를 주지 않는다. 제안은 칸 단위로만 붙는다
// - limitReached: 작성 건마다 AI 검토는 5번까지다(서버가 센다). 서버가 409 REVIEW_LIMIT_EXCEEDED 를 주면 검토 요청 버튼을 끈다
// - reviewStatus: 'idle'(검토 요청 전) · 'checking'(개인정보 감지 중) · 'privacy'(개인정보 결정 기다림) · 'loading'(AI 검토 중) · 'done' · 'error'
// - F-07(R7): 'AI 검토 받기'를 누르면 먼저 개인정보를 감지한다. 감지된 것이 있으면 PrivacyDecisionDialog 로
//   사용자가 하나씩 정하고, 모두 정해야 AI 검토를 요청한다. 순서는 hooks/useAnswerReview.js 가 지킨다.
//   detections: 결정이 끝난 감지 [{ id, form_field_id, start, end, kind, decision }] — 답변 카드에 표시한다
// - 제안은 자동으로 반영하지 않는다(R6). 사용자가 고른 반영·무시는 화면 상태로 들고 있다가
//   onDecide 로 알린다(서버에는 저장하지 않는다). 미결정이 하나라도 남으면 '검토 마치기'를 막는다(R9).
//   onFinish 는 미결정 제안 수를 넘겨 부른다 (서버 :complete 는 숫자만 받는다)
export default function AnswerReviewPage({
  answers = [],
  suggestions = [],
  reviewStatus = 'idle',
  limitReached = false,
  errorCode = null,
  errorFieldIds = [],
  detections = [],
  pendingDetections = [],
  privacyError = null,
  privacySaving = false,
  onRequestReview,
  onConfirmPrivacy,
  onCancelPrivacy,
  onDecide,
  onFinish,
  onBack,
}) {
  // 사용자가 화면에서 고른 결정. props 의 decision 위에 덮어쓴다.
  const [picked, setPicked] = useState({})
  // 새 검토 결과(suggestions 배열이 바뀜)가 오면 고른 결정을 비운다. 개인정보 모달을 닫아 검토를 안 받았으면 그대로 둔다
  const [pickedFor, setPickedFor] = useState(suggestions)
  if (pickedFor !== suggestions) {
    setPickedFor(suggestions)
    setPicked({})
  }

  const decided = useMemo(
    () => suggestions.map((s) => ({ ...s, decision: picked[s.id] ?? s.decision ?? '미결정' })),
    [suggestions, picked],
  )
  const reviewed = reviewStatus === 'done'
  const pendingCount = reviewed ? decided.filter((s) => s.decision === '미결정').length : 0
  const emptyAnswers = answers.filter((a) => !a.value?.trim())
  // 서술형 답변을 비워 두면 검토를 거절한다 (US-05 인수 조건)
  const busy = ['checking', 'privacy', 'loading'].includes(reviewStatus)
  const canRequest = Boolean(onRequestReview) && answers.length > 0 && emptyAnswers.length === 0 && !busy && !limitReached
  const canFinish = reviewed && pendingCount === 0 && Boolean(onFinish)

  const decide = (id, decision) => {
    setPicked((prev) => ({ ...prev, [id]: decision }))
    onDecide?.(id, decision)
  }

  const requestReview = () => onRequestReview()

  return (
    <>
      <PageHero
        step={null}
        overline="서술형 검토"
        title="쓴 답변을 AI와 함께 다듬어요"
        description="맞춤법·문법과 질문에 맞게 썼는지 AI가 살펴봐요. 제안은 자동으로 바뀌지 않아요. 하나씩 보고 반영할지 직접 골라 주세요."
      />

      <Container sx={{ py: { xs: 4, md: 6 } }}>
        {answers.length === 0 && reviewStatus === 'error' ? (
          // 답변 목록을 불러오지 못한 경우. 서술형 칸이 없는 빈 화면과 구분한다.
          <Alert severity="error">{errorText(errorCode)}</Alert>
        ) : answers.length === 0 ? (
          <EmptyState onBack={onBack} />
        ) : (
          <Stack direction={{ xs: 'column', md: 'row' }} spacing={{ xs: 3, md: 4 }} sx={{ alignItems: 'flex-start' }}>
            <Stack spacing={3} sx={{ flex: 1, minWidth: 0, width: '100%' }}>
              {reviewStatus === 'error' && (
                <Alert
                  severity="error"
                  action={canRequest && <Button color="inherit" size="small" onClick={requestReview}>다시 시도</Button>}
                >
                  {errorText(errorCode)}
                  {errorFieldIds.length > 0 && (
                    // 서버가 알려 준 칸 (PII_REMAINING). 걸린 글자·위치는 서버가 주지 않는다
                    <Box component="ul" sx={{ m: 0, mt: 0.5, pl: 2.5 }}>
                      {answers.filter((a) => errorFieldIds.includes(a.id)).map((a) => <li key={a.id}>{a.label}</li>)}
                    </Box>
                  )}
                </Alert>
              )}
              {answers.map((answer) => (
                <AnswerReviewCard
                  key={answer.id}
                  answer={answer}
                  reviewed={reviewed}
                  suggestions={decided.filter((s) => s.form_field_id === answer.id)}
                  detections={detections.filter((d) => d.form_field_id === answer.id && d.decision)}
                  onDecide={decide}
                />
              ))}
            </Stack>

            <ReviewPanel
              reviewStatus={reviewStatus}
              answerCount={answers.length}
              emptyCount={emptyAnswers.length}
              suggestionCount={decided.length}
              pendingCount={pendingCount}
              canRequest={canRequest}
              canFinish={canFinish}
              limitReached={limitReached}
              onRequest={requestReview}
              onFinish={() => onFinish?.(pendingCount)}
              onBack={onBack}
            />
          </Stack>
        )}
      </Container>

      {reviewStatus === 'privacy' && (
        <PrivacyDecisionDialog
          open
          detections={pendingDetections}
          answers={answers}
          saving={privacySaving}
          errorCode={privacyError}
          onConfirm={onConfirmPrivacy}
          onCancel={onCancelPrivacy}
        />
      )}
    </>
  )
}

// 오른쪽(모바일은 아래) 요약: 검토 요청 → 남은 결정 수 → 검토 마치기
function ReviewPanel({ reviewStatus, answerCount, emptyCount, suggestionCount, pendingCount, canRequest, canFinish, limitReached, onRequest, onFinish, onBack }) {
  const loading = reviewStatus === 'loading' || reviewStatus === 'checking'
  const reviewed = reviewStatus === 'done'

  return (
    <Box
      component="aside"
      aria-label="검토 진행 상황"
      sx={{
        width: { xs: '100%', md: 340 },
        flexShrink: 0,
        position: { md: 'sticky' },
        top: { md: 96 },
        p: { xs: 2.5, md: 3 },
        ...squircle(radius.card),
        bgcolor: ds.white,
        border: `1px solid ${ds.line}`,
        boxShadow: ds.floatShadow,
      }}
    >
      <Stack spacing={2.5}>
        <Box>
          <Typography sx={{ fontSize: 13, fontWeight: 700, color: ds.muted }}>서술형 답변 {answerCount}개</Typography>
          <Typography variant="h3" component="p" sx={{ fontSize: 22, mt: 0.5, wordBreak: 'keep-all' }} aria-live="polite">
            {reviewStatus === 'checking' && '개인정보가 있는지 먼저 살펴보고 있어요'}
            {reviewStatus === 'privacy' && '개인정보를 어떻게 할지 골라 주세요'}
            {reviewStatus === 'loading' && 'AI가 답변을 읽고 있어요'}
            {reviewStatus === 'idle' && '검토를 받아 볼까요?'}
            {reviewStatus === 'error' && '검토를 받지 못했어요'}
            {reviewed && (suggestionCount === 0
              ? '고칠 곳이 없어요'
              : pendingCount > 0 ? `고를 제안이 ${pendingCount}개 남았어요` : '모든 제안을 골랐어요')}
          </Typography>
        </Box>

        {emptyCount > 0 && (
          <Alert severity="warning">답변이 비어 있는 칸이 {emptyCount}개 있어요. 답변을 먼저 써야 검토를 받을 수 있어요.</Alert>
        )}

        {!reviewed && (
          <Button
            variant="contained"
            size="large"
            disabled={!canRequest}
            onClick={onRequest}
            startIcon={loading ? <CircularProgress size={18} color="inherit" /> : <SparkleIcon size={16} />}
          >
            {reviewStatus === 'checking' ? '확인하고 있어요' : loading ? '검토 중이에요' : 'AI 검토 받기'}
          </Button>
        )}
        {!reviewed && !loading && (
          <Typography sx={{ fontSize: 13, color: ds.text2 }}>
            AI에 보내기 전에 답변에 개인정보가 있는지 먼저 확인해요. 어떻게 할지는 직접 골라요.
          </Typography>
        )}
        {/* 작성 건마다 AI 검토 횟수가 정해져 있다 (서버가 세고, 남은 횟수는 주지 않는다) */}
        <Typography sx={{ fontSize: 13, color: limitReached ? ds.red : ds.text2 }} aria-live="polite">
          {limitReached
            ? `AI 검토를 ${REVIEW_LIMIT}번 모두 받았어요. 더 받을 수 없어요.`
            : `AI 검토는 한 작성 건에 ${REVIEW_LIMIT}번까지 받을 수 있어요.`}
        </Typography>

        {reviewed && (
          <>
            <Button variant="contained" size="large" disabled={!canFinish} onClick={onFinish}>
              검토 마치기
            </Button>
            {pendingCount > 0 && (
              <Typography sx={{ fontSize: 13, color: ds.text2 }}>
                제안마다 '반영' 또는 '그대로 둘게요'를 골라야 검토를 마칠 수 있어요.
              </Typography>
            )}
            <Button color="inherit" disabled={!canRequest} onClick={onRequest}>
              답변을 고쳤어요, 다시 검토 받기
            </Button>
          </>
        )}

        {onBack && (
          <Button color="inherit" onClick={onBack}>
            작성 화면으로 돌아가기
          </Button>
        )}
      </Stack>
    </Box>
  )
}

// 검토할 서술형 답변이 없을 때 (DESIGN.md "빈 화면")
function EmptyState({ onBack }) {
  return (
    <Box sx={{ p: { xs: 3, md: 5 }, ...squircle(radius.card), bgcolor: ds.card, textAlign: 'center' }}>
      <Typography variant="h3" component="h2" sx={{ fontSize: 22 }}>검토할 서술형 답변이 없어요</Typography>
      <Typography sx={{ color: ds.text2, mt: 1 }}>작성 화면에서 서술형 칸에 답변을 쓰면 여기서 AI 검토를 받을 수 있어요.</Typography>
      {onBack && (
        <Button variant="contained" size="large" onClick={onBack} sx={{ mt: 3 }}>
          작성 화면으로 가기
        </Button>
      )}
    </Box>
  )
}
