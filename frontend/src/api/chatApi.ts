// 서버의 채팅 API를 호출하는 파일

// 서버가 돌려주는 응답의 모양
type ChatResponse = {
  reply: string
}

// 비밀번호가 틀렸을 때(401) 에러
export class UnauthorizedError extends Error {}

// 응답이 실패면 상태 코드에 맞는 에러를 던짐
function throwIfFailed(response: Response): void {
  if (response.status === 401) {
    throw new UnauthorizedError('비밀번호가 틀림')
  }

  if (!response.ok) {
    throw new Error('서버 응답 오류: ' + response.status)
  }
}

// 메시지를 서버에 보내고 AI의 답장 글을 받아옴
export async function sendChat(message: string, password: string): Promise<string> {
  const response = await fetch('/api/chat', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-App-Password': password,
    },
    body: JSON.stringify({ message }),
  })

  throwIfFailed(response)

  const data: ChatResponse = await response.json()
  return data.reply
}

// 비밀번호가 맞는지 서버에 확인
export async function checkPassword(password: string): Promise<void> {
  const response = await fetch('/api/auth', {
    method: 'POST',
    headers: { 'X-App-Password': password },
  })

  throwIfFailed(response)
}