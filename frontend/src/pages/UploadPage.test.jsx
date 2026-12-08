// 업로드 화면 테스트: 렌더링 + 파일을 고르고 올리면 인식까지 이어져 '입력 항목 확인하기'로 갈 수 있는지.
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { recognizeDocument, uploadDocument } from '../api/documents.js'
import UploadPage from './UploadPage.jsx'

vi.mock('../auth/useAuth.js', () => ({ useAuth: () => ({ setLoggedOut: vi.fn() }) }))
vi.mock('../api/documents.js', () => ({
  uploadDocument: vi.fn(),
  reuploadDocument: vi.fn(),
  recognizeDocument: vi.fn(),
}))

const file = () => new File(['내용'], '신청서.pdf', { type: 'application/pdf' })
const pick = async (user) => {
  const input = screen.getByLabelText('서류 파일 선택 (PDF, PNG, JPG)')
  await user.upload(input, file())
}

describe('UploadPage', () => {
  beforeEach(() => {
    vi.mocked(uploadDocument).mockReset()
    vi.mocked(recognizeDocument).mockReset()
  })

  it('처음에는 파일 고르는 영역이 보인다', () => {
    render(<UploadPage />)
    expect(screen.getByText('파일을 끌어다 놓거나 눌러서 고르세요')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '올리기' })).toBeDisabled()
  })

  it('파일을 올리면 인식까지 이어져 항목 확인하기 버튼이 보인다', async () => {
    const user = userEvent.setup()
    vi.mocked(uploadDocument).mockResolvedValue({ draft: { id: 1, status: '수정', step: 'upload' } })
    vi.mocked(recognizeDocument).mockResolvedValue({ draft: { id: 1, status: '수정', step: 'field_check' } })

    render(<UploadPage />)
    await pick(user)
    await user.click(screen.getByRole('button', { name: '올리기' }))

    expect(await screen.findByRole('button', { name: '입력 항목 확인하기' })).toBeInTheDocument()
    expect(uploadDocument).toHaveBeenCalledTimes(1)
    expect(recognizeDocument).toHaveBeenCalledWith(1)
  })

  it('업로드가 실패하면 오류 문구를 보여주고 다시 시도할 수 있다', async () => {
    const user = userEvent.setup()
    vi.mocked(uploadDocument).mockRejectedValue(Object.assign(new Error('x'), { code: 'FILE_TYPE_NOT_ALLOWED' }))

    render(<UploadPage />)
    await pick(user)
    await user.click(screen.getByRole('button', { name: '올리기' }))

    expect(await screen.findByText('PDF, PNG, JPG 파일만 올릴 수 있어요. 다른 파일을 선택해 주세요.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '다시 시도' })).toBeInTheDocument()
  })
})
