// 서버의 채팅 API를 호출하는 파일

// 서버가 돌려주는 응답의 모양
type ChatResponse = {
  reply: string
}

// 서버에 보내는 대화 한 줄의 모양
export type ApiMessage = {
  role: 'user' | 'assistant'
  content: string
}

// 비밀번호가 틀렸을 때(401) 에러
export class UnauthorizedError extends Error {
  remaining: number

  constructor(remaining: number) {
    super('비밀번호가 틀림')
    this.remaining = remaining
  }
}

// 시도 횟수를 넘겨 제한됐을 때(429) 에러
export class LockedError extends Error {
  retryAfter: number

  constructor(retryAfter: number) {
    super('비밀번호 시도 제한')
    this.retryAfter = retryAfter
  }
}

// 응답이 실패면 상태 코드에 맞는 에러를 던짐
async function throwIfFailed(response: Response): Promise<void> {
  if (response.status === 401) {
    const data = await response.json()
    throw new UnauthorizedError(data.detail.remaining)
  }

  if (response.status === 429) {
    const data = await response.json()
    throw new LockedError(data.detail.retryAfter)
  }

  if (!response.ok) {
    throw new Error('서버 응답 오류: ' + response.status)
  }
}

// 대화 목록을 서버에 보내고 AI의 답장 글을 받아옴
export async function sendChat(messages: ApiMessage[], password: string): Promise<string> {
  const response = await fetch('/api/chat', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-App-Password': password,
    },
    body: JSON.stringify({ messages }),
  })

  await throwIfFailed(response)

  const data: ChatResponse = await response.json()
  return data.reply
}

// 비밀번호가 맞는지 서버에 확인
export async function checkPassword(password: string): Promise<void> {
  const response = await fetch('/api/auth', {
    method: 'POST',
    headers: { 'X-App-Password': password },
  })

  await throwIfFailed(response)
}