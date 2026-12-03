import { describe, expect, it } from 'vitest'
import { canRequestReview, onlyEmptyOptional } from './reviewRequest.js'

const optional = (value = '') => ({ id: 1, value, required: false })
const required = (value = '') => ({ id: 2, value, required: true })
const unknown = (value = '') => ({ id: 3, value, required: null })

describe('canRequestReview', () => {
  it('빈 필수 칸이 있으면 막는다', () => {
    expect(canRequestReview({ answers: [required(''), optional('글')] })).toBe(false)
  })

  it('required 가 null 인 칸은 필수로 본다', () => {
    expect(canRequestReview({ answers: [unknown('  ')] })).toBe(false)
  })

  it('빈 선택 칸은 막지 않는다', () => {
    expect(canRequestReview({ answers: [required('글'), optional('')] })).toBe(true)
  })

  it('한도를 다 쓰면 답변이 있는 동안은 막는다', () => {
    expect(canRequestReview({ answers: [optional('글')], limitReached: true })).toBe(false)
    expect(canRequestReview({ answers: [required('글'), optional('')], limitReached: true })).toBe(false)
  })

  it('한도를 다 썼어도 모두 빈 선택 칸이면 허용한다 (서버가 L3·횟수 없이 끝냄)', () => {
    expect(canRequestReview({ answers: [optional(''), optional(' ')], limitReached: true })).toBe(true)
  })

  it('요청 중이거나 처리 함수가 없거나 칸이 없으면 막는다', () => {
    expect(canRequestReview({ answers: [optional('')], busy: true })).toBe(false)
    expect(canRequestReview({ answers: [optional('')], hasHandler: false })).toBe(false)
    expect(canRequestReview({ answers: [], limitReached: true })).toBe(false)
  })
})

describe('onlyEmptyOptional', () => {
  it('칸이 없으면 false', () => {
    expect(onlyEmptyOptional([])).toBe(false)
  })
  it('글이 있는 선택 칸이나 필수 칸이 섞이면 false', () => {
    expect(onlyEmptyOptional([optional(''), optional('글')])).toBe(false)
    expect(onlyEmptyOptional([optional(''), unknown('')])).toBe(false)
  })
})
