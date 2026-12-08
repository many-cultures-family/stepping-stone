// 사전 정보 화면 테스트: 렌더링 + 필요한 칸을 다 채우면 저장(그리고 작성 시작)을 부르는지.
// 이 화면은 API 를 직접 부르지 않고 데이터·동작을 모두 props 로 받는다(App 이 api/priorInfo.js 를 연결).
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import PriorInfoPage from './PriorInfoPage.jsx'

describe('PriorInfoPage', () => {
  it('저장된 정보가 없으면 빈 칸들을 보여준다', () => {
    render(<PriorInfoPage requiredKeys={['name', 'phone']} onSave={vi.fn()} />)
    expect(screen.getByText('자주 쓰는 내 정보를 적어 두어요')).toBeInTheDocument()
    expect(screen.getByLabelText('이름', { exact: false })).toHaveValue('')
  })

  it('저장된 정보가 이미 다 있으면 칸 대신 요약을 보여주고 바로 작성을 시작할 수 있다', async () => {
    const user = userEvent.setup()
    const onStartWriting = vi.fn()
    render(
      <PriorInfoPage
        requiredKeys={['name']}
        savedInfo={{ name: '홍길동' }}
        onSave={vi.fn()}
        onStartWriting={onStartWriting}
      />,
    )

    expect(screen.getByText('이 문서에 필요한 정보가 모두 있어요')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: '바로 작성 시작' }))
    expect(onStartWriting).toHaveBeenCalledTimes(1)
  })

  it('필요한 칸을 모두 형식에 맞게 채우면 저장하고 작성 시작을 부른다', async () => {
    const user = userEvent.setup()
    const onSave = vi.fn()
    render(<PriorInfoPage requiredKeys={['name']} onSave={onSave} />)

    await user.type(screen.getByLabelText('이름', { exact: false }), '홍길동')
    await user.click(screen.getByRole('button', { name: '저장하고 작성 시작' }))

    expect(onSave).toHaveBeenCalledWith({ name: '홍길동' })
  })
})
