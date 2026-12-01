import MessageList from './components/MessageList'
import { useState, type SubmitEvent } from 'react'
import type { ChatMessage } from './types/chat'

// 앱의 최상위 컴포넌트 파일. 상태를 관리하고 화면 조각을 조립한다

function App() {
  const [query, setQuery] = useState('')
  const [messages, setMessages] = useState<ChatMessage[]>([])

  const handleSubmit = (e: SubmitEvent<HTMLFormElement>) => {
    e.preventDefault()
    const userText = query.trim()
    if (!userText) return

    const now = Date.now()
    setMessages((prev) => [
      ...prev,
      { id: now, role: 'user', text: userText },
      { id: now + 1, role: 'assistant', text: userText },
    ])
    setQuery('')
  }

  return (
    <div className="app">
      <h1>AID</h1>
      <MessageList messages={messages} />

      <form onSubmit={handleSubmit}>
        <input value={query} onChange={(e) => setQuery(e.target.value)} />
        <button type="submit">전송</button>
      </form>
    </div>
  )
}

export default App