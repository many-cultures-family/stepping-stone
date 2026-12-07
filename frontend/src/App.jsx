import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import { Alert, Box, Button, CircularProgress, Typography } from '@mui/material'
import { startWriting } from './api/priorInfo.js'
import { startReview } from './api/review.js'
import { AuthProvider } from './auth/AuthContext.jsx'
import { LOGIN_ERROR_MESSAGES } from './auth/loginErrors.js'
import { useAuth } from './auth/useAuth.js'
import { ExplainProvider } from './explain/ExplainProvider.jsx'
import Layout from './components/Layout.jsx'
import LoginRequired from './components/LoginRequired.jsx'
import { Container } from './components/ui.jsx'
import { PRIOR_INFO_KEYS } from './i18n/priorInfo.js'
import LandingPage from './pages/LandingPage.jsx'
import { useAnswerReview } from './hooks/useAnswerReview.js'
import { usePriorInfo } from './hooks/usePriorInfo.js'
import { getPendingFile, matchRoute, navigate, usePath } from './router.js'

// 랜딩 말고는 화면별로 따로 받는다. 처음 들어오는 사람이 안 볼 화면까지 받지 않게 해서 첫 화면을 가볍게 한다
const AnswerReviewPage = lazy(() => import('./pages/AnswerReviewPage.jsx'))
const DraftListPage = lazy(() => import('./pages/DraftListPage.jsx'))
const FieldCheckPage = lazy(() => import('./pages/FieldCheckPage.jsx'))
const PriorInfoPage = lazy(() => import('./pages/PriorInfoPage.jsx'))
const UploadPage = lazy(() => import('./pages/UploadPage.jsx'))
const WritingPage = lazy(() => import('./pages/WritingPage.jsx'))

// LOGIN-API.md 항목 2 실패 응답은 /?login_error=<코드>로 돌아온다. 문구 표는 auth/loginErrors.js 에 있다.
// /  랜딩 · /upload  서류 올리기(US-01) · /drafts  내 작성 목록(F-08, US-06·US-07) · /drafts/:id/fields  입력 항목 확인(F-02, US-02·US-03)
function AppContent() {
  const route = matchRoute(usePath())
  const { status, user } = useAuth()
  // 쿼리의 login_error를 초기값으로만 읽는다(처음 렌더에서 한 번). 쿼리 자체를 지우는 건
  // React 상태와 무관한 브라우저 URL 조작이라 아래 effect에서 따로 한다.
  const [loginError, setLoginError] = useState(() => {
    const code = new URLSearchParams(window.location.search).get('login_error')
    return code ? (LOGIN_ERROR_MESSAGES[code] ?? LOGIN_ERROR_MESSAGES.GOOGLE_LOGIN_FAILED) : null
  })

  useEffect(() => {
    const params = new URLSearchParams(window.location.search)
    if (!params.has('login_error')) return
    params.delete('login_error')
    const query = params.toString()
    window.history.replaceState({}, '', window.location.pathname + (query ? `?${query}` : ''))
  }, [])

  return (
    <Layout>
      {loginError && (
        <Container sx={{ pt: 2 }}>
          <Alert severity="error" onClose={() => setLoginError(null)}>
            {loginError}
          </Alert>
        </Container>
      )}
      {/* 화면 파일을 받는 동안 도는 표시. 오류 알림은 바깥에 둬서 받는 중에도 보이게 한다 */}
      <Suspense fallback={<Loading />}>
        {route.name === 'landing' && <LandingPage />}
        {/* 업로드는 로그인이 필요하다. 별도 로그인 화면 없이 LoginRequired 블록을 재사용한다. */}
        {route.name === 'upload' && status === 'authenticated' && <UploadPage key="new" />}
        {route.name === 'reupload' && status === 'authenticated' && (
          <UploadPage key={`reupload-${route.params.draftId}`} replaceDraftId={route.params.draftId} />
        )}
        {(route.name === 'upload' || route.name === 'reupload') && status === 'anonymous' && (
          <Container sx={{ py: 6 }}>
            <LoginRequired message="로그인한 뒤 문서를 올릴 수 있어요." />
          </Container>
        )}
        {route.name === 'drafts' && <DraftListPage />}
        {route.name === 'fields' && (
          <FieldCheckPage
            key={route.params.draftId}
            draftId={route.params.draftId}
            file={getPendingFile(route.params.draftId)}
            onDone={() => navigate('/drafts')}
            onNext={() => navigate(`/drafts/${route.params.draftId}/prior-info`)}
            onReupload={() => navigate('/upload')}
          />
        )}
        {/* F-04 가상 작성 (VIRTUAL-FORM-API.md 항목 1). 원본 위에 입력칸을 겹쳐 그린다 */}
        {route.name === 'writing' && status === 'authenticated' && <WritingRoute key={route.params.draftId} draftId={route.params.draftId} />}
        {route.name === 'writing' && status === 'anonymous' && (
          <Container sx={{ py: 6 }}>
            <LoginRequired />
          </Container>
        )}
        {/* F-03 사전 정보: 서버에 저장하지 않고 브라우저에 둔다(api/priorInfo.js) */}
        {route.name === 'prior-info' && status === 'authenticated' && (
          <PriorInfoRoute key={route.params.draftId ?? 'manage'} draftId={route.params.draftId} language={user?.language} />
        )}
        {route.name === 'prior-info' && status === 'anonymous' && (
          <Container sx={{ py: 6 }}>
            <LoginRequired />
          </Container>
        )}
        {/* F-06 답변 검토 + F-07 개인정보 감지. 목·실서버 모두 연다 (api/review.js) */}
        {route.name === 'review' && status === 'authenticated' && (
          <AnswerReviewRoute key={route.params.draftId} draftId={route.params.draftId} />
        )}
        {route.name === 'review' && status === 'anonymous' && (
          <Container sx={{ py: 6 }}>
            <LoginRequired />
          </Container>
        )}
      </Suspense>
    </Layout>
  )
}

