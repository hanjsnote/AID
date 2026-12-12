import { useEffect, useState } from 'react'
import './App.css'
import type { ChatMessage } from './types/chat'
import type { CurrentUser } from './types/auth'
import MessageList from './components/MessageList'
import ChatInput from './components/ChatInput'
import { sendChat } from './api/chatApi'
import { fetchMe, login, logout, LockedError, LoginFailedError, SessionExpiredError } from './api/authApi'
import LoginForm from './components/LoginForm'
import HeaderMenu from './components/HeaderMenu'
import type { ApiMessage } from './api/chatApi'

// 앱의 최상위 컴포넌트 파일. 상태를 관리하고 화면 조각을 조립

// 로그인 실패 에러를 화면에 보여줄 문구로 바꿈
function toLoginMessage(error: unknown): string {
  if (error instanceof LockedError) {
    const minutes = Math.ceil(error.retryAfter / 60)
    return `시도 횟수를 넘었어요. 약 ${minutes}분 뒤에 다시 시도해 주세요.`
  }

  if (error instanceof LoginFailedError) {
    return `아이디 또는 비밀번호가 틀렸어요. ${error.remaining}번 남음`
  }

  return '확인하지 못했어요. 잠시 후 다시 시도해 주세요.'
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

  // 로그인 상태: 확인 중 / 로그아웃 / 로그인
  const [authStatus, setAuthStatus] = useState<'checking' | 'loggedOut' | 'loggedIn'>('checking')

  // 로그인한 사용자 (세션이 만료돼도 지우지 않고, 다른 사람인지 비교할 때 씀)
  const [currentUser, setCurrentUser] = useState<CurrentUser | null>(null)

  // 로그인 화면에 보여줄 안내 문구
  const [loginError, setLoginError] = useState('')

  // 로그인 요청 중인지 저장 (중복 클릭 방지)
  const [isLoggingIn, setIsLoggingIn] = useState(false)

  // 처음 들어오면 이미 로그인된 상태인지 서버에 확인
  useEffect(() => {
    let ignore = false

    fetchMe()
      .then((user) => {
        if (ignore) return
        setCurrentUser(user)
        setAuthStatus('loggedIn')
      })
      .catch(() => {
        if (!ignore) setAuthStatus('loggedOut')
      })

    return () => {
      ignore = true
    }
  }, [])

  // 아이디·비밀번호로 로그인하고, 성공하면 사용자 정보를 저장한 뒤 채팅 화면으로 전환
  const handleLogin = async (username: string, password: string) => {
    setLoginError('')
    setIsLoggingIn(true)

    try {
      await login(username, password)
      const user = await fetchMe()

      // 이전과 다른 사용자가 로그인하면 이전 대화를 지움
      if (currentUser && currentUser.username !== user.username) {
        setMessages([])
      }

      setCurrentUser(user)
      setAuthStatus('loggedIn')
    } catch (error) {
      setLoginError(toLoginMessage(error))
    } finally {
      setIsLoggingIn(false)
    }
  }

  // 로그아웃: 서버에 알린 뒤(실패해도) 사용자·대화·안내 문구를 비우고 로그인 화면으로 전환
  const handleLogout = async () => {
    await logout()
    setCurrentUser(null)
    setMessages([])
    setLoginError('')
    setAuthStatus('loggedOut')
  }

  // 서버에 메시지를 보내고 받은 답장(실패시 안내 문구)을 대화 목록에 추가
  const requestReply = async (history: ChatMessage[]) => {
    setIsLoading(true)

    try {
      const reply = await sendChat(toApiMessages(history))
      setMessages((prev) => [...prev, { id: Date.now() + 1, role: 'assistant', text: reply }])
    } catch (error) {
      let errorText = '답변을 받지 못했어요. 잠시 후 다시 시도해 주세요.'

      // 세션이 만료되면 로그인 화면으로 전환 (대화 목록은 그대로 둠)
      if (error instanceof SessionExpiredError) {
        setLoginError('로그인이 만료됐어요. 다시 로그인해 주세요.')
        setAuthStatus('loggedOut')
        errorText = '로그인이 만료됐어요. 다시 로그인한 뒤 다시 시도를 눌러 주세요.'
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
        {authStatus === 'loggedIn' && (
          <HeaderMenu onLogout={handleLogout} isLogoutDisabled={isLoading} />
        )}
      </header>
      <main className="app-main">
        {authStatus === 'loggedIn' && (
          <div className="chat-layout">
            {hasMessages && <MessageList messages={messages} onRetry={handleRetry} />}
            <ChatInput onSend={handleSend} isLoading={isLoading} />
          </div>
        )}
        {authStatus === 'loggedOut' && (
          <LoginForm onSubmit={handleLogin} errorMessage={loginError} isSubmitting={isLoggingIn} />
        )}
      </main> 
    </div>
  )
}

export default App