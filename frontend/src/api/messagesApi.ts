import type { ChatMessage, MessageDiagnosis } from '../types/chat'
import type { ReportPayload } from '../types/report'
import { SessionExpiredError } from './authApi'

// 서버에 저장된 대화를 불러오고, 새 질문을 보내고, 대화를 지우는 API를 호출하는 파일

// 서버가 돌려주는 대화 한 줄의 모양
type ServerMessage = {
  id: number
  role: 'user' | 'assistant'
  content: string
  createdAt: string
  diagnosis: MessageDiagnosis | null
  report?: ReportPayload | null
}

// 새 질문을 보낸 뒤 서버가 돌려주는 응답의 모양
type PostMessageResponse = {
  userMessage: ServerMessage
  assistantMessage: ServerMessage
}

// 서버의 대화 한 줄을 화면에서 쓰는 모양으로 바꿈
export function toChatMessage(message: ServerMessage): ChatMessage {
  return {
    id: message.id,
    role: message.role,
    text: message.content,
    diagnosis: message.diagnosis,
    report: message.report ?? null,
  }
}

// 응답이 실패면 에러를 던짐 (401은 세션 만료 에러)
function checkResponse(response: Response): void {
  if (response.status === 401) {
    throw new SessionExpiredError()
  }

  if (!response.ok) {
    throw new Error('서버 응답 오류: ' + response.status)
  }
}

// 서버가 보낸 사용 한도 초과 문구를 message로 가진 에러 (429)
export class UsageLimitError extends Error {}

// 내 대화 전체를 오래된 순으로 불러옴 (로그인 쿠키는 브라우저가 자동으로 보냄)
export async function fetchMessages(): Promise<ChatMessage[]> {
  const response = await fetch('/api/messages')
  checkResponse(response)

  const data: ServerMessage[] = await response.json()
  return data.map(toChatMessage)
}

// 새 질문을 보내고, 서버에 저장된 질문과 답변을 받아옴
export async function postMessage(
  content: string,
): Promise<{ userMessage: ChatMessage; assistantMessage: ChatMessage }> {
  const response = await fetch('/api/messages', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ content }),
  })

  // 429이고 서버가 문구(detail)를 주면 그 문구로 에러를 던짐. 아니면 아래 기존 처리로 넘어감
  if (response.status === 429) {
    try {
      const body = await response.json()
      if (typeof body?.detail === 'string') throw new UsageLimitError(body.detail)
    } catch (error) {
      if (error instanceof UsageLimitError) throw error
    }
  }
  checkResponse(response)

  const data: PostMessageResponse = await response.json()
  return {
    userMessage: toChatMessage(data.userMessage),
    assistantMessage: toChatMessage(data.assistantMessage),
  }
}

// 서버에 저장된 내 대화를 모두 지움 (성공하면 204, 돌려받는 내용 없음)
export async function deleteMessages(): Promise<void> {
  const response = await fetch('/api/messages', { method: 'DELETE' })
  checkResponse(response)
}