// F-03 사전 정보 입력·관리. 데이터·저장은 api/priorInfo.js(브라우저 보관)를 거친다.
// 작성 건 모드의 requiredKeys 는 4개 전부다. 이 작성 건 fields 의 prior_info_key 로 줄이려면 prior_info 단계에서 칸 목록을
// 읽는 API 가 필요한데, 지금 GET .../fields 는 field_check 단계에서만 열린다.
function PriorInfoRoute({ draftId, language }) {
  const { loaded, savedInfo, formats, status, errorCode, save, clear, retry } = usePriorInfo()
  const { busy, error, run, clearError } = useSingleFlight()
  if (!loaded) return <Loading />
  return (
    <>
      <ActionError error={error} onClose={clearError} />
      <PriorInfoPage
        // 저장하면 저장된 값이 바뀌므로 key 를 바꿔 화면을 새로 그린다(PriorInfoPage 주석)
        key={JSON.stringify(savedInfo)}
        language={language}
        savedInfo={savedInfo}
        formats={formats}
        requiredKeys={draftId ? PRIOR_INFO_KEYS : undefined}
        status={status}
        errorCode={errorCode}
        onSave={save}
        onClear={clear}
        onRetry={retry}
        onStartWriting={draftId ? () => run(() => startWriting(draftId).then(() => navigate(`/drafts/${draftId}/writing`))) : undefined}
        startingWriting={busy}
        // 항목을 확정하면(prior_info 단계) 항목 확인 화면이 다시 열리지 않으므로 목록으로 돌아간다
        onBack={() => navigate('/drafts')}
        backLabel={draftId ? '내 작성 목록으로' : undefined}
      />
    </>
  )
}

// F-04 가상 작성. '검토하러 가기'를 누르면 review:start(REVIEW-PRIVACY-API.md 항목 1, writing → review)를 보내고
// 성공하면 검토 화면으로 간다. 이 요청이 없으면 작성 건이 writing 단계에 머물러 검토 요청이 409 DRAFT_STEP_INVALID 가 된다
function WritingRoute({ draftId }) {
  const { busy, error, run, clearError } = useSingleFlight()
  return (
    <>
      <ActionError error={error} onClose={clearError} texts={START_REVIEW_ERROR_TEXT} />
      <WritingPage
        draftId={draftId}
        onStartReview={() => run(() => startReview(draftId).then(() => navigate(`/drafts/${draftId}/review`)))}
        startingReview={busy}
      />
    </>
  )
}

