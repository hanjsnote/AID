import { SessionExpiredError } from './authApi'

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

// 대화 목록을 서버에 보내고 AI의 답장 글을 받아옴 (로그인 쿠키는 브라우저가 자동으로 보냄)
export async function sendChat(messages: ApiMessage[]): Promise<string> {
  const response = await fetch('/api/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ messages }),
  })

  if (response.status === 401) {
    throw new SessionExpiredError()
  }

  if (!response.ok) {
    throw new Error('서버 응답 오류: ' + response.status)
  }

  const data: ChatResponse = await response.json()
  return data.reply
}
