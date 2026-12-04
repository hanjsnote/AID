import { useState } from 'react'
import './App.css'
import type { ChatMessage } from './types/chat'
import MessageList from './components/MessageList'
import ChatInput from './components/ChatInput'
import { checkPassword, LockedError, sendChat, UnauthorizedError } from './api/chatApi'
import PasswordForm from './components/PasswordForm'
import type { ApiMessage } from './api/chatApi'

// 앱의 최상위 컴포넌트 파일. 상태를 관리하고 화면 조각을 조립

// 비밀번호 관련 에러를 화면에 보여줄 문구로 바꿈
function toPasswordMessage(error: UnauthorizedError | LockedError): string {
  if (error instanceof LockedError) {
    const minutes = Math.ceil(error.retryAfter / 60)
    return `시도 횟수를 넘었어요. 약 ${minutes}분 뒤에 다시 시도해 주세요.`
  }

  return `비밀번호가 틀렸어요. ${error.remaining}번 남음`
}

// 화면의 대화 목록에서 에러 안내를 빼고 서버에 보낼 모양으로 바꿈
function toApiMessages(messages: ChatMessage[]): ApiMessage[] {
  return messages
    .filter((message) => !message.isError)
    .map((message) => ({
      role: message.role,
      content: message.role === 'assistant' ? message.text.slice(0, 8000) : message.text, // 앞 8,000 글자까지
    }))
}

function App() {
  const [messages, setMessages] = useState<ChatMessage[]>([])

  // 답장을 기다리는 중인지 저장
  const [isLoading, setIsLoading] = useState(false)

  // 비밀번호 저장, 처음에는 sessionStorage에 남은 값을 읽음
  const [password, setPassword] = useState(() => sessionStorage.getItem('appPassword') ?? '')

  // 비밀번호 입력 화면에 보여줄 안내 문구
  const [passwordError, setPasswordError] = useState('')

  // 입력한 비밀번호를 서버에 확인하고, 맞으면 저장한 뒤 채팅 화면으로 전환
  const handlePasswordSubmit = async (value: string) => {
    setPasswordError('')

    // 헤더에 담을 수 없는 글자(한글 등)와 공백은 미리 안내
    if (!/^[\x21-\x7e]+$/.test(value)) {
      setPasswordError('영문, 숫자, 기호만 입력해 주세요.')
      return
    }

    try {
      await checkPassword(value)
      sessionStorage.setItem('appPassword', value)
      setPassword(value)
    } catch (error) {
      if (error instanceof UnauthorizedError || error instanceof LockedError) {
        setPasswordError(toPasswordMessage(error))
      } else {
        setPasswordError('확인하지 못했어요. 잠시 후 다시 시도해 주세요.')
      }
    }
  }

  // 서버에 메시지를 보내고 받은 답장(실패시 안내 문구)을 대화 목록에 추가
  const requestReply = async (history: ChatMessage[]) => {
    setIsLoading(true)

    try {
      const reply = await sendChat(toApiMessages(history), password)
      setMessages((prev) => [...prev, { id: Date.now() + 1, role: 'assistant', text: reply }])
    } catch (error) {
      let errorText = '답변을 받지 못했어요. 잠시 후 다시 시도해 주세요.'

      // 비밀번호가 틀리면 저장한 값을 지우고 입력 화면으로 전환
      if (error instanceof UnauthorizedError || error instanceof LockedError) {
        sessionStorage.removeItem('appPassword')
        setPassword('')
        setPasswordError(toPasswordMessage(error))
        errorText = '비밀번호 확인이 필요했어요. 다시 시도해 주세요.'
      }

      setMessages((prev) => [
        ...prev,
        { id: Date.now() + 1, role: 'assistant', text: errorText, isError: true },
      ])
    } finally {
      setIsLoading(false)
    }
  }

  // 메시지를 전송하면 실행된다.
  // 사용자의 메시지를 먼저 화면에 추가하고, 서버에서 받은 답장을 이어서 추가한다.
  const handleSend = async (text: string) => {
  const userMessage: ChatMessage = { id: Date.now(), role: 'user', text }
  setMessages((prev) => [...prev, userMessage])
  await requestReply([...messages, userMessage])
}

  // 다시 시도 버튼을 누르면 실패한 질문을 서버에 다시 요청
  const handleRetry = async (errorId: number) => {
    const errorIndex = messages.findIndex((message) => message.id === errorId)
    const question = messages[errorIndex - 1]
    if (!question) return

    setMessages((prev) => prev.filter((message) => message.id !== errorId))
    await requestReply(messages.slice(0, errorIndex)) // 에러 말풍선 앞까지만
  }

  // 주고받은 메시지가 하나라도 있는지 확인
  const hasMessages = messages.length > 0

  return (
    <div className="app">
      <header className="app-header">
        <h1>AID</h1>
      </header>
      <main className="app-main">
        {password ? (
          <div className="chat-layout">
            {hasMessages && <MessageList messages={messages} onRetry={handleRetry} />}
            <ChatInput onSend={handleSend} isLoading={isLoading} />
          </div>
        ) : (
          <PasswordForm onSubmit={handlePasswordSubmit} errorMessage={passwordError} />
        )}
      </main> 
    </div>
  )
}

export default App