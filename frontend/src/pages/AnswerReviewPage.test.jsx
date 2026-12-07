// 서술형 답변 검토 화면 테스트: 검토 한도(409)를 받은 뒤 선택 칸 답변을 모두 지우면 다시 검토를 마칠 수 있는지.
// App.jsx 의 AnswerReviewRoute 와 같이 useAnswerReview 훅과 화면을 붙이고, 서버 API 와 브라우저 보관소만 바꿔 끼운다.
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { useAnswerReview } from '../hooks/useAnswerReview.js'
import { requestReview } from '../api/review.js'
import AnswerReviewPage from './AnswerReviewPage.jsx'

const DRAFT_ID = 7
const FIELD_ID = 11
let stored

vi.mock('../api/review.js', () => ({
  getReview: vi.fn(async () => ({ fields: [{ id: 11, label: '하고 싶은 말', guide: '자유롭게 써 주세요' }] })),
  requestReview: vi.fn(),
  finishReview: vi.fn(async () => ({})),
}))
vi.mock('../api/privacy.js', () => ({
  // 테스트 답변에 걸리지 않는 규칙 하나 (규칙이 비면 검토를 시작하지 않는다)
  getPrivacyRules: vi.fn(async () => ({ rules: [{ kind: 'email', pattern: '[\\w.]+@[\\w.]+' }] })),
}))
vi.mock('../api/writing.js', () => ({
  // 서술형 선택 칸 하나만 있는 작성 건
  getForm: vi.fn(async () => ({ fields: [{ field_id: 11, label: '하고 싶은 말', type: 'long_text', required: false }] })),
  getPriorInfoRules: vi.fn(async () => null),
}))
vi.mock('../api/priorInfo.js', () => ({ getPriorInfo: vi.fn(async () => ({})) }))
vi.mock('../utils/browserStore.js', () => ({
  loadDraftInput: vi.fn(() => stored),
  saveDraftInput: vi.fn((_, next) => {
    stored = next
  }),
}))

function ReviewScreen() {
  const review = useAnswerReview(DRAFT_ID)
  if (!review.loaded) return <p>불러오는 중</p>
  return (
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
      onRequestReview={review.request}
      onEditAnswer={review.editAnswer}
      stale={review.stale}
      staleIds={review.staleIds}
      onFinish={() => {}}
    />
  )
}

const limitError = () => Object.assign(new Error('REVIEW_LIMIT_EXCEEDED'), { code: 'REVIEW_LIMIT_EXCEEDED' })
const reviewButton = () => screen.getByRole('button', { name: 'AI 검토 받기' })

async function hitLimit(user) {
  render(<ReviewScreen />)
  await user.click(await screen.findByRole('button', { name: 'AI 검토 받기' }))
  await screen.findByText('AI 검토를 5번 모두 받았어요. 더 받을 수 없어요.')
  expect(reviewButton()).toBeDisabled()
}

async function editAnswer(user, text) {
  await user.click(screen.getByRole('button', { name: '하고 싶은 말 답변 고치기' }))
  const box = screen.getByRole('textbox', { name: '하고 싶은 말 답변' })
  await user.clear(box)
  if (text) await user.type(box, text)
  await user.click(screen.getByRole('button', { name: '다 고쳤어요' }))
}

describe('AnswerReviewPage 검토 한도와 빈 선택 칸', () => {
  beforeEach(() => {
    stored = { values: { [FIELD_ID]: '저는 한국어를 배우고 있어요' }, acks: {} }
    vi.mocked(requestReview).mockReset()
  })

  it('한도 초과 뒤 선택 칸 답변을 모두 지우면 버튼이 다시 켜지고 검토를 마칠 수 있다', async () => {
    const user = userEvent.setup()
    vi.mocked(requestReview).mockRejectedValueOnce(limitError()).mockResolvedValueOnce({ suggestions: [] })
    await hitLimit(user)

    await editAnswer(user, '')
    expect(reviewButton()).toBeEnabled()
    expect(screen.getByText('비워 둔 선택 칸만 남아 검토 횟수를 쓰지 않고 검토를 마칠 수 있어요.')).toBeInTheDocument()

    await user.click(reviewButton())
    expect(await screen.findByText('고칠 곳이 없어요')).toBeInTheDocument()
    expect(requestReview).toHaveBeenLastCalledWith(DRAFT_ID, [{ form_field_id: FIELD_ID, masked_text: '', tokens: [] }])
    await waitFor(() => expect(screen.getByRole('button', { name: '완성하기' })).toBeEnabled())
  })

  it('한도 초과 뒤 답변을 고쳐도 글이 남아 있으면 버튼은 계속 꺼져 있다', async () => {
    const user = userEvent.setup()
    vi.mocked(requestReview).mockRejectedValueOnce(limitError())
    await hitLimit(user)

    await editAnswer(user, '고친 답변')
    expect(reviewButton()).toBeDisabled()
    expect(requestReview).toHaveBeenCalledTimes(1)
  })
})
