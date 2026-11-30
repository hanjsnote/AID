import { useState, type SubmitEvent } from 'react'
import type { ChatMessage } from './types/chat'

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
      {messages.map((message) => (
        <div key={message.id}>
          <strong>{message.role}</strong>: {message.text}
        </div>
      ))}
      <form onSubmit={handleSubmit}>
        <input value={query} onChange={(e) => setQuery(e.target.value)} />
        <button type="submit">전송</button>
      </form>
    </div>
  )
}

export default App