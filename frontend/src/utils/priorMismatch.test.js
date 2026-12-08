import { describe, expect, it } from 'vitest'
import { isMismatch, priorValueFor } from './priorMismatch.js'

const field = (key) => ({ prior_info_key: key })

const digitsOnly = (key = 'phone') => ({
  empty: 'not_mismatch',
  keys: [{ key, format_code: 'phone', steps: [{ op: 'remove', pattern: '[^0-9]' }] }],
})

const dateRule = () => ({
  empty: 'not_mismatch',
  keys: [
    {
      key: 'birth_date',
      format_code: 'date',
      steps: [
        {
          op: 'date',
          patterns: [
            { regex: '^(\\d{4})[.\\-/]?(\\d{2})[.\\-/]?(\\d{2})$', groups: ['year', 'month', 'day'] },
            { regex: '^(\\d{2})[.\\-/]?(\\d{2})[.\\-/]?(\\d{2})$', groups: ['yy', 'month', 'day'] },
          ],
        },
      ],
    },
  ],
})

const noStepsRule = () => ({ empty: 'not_mismatch', keys: [{ key: 'name', format_code: 'name' }] })

describe('priorValueFor', () => {
  it('칸에 짝지어진 prior_info_key 값을 다듬어 돌려준다', () => {
    expect(priorValueFor(field('phone'), { phone: '  010-1234-5678  ' })).toBe('010-1234-5678')
  })
  it('짝지어진 키가 없으면 빈 문자열', () => {
    expect(priorValueFor({}, { phone: '010-1234-5678' })).toBe('')
  })
  it('저장된 값이 없거나 문자열이 아니면 빈 문자열', () => {
    expect(priorValueFor(field('phone'), {})).toBe('')
    expect(priorValueFor(field('phone'), { phone: undefined })).toBe('')
    expect(priorValueFor(field('phone'), { phone: 123 })).toBe('')
  })
})

describe('isMismatch — 일치', () => {
  it('표기만 다르고 규칙을 적용하면 같은 값이면 불일치가 아니다', () => {
    const rules = digitsOnly()
    expect(isMismatch(field('phone'), '01012345678', { phone: '010-1234-5678' }, rules)).toBe(false)
  })
  it('규칙이 없는(steps 미지정) 칸은 다듬은 값 그대로 비교해 같으면 일치', () => {
    const rules = noStepsRule()
    expect(isMismatch(field('name'), ' 홍길동 ', { name: '홍길동' }, rules)).toBe(false)
  })
})

describe('isMismatch — 불일치', () => {
  it('정규화해도 값이 다르면 true', () => {
    const rules = digitsOnly()
    expect(isMismatch(field('phone'), '010-9999-9999', { phone: '010-1234-5678' }, rules)).toBe(true)
  })
  it('날짜 표기가 달라도 날짜 값이 다르면 true', () => {
    const rules = dateRule()
    expect(isMismatch(field('birth_date'), '1990.01.02', { birth_date: '1990-01-01' }, rules)).toBe(true)
  })
  it('날짜 표기만 다르고 값이 같으면 false(불일치 아님)', () => {
    const rules = dateRule()
    expect(isMismatch(field('birth_date'), '19900101', { birth_date: '1990-01-01' }, rules)).toBe(false)
  })
})

describe('isMismatch — 값 없음', () => {
  const rules = digitsOnly()
  it('지금 쓴 값이 없으면(빈 문자열) false', () => {
    expect(isMismatch(field('phone'), '', { phone: '010-1234-5678' }, rules)).toBe(false)
  })
  it('지금 쓴 값이 null/undefined 여도 false', () => {
    expect(isMismatch(field('phone'), null, { phone: '010-1234-5678' }, rules)).toBe(false)
    expect(isMismatch(field('phone'), undefined, { phone: '010-1234-5678' }, rules)).toBe(false)
  })
  it('저장된 사전 정보 값이 없으면 false', () => {
    expect(isMismatch(field('phone'), '010-1234-5678', {}, rules)).toBe(false)
  })
  it('저장된 값이 공백만 있어도 "없음"으로 보고 false', () => {
    expect(isMismatch(field('phone'), '010-1234-5678', { phone: '   ' }, rules)).toBe(false)
  })
})

describe('isMismatch — 경계값 / 규칙 없음', () => {
  it('칸에 prior_info_key 가 없으면 false', () => {
    expect(isMismatch({}, '010-1234-5678', { phone: '010-9999-9999' }, digitsOnly())).toBe(false)
  })
  it('이 칸 키에 해당하는 규칙을 못 찾으면 실제로 다르더라도 false', () => {
    const rules = digitsOnly('address') // phone 칸인데 규칙은 address 키만 있음
    expect(isMismatch(field('phone'), '010-9999-9999', { phone: '010-1234-5678' }, rules)).toBe(false)
  })
  it('rules 자체가 없으면(null) false', () => {
    expect(isMismatch(field('phone'), '010-9999-9999', { phone: '010-1234-5678' }, null)).toBe(false)
  })
  it('지금 쓴 날짜가 형식에 안 맞아 읽히지 않으면(쓰는 중 등) false', () => {
    const rules = dateRule()
    expect(isMismatch(field('birth_date'), '1990-13-01', { birth_date: '1990-01-01' }, rules)).toBe(false)
  })
  it('두 자리 연도는 올해 두 자리보다 크면 1900년대로 읽는다', () => {
    const rules = dateRule()
    // '900101' → 19900101, '1990-01-01' 과 같은 날
    expect(isMismatch(field('birth_date'), '900101', { birth_date: '1990-01-01' }, rules)).toBe(false)
  })
  it('모르는 step op 가 오면 비교를 포기하고 false', () => {
    const rules = { empty: 'not_mismatch', keys: [{ key: 'phone', steps: [{ op: 'no_such_op' }] }] }
    expect(isMismatch(field('phone'), '010-1234-5678', { phone: '010-9999-9999' }, rules)).toBe(false)
  })
})