// F-06 서술형 답변 검토 + F-07 개인정보 감지. 검토는 api/review.js(REVIEW-PRIVACY-API.md), 감지 규칙은 api/privacy.js(GET /api/privacy-rules)를 거친다.
function AnswerReviewRoute({ draftId }) {
  const review = useAnswerReview(draftId)
  const { busy, error, run, clearError } = useSingleFlight()
  if (!review.loaded) return <Loading />
  return (
    <>
      <ActionError error={error} onClose={clearError} />
      <AnswerReviewPage
        answers={review.answers}
        suggestions={review.suggestions}
        reviewStatus={review.reviewStatus}
        limitReached={review.limitReached}
        writingCounts={review.writingCounts}
        errorCode={review.errorCode}
        errorFieldIds={review.errorFieldIds}
        detections={review.detections}
        pendingDetections={review.pendingDetections}
        privacyError={review.privacyError}
        onRequestReview={review.request}
        onConfirmPrivacy={review.confirmPrivacy}
        onCancelPrivacy={review.cancelPrivacy}
        onEditAnswer={review.editAnswer}
        stale={review.stale}
        staleIds={review.staleIds}
        // 요청 중에는 undefined 를 넘겨 '완성하기' 버튼을 끈다(AnswerReviewPage 의 canFinish).
        // 성공하면 작성 목록으로 간다. 목록의 '검토완료' 카드가 공식 사이트 제출을 안내한다
        onFinish={busy ? undefined : (undecidedSuggestions) => run(() => review.finish(undecidedSuggestions).then(() => navigate('/drafts')))}
        finishing={busy}
        onBack={() => navigate('/drafts')}
      />
    </>
  )
}

// 다음 단계로 넘어가는 요청(작성 시작·검토 마치기)을 한 번에 하나만 보낸다.
// 버튼을 빠르게 두 번 눌러도 상태 갱신 전에 ref 로 막고, 실패하면 오류를 남긴다(401 은 로그아웃으로 맞춘다).
function useSingleFlight() {
  const { setLoggedOut } = useAuth()
  const inFlight = useRef(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const run = useCallback(
    (fn) => {
      if (inFlight.current) return
      inFlight.current = true
      setBusy(true)
      setError(null)
      return Promise.resolve()
        .then(fn)
        .catch((e) => {
          if (e?.code === 'LOGIN_REQUIRED') setLoggedOut()
          setError(e)
        })
        .finally(() => {
          inFlight.current = false
          setBusy(false)
        })
    },
    [setLoggedOut],
  )
  return { busy, error, run, clearError: () => setError(null) }
}

const ACTION_ERROR_TEXT = {
  LOGIN_REQUIRED: '로그인이 필요해요. 다시 로그인해 주세요.',
  // 완성하기(POST .../:complete, REVIEW-PRIVACY-API.md 항목 5)
  REVIEW_NOT_DONE: 'AI 검토를 다시 받아야 완성할 수 있어요. 화면을 새로 고친 뒤 검토를 받아 주세요.',
  CONDITION_UNMET: '아직 남은 완성 조건이 있어요. 오른쪽 안내를 확인해 주세요.',
  DRAFT_NOT_EDITABLE: '이미 완성했거나 반려된 작성 건이에요. 내 작성 목록에서 확인해 주세요.',
  DRAFT_STEP_INVALID: '이 작성 건은 지금 검토 단계가 아니에요. 내 작성 목록에서 확인해 주세요.',
  NETWORK_ERROR: '서버 연결 실패. 잠시 후 다시 시도해 주세요.',
}

// 검토 시작(POST .../review:start, REVIEW-PRIVACY-API.md 항목 1)에서만 뜻이 다른 코드
const START_REVIEW_ERROR_TEXT = {
  FIELDS_NOT_CONFIRMED: '입력 항목을 아직 확정하지 않은 작성 건이에요. 내 작성 목록에서 다음 할 일을 확인해 주세요.',
  DRAFT_STEP_INVALID: '이 작성 건은 지금 가상 작성 단계가 아니에요. 내 작성 목록에서 다음 할 일을 확인해 주세요.',
  DRAFT_NOT_EDITABLE: '반려되었거나 끝난 작성 건이라 검토로 넘어갈 수 없어요.',
}

function ActionError({ error, onClose, texts }) {
  if (!error) return null
  return (
    <Container sx={{ pt: 2 }}>
      <Alert severity="error" onClose={onClose}>
        {texts?.[error.code] ?? ACTION_ERROR_TEXT[error.code] ?? '문제가 생겼어요. 다시 시도해 주세요.'}
      </Alert>
    </Container>
  )
}

function Loading() {
  return (
    <Box sx={{ py: 10, display: 'grid', placeItems: 'center' }}>
      <CircularProgress aria-label="불러오는 중" />
    </Box>
  )
}

export default function App() {
  return (
    <AuthProvider>
      {/* F-05 단어·문장 설명: 로그인한 사용자의 언어로 용어 사전을 불러와 화면 전체에서 같이 쓴다 */}
      <ExplainProvider>
        <AppContent />
      </ExplainProvider>
    </AuthProvider>
  )
}
