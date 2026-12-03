// 서술형 답변 검토 화면(AnswerReviewPage)의 'AI 검토 받기' 버튼 조건.
// 선택 서술형 칸 결정(AI-plan docs/decisions/l1-direction-and-optional-long-text.md 2절)과
// 서버 backend/app/review.py request_review 순서를 따른다.
// - 빈 필수 칸이 있으면 서버가 400 ANSWER_EMPTY 로 막는다. 화면도 버튼을 끈다
// - required 가 false 인 칸만 선택 칸이다. null(미정)은 서버와 같이 필수로 본다
// - 서술형 답변이 모두 빈 선택 칸이면 서버는 L3 를 부르지 않고 횟수도 세지 않은 채 검토를 끝낸다.
//   이 검사가 검토 한도(409 REVIEW_LIMIT_EXCEEDED) 검사보다 먼저라서, 한도를 다 쓴 뒤에도 이 경우는 검토를 마칠 수 있다

export const isEmptyAnswer = (answer) => !answer.value?.trim()

const isOptional = (answer) => answer.required === false

export const emptyRequiredAnswers = (answers) => answers.filter((a) => !isOptional(a) && isEmptyAnswer(a))

export const skippedOptionalAnswers = (answers) => answers.filter((a) => isOptional(a) && isEmptyAnswer(a))

// 서버가 L3·횟수 없이 끝내는 경우: 서술형 칸이 하나 이상이고 모두 빈 선택 칸
export const onlyEmptyOptional = (answers) =>
  answers.length > 0 && answers.every((a) => isOptional(a) && isEmptyAnswer(a))

export function canRequestReview({ answers, busy = false, limitReached = false, hasHandler = true }) {
  if (!hasHandler || busy || answers.length === 0) return false
  if (emptyRequiredAnswers(answers).length > 0) return false
  // 한도를 다 썼어도 모두 빈 선택 칸이면 횟수를 쓰지 않으므로 막지 않는다
  return !limitReached || onlyEmptyOptional(answers)
}
