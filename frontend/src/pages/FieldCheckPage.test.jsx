// 입력 항목 확인 화면 테스트: 렌더링 + 항목을 다 확인하고 '확인했어요'를 누르면 확정되는지.
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { confirmFields, inferFields } from '../api/fields.js'
import FieldCheckPage from './FieldCheckPage.jsx'

const DRAFT_ID = 7

vi.mock('../auth/useAuth.js', () => ({ useAuth: () => ({ status: 'authenticated', setLoggedOut: vi.fn() }) }))
vi.mock('../api/fields.js', () => ({
  inferFields: vi.fn(),
  confirmFields: vi.fn(),
  requestReanalysis: vi.fn(),
}))
vi.mock('../api/limits.js', () => ({ reanalysisLimitOf: () => 3 }))
vi.mock('../components/DocumentPreview.jsx', () => ({ default: () => null }))
vi.mock('../components/explain/TermChips.jsx', () => ({ default: () => null }))

const FIELDS = [{ id: 1, label: '이름', format_code: null, required: true, bbox: { page: 1, x: 0.1, y: 0.1, w: 0.3, h: 0.03 }, flagged_wrong: false }]

describe('FieldCheckPage', () => {
  beforeEach(() => {
    vi.mocked(inferFields).mockReset()
    vi.mocked(confirmFields).mockReset()
  })

  it('항목을 불러와 보여준다', async () => {
    vi.mocked(inferFields).mockResolvedValue({ draft: { id: DRAFT_ID, reanalysis_count: 0 }, fields: FIELDS, errors: [] })
    render(<FieldCheckPage draftId={DRAFT_ID} />)

    expect(await screen.findByText('입력할 칸 1개를 찾았어요')).toBeInTheDocument()
    expect(screen.getByText('이름')).toBeInTheDocument()
  })

  it('오류가 없으면 확인했어요를 눌러 확정할 수 있다', async () => {
    const user = userEvent.setup()
    vi.mocked(inferFields).mockResolvedValue({ draft: { id: DRAFT_ID, reanalysis_count: 0 }, fields: FIELDS, errors: [] })
    vi.mocked(confirmFields).mockResolvedValue({ draft: { id: DRAFT_ID, status: '수정', step: 'field_check' } })

    render(<FieldCheckPage draftId={DRAFT_ID} />)
    await screen.findByText('입력할 칸 1개를 찾았어요')

    await user.click(screen.getByRole('button', { name: '확인했어요' }))

    expect(await screen.findByText('입력할 칸을 확정했어요')).toBeInTheDocument()
    expect(confirmFields).toHaveBeenCalledWith(DRAFT_ID)
  })
})
