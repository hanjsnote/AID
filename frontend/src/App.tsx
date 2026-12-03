import { useState } from 'react'
import './App.css'
import type { ChatMessage } from './types/chat'
import MessageList from './components/MessageList'
import ChatInput from './components/ChatInput'
import { sendChat } from './api/chatApi'

// 앱의 최상위 컴포넌트 파일. 상태를 관리하고 화면 조각을 조립

function App() {
  const [messages, setMessages] = useState<ChatMessage[]>([])

  // 답장을 기다리는 중인지 저장
  const [isLoading, setIsLoading] = useState(false)

  // 서버에 메시지를 보내고 받은 답장(실패시 안내 문구)을 대화 목록에 추가
  const requestReply = async (text: string) => {
    setIsLoading(true)

    try {
      const reply = await sendChat(text)
      setMessages((prev) => [...prev, { id: Date.now() + 1, role: 'assistant', text: reply }])
    } catch {
      setMessages((prev) => [
        ...prev,
        {
          id: Date.now() + 1,
          role: 'assistant',
          text: '답변을 받지 못했어요. 잠시 후 다시 시도해 주세요.',
          isError: true,
        },
      ])
    } finally {
      setIsLoading(false)
    }
  }

  // 메시지를 전송하면 실행된다.
  // 사용자의 메시지를 먼저 화면에 추가하고, 서버에서 받은 답장을 이어서 추가한다.
  const handleSend = async (text: string) => {
    setMessages((prev) => [...prev, { id: Date.now(), role: 'user', text: text }])
    await requestReply(text)
  }

  // 다시 시도 버튼을 누르면 실패한 질문을 서버에 다시 요청
  const handleRetry = async (errorId: number) => {
    const errorIndex = messages.findIndex((message) => message.id === errorId)
    const question = messages[errorIndex - 1]
    if (!question) return

    setMessages((prev) => prev.filter((message) => message.id !== errorId))
    await requestReply(question.text)
  }

  // 주고받은 메시지가 하나라도 있는지 확인
  const hasMessages = messages.length > 0

  return (
    <div className="app">
      <header className="app-header">
        <h1>AID</h1>
      </header>
      <main className="app-main">
        <div className="chat-layout">
          {hasMessages && <MessageList messages={messages} onRetry={handleRetry} />}
          <ChatInput onSend={handleSend} isLoading={isLoading} />
        </div>
      </main>
    </div>
  )
}

export default App