// 화면 테스트 공통 준비: jest-dom 매처(toBeDisabled 등)를 쓰고, 테스트마다 그린 화면을 치운다
import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach } from 'vitest'

afterEach(() => {
  cleanup()
})
