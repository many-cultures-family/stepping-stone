// 가상 작성 화면 테스트: '검토하러 가기'가 검토 시작(onStartReview → App.jsx 가 review:start)으로 이어지는지.
// 이 버튼이 없을 때는 작성 건이 writing 단계에 머물러 검토 화면에 들어갈 수 없었다 (AI-plan PR #165 리뷰).
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import WritingPage from './WritingPage.jsx'

const DRAFT_ID = 7
let stored

vi.mock('../auth/useAuth.js', () => ({ useAuth: () => ({ setLoggedOut: vi.fn() }) }))
vi.mock('../api/writing.js', () => ({
  // 필수 짧은 칸 하나 + 선택 서술형 칸 하나
  getForm: vi.fn(async () => ({
    document: { page_count: 1 },
    fields: [
      { field_id: 1, label: '이름', type: 'text', required: true, bbox: { page: 1, x: 0.1, y: 0.1, w: 0.3, h: 0.03 } },
      { field_id: 2, label: '하고 싶은 말', type: 'long_text', required: false, bbox: { page: 1, x: 0.1, y: 0.3, w: 0.6, h: 0.1 } },
    ],
  })),
  getPriorInfoRules: vi.fn(async () => null),
  pageImageUrl: () => '/page.png',
}))
vi.mock('../api/priorInfo.js', () => ({ getPriorInfo: vi.fn(async () => ({})) }))
vi.mock('../components/explain/DocumentTextPanel.jsx', () => ({ default: () => null }))
vi.mock('../components/explain/ExplainableText.jsx', () => ({ default: ({ text }) => <span>{text}</span> }))
vi.mock('../utils/browserStore.js', () => ({
  loadDraftInput: vi.fn(() => stored),
  saveDraftInput: vi.fn((_, next) => {
    stored = next
  }),
}))

const reviewButton = () => screen.findByRole('button', { name: '검토하러 가기' })

describe('WritingPage 검토로 넘어가기', () => {
  beforeEach(() => {
    stored = undefined
  })

  it('필수 칸을 다 채우면 검토 시작을 한 번 부른다', async () => {
    stored = { values: { 1: '응우옌 티 마이' }, acks: {} }
    const onStartReview = vi.fn()
    render(<WritingPage draftId={DRAFT_ID} onStartReview={onStartReview} />)

    await userEvent.click(await reviewButton())

    expect(onStartReview).toHaveBeenCalledTimes(1)
  })

  it('필수 빈칸이 있으면 검토 시작을 부르지 않고 빈칸을 알린다', async () => {
    const onStartReview = vi.fn()
    render(<WritingPage draftId={DRAFT_ID} onStartReview={onStartReview} />)

    await userEvent.click(await reviewButton())

    expect(onStartReview).not.toHaveBeenCalled()
    expect(screen.getByText('필수 빈칸 1칸')).toBeInTheDocument()
  })

  it('검토로 넘어가는 중에는 버튼을 끈다', async () => {
    render(<WritingPage draftId={DRAFT_ID} onStartReview={vi.fn()} startingReview />)

    expect(await screen.findByRole('button', { name: '검토로 넘어가는 중…' })).toBeDisabled()
  })
})
