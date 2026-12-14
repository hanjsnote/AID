import type { CurrentUser } from '../types/auth'

// 서버의 로그인 관련 API(로그인, 로그아웃, 내 정보 확인, 비밀번호 변경)를 호출하는 파일

// 아이디 또는 비밀번호가 틀렸을 때(로그인 401) 에러
export class LoginFailedError extends Error {
  remaining: number

  constructor(remaining: number) {
    super('아이디 또는 비밀번호가 틀림')
    this.remaining = remaining
  }
}

// 시도 횟수를 넘겨 제한됐을 때(로그인 429) 에러
export class LockedError extends Error {
  retryAfter: number

  constructor(retryAfter: number) {
    super('로그인 시도 제한')
    this.retryAfter = retryAfter
  }
}

// 로그인이 안 되어 있거나 세션이 만료됐을 때(/me, /api/messages 401) 에러
export class SessionExpiredError extends Error {
  constructor() {
    super('로그인이 필요함')
  }
}

// 응답 본문을 JSON으로 읽고, 읽지 못하면 빈 값을 돌려줌
async function readJson(response: Response): Promise<any> {
  try {
    return await response.json()
  } catch {
    return {}
  }
}

// 아이디와 비밀번호로 로그인 (성공하면 서버가 쿠키를 심어 줌)
export async function login(username: string, password: string): Promise<void> {
  const response = await fetch('/api/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  })

  if (response.status === 401) {
    const data = await readJson(response)
    throw new LoginFailedError(Number(data?.detail?.remaining ?? 0))
  }

  if (response.status === 429) {
    const data = await readJson(response)
    throw new LockedError(Number(data?.detail?.retryAfter ?? 60))
  }

  if (!response.ok) {
    throw new Error('서버 응답 오류: ' + response.status)
  }
}

// 로그아웃 요청 (실패해도 에러를 던지지 않음. 화면은 항상 로그아웃함)
export async function logout(): Promise<void> {
  try {
    await fetch('/api/auth/logout', { method: 'POST' })
  } catch {
    // 네트워크 오류는 무시
  }
}

// 지금 로그인한 사용자 정보를 서버에서 가져옴
export async function fetchMe(): Promise<CurrentUser> {
  const response = await fetch('/api/auth/me')

  if (response.status === 401) {
    throw new SessionExpiredError()
  }

  if (!response.ok) {
    throw new Error('서버 응답 오류: ' + response.status)
  }

  return (await response.json()) as CurrentUser
}

// 비밀번호를 바꾸지 못했을 때 보여 줄 문구
const PASSWORD_FAILED_MESSAGE = '비밀번호를 바꾸지 못했어요.'

// 내 비밀번호를 바꿈. 서버가 이유를 알려 주면 그 문구를 에러로 던짐
export async function changePassword(currentPassword: string, newPassword: string): Promise<void> {
  let response: Response
  try {
    response = await fetch('/api/auth/password', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ currentPassword, newPassword }),
    })
  } catch {
    throw new Error(PASSWORD_FAILED_MESSAGE)
  }

  if (response.status === 204) return

  if (response.status === 401) {
    throw new SessionExpiredError()
  }

  const data = await readJson(response)
  throw new Error(typeof data?.detail === 'string' ? data.detail : PASSWORD_FAILED_MESSAGE)
}
