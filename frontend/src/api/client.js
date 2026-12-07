// FastAPI 서버 호출용 fetch 래퍼.
// 개발 중에는 vite.config.js 프록시가 /api 를 FastAPI로 넘긴다.
// LLM(OpenAI) 호출은 프론트에서 하지 않는다. 항상 FastAPI를 거친다.

/**
 * 서버 오류. code 는 각 API 문서(AI-plan docs/api/*-API.md)의 오류 코드 (예: FILE_TYPE_NOT_ALLOWED),
 * 연결 실패는 NETWORK_ERROR
 */
export class ApiError extends Error {
  constructor(message, { status = null, code = null, errors = null, fieldIds = null } = {}) {
    super(message)
    this.status = status
    this.code = code
    // FIELDS_INVALID 등에서 함께 오는 [{ field_id, code }]
    this.errors = errors
    // PII_REMAINING·ANSWERS_INCOMPLETE 에서 함께 오는 칸 id 목록 (REVIEW-PRIVACY-API.md 항목 3)
    this.fieldIds = fieldIds
  }
}

export async function request(path, { body, ...options } = {}) {
  const isForm = body instanceof FormData
  let res
  try {
    res = await fetch(`/api${path}`, {
      ...options,
      headers: isForm ? options.headers : { 'Content-Type': 'application/json', ...options.headers },
      body: isForm || body === undefined ? body : JSON.stringify(body),
    })
  } catch {
    // 서버가 꺼져 있거나 네트워크 오류 (DESIGN.md "오류" 상태: "서버 연결 실패")
    throw new ApiError('서버 연결 실패', { code: 'NETWORK_ERROR' })
  }

  if (!res.ok) {
    let message = `요청 실패 (${res.status})`
    let code = null
    let errors = null
    let fieldIds = null
    try {
      const data = await res.json()
      if (typeof data.detail === 'string') {
        // FastAPI 기본 HTTPException 형식: { "detail": "..." }. 우리 서버는 이 모양을 쓰지 않는다
        message = data.detail
      } else if (data.detail && typeof data.detail.code === 'string') {
        // 우리 서버의 오류 형식 (DOC-UPLOAD-API.md 공통 규칙): { "detail": { "code": "..." } }
        // FIELDS_INVALID 는 detail.errors, PII_REMAINING·ANSWERS_INCOMPLETE 는 detail.field_ids 를 함께 준다
        code = data.detail.code
        message = code
        if (Array.isArray(data.detail.errors)) errors = data.detail.errors
        if (Array.isArray(data.detail.field_ids)) fieldIds = data.detail.field_ids
      } else if (Array.isArray(data.errors)) {
        // 최상위 errors. 지금 서버는 오류 응답에 이 모양을 쓰지 않는다 (errors 는 detail 안에만 온다)
        errors = data.errors
      }
    } catch {
      // 본문이 JSON이 아니면 기본 메시지 사용
    }
    // FastAPI 기본 422(본문 검증 실패)는 { "detail": [...] }(배열)라 위 어느 분기에도 걸리지 않고
    // code 없이 '요청 실패 (422)'가 된다. 서버가 400 코드로 바꿔 주는 경로(main.py validation_error)만 코드가 있다
    // 서버가 꺼져 있으면 fetch 자체는 성공하고 Vite 프록시가 502 등을 돌려준다
    if (!code && [502, 503, 504].includes(res.status)) {
      code = 'NETWORK_ERROR'
      message = '서버 연결 실패'
    }
    throw new ApiError(message, { status: res.status, code, errors, fieldIds })
  }

  return res.status === 204 ? null : res.json()
}
