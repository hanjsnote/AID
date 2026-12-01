import { useState } from 'react'
import './App.css'
import type { ChatMessage } from './types/chat'
import MessageList from './components/MessageList'
import ChatInput from './components/ChatInput'

// 앱의 최상위 컴포넌트 파일. 상태를 관리하고 화면 조각을 조립

function App() {
  const [messages, setMessages] = useState<ChatMessage[]>([])

  // 메시지를 전송하면 실행된다.
  // 사용자의 메시지와 AI의 응답을 대화 목록에 추가한다.
  const handleSend = (text: string) => {
    const now = Date.now()
    setMessages((prev) => [
      ...prev,
      { id: now, role: 'user', text: text },
      { id: now + 1, role: 'assistant', text: text },
    ])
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
          {hasMessages && <MessageList messages={messages} />} 
          <ChatInput onSend={handleSend} />
        </div>
      </main>
    </div>
  )
}

export default App