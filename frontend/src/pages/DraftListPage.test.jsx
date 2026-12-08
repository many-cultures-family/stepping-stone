// 내 작성 목록 화면 테스트: 렌더링 + 제출 완료 기록하기 상호작용.
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { listDrafts, submitDraft } from '../api/drafts.js'
import DraftListPage from './DraftListPage.jsx'

vi.mock('../auth/useAuth.js', () => ({ useAuth: () => ({ status: 'authenticated', setLoggedOut: vi.fn() }) }))
vi.mock('../api/documents.js', () => ({ recognizeDocument: vi.fn() }))
vi.mock('../api/drafts.js', () => ({
  listDrafts: vi.fn(),
  submitDraft: vi.fn(),
  cancelDraft: vi.fn(),
  revertDraft: vi.fn(),
}))
vi.mock('../utils/browserStore.js', () => ({ clearDraftInput: vi.fn() }))

const DRAFT = { id: 3, status: '성공', step: 'review', reject_reason: null, submitted_at: null, next_action: 'SUBMIT' }

describe('DraftListPage', () => {
  beforeEach(() => {
    vi.mocked(listDrafts).mockReset()
    vi.mocked(submitDraft).mockReset()
  })

  it('작성 건 목록을 불러와 보여준다', async () => {
    vi.mocked(listDrafts).mockResolvedValue({ drafts: [DRAFT] })
    render(<DraftListPage />)

    expect(await screen.findByText('작성 건 #3')).toBeInTheDocument()
    expect(screen.getByText('공식 사이트에서 직접 제출해 주세요')).toBeInTheDocument()
  })

  it('목록이 비어 있으면 빈 화면 문구를 보여준다', async () => {
    vi.mocked(listDrafts).mockResolvedValue({ drafts: [] })
    render(<DraftListPage />)

    expect(await screen.findByText('아직 올린 문서가 없어요.')).toBeInTheDocument()
  })

  it('제출 완료를 누르고 확인하면 제출 기록을 남긴다', async () => {
    const user = userEvent.setup()
    vi.mocked(listDrafts).mockResolvedValue({ drafts: [DRAFT] })
    vi.mocked(submitDraft).mockResolvedValue({ id: 3, status: '성공', submitted_at: '2026-01-01T00:00:00Z' })

    render(<DraftListPage />)
    await screen.findByText('작성 건 #3')

    await user.click(screen.getByRole('button', { name: '제출 완료' }))
    await user.click(screen.getByRole('button', { name: '제출 완료로 기록' }))

    expect(submitDraft).toHaveBeenCalledWith(3)
    expect(await screen.findByText('제출 완료로 기록했어요.')).toBeInTheDocument()
  })
})
