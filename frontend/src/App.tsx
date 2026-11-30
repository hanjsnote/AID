import type { ChatMessage } from './types/chat'

function App() {
  const messages: ChatMessage[] = [
    { id: 1, role: 'user', text: '안녕' },
    { id: 2, role: 'assistant', text: '안녕하세요' },
  ]

  return (
    <div className="app">
      <h1>AID</h1>
      {messages.map((message) => (
        <div key={message.id}>
          <strong>{message.role}</strong>: {message.text}
        </div>
      ))}
    </div>
  )
}

export default App