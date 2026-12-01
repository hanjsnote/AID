// 서버의 채팅 API를 호출하는 파일

// 서버가 돌려주는 응답의 모양
type ChatResponse = {
  reply: string
}

// 메시지를 서버에 보내고 AI의 답장 글을 받아옴
export async function sendChat(message: string): Promise<string> {
  const response = await fetch('/api/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message }),
  })

  if (!response.ok) {
    throw new Error('서버 응답 오류: ' + response.status)
  }

  const data: ChatResponse = await response.json()
  return data.reply
}