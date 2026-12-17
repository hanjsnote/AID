import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import './App.css'
import type { ChatMessage } from './types/chat'
import type { CurrentUser } from './types/auth'
import MessageList, { type SavedScroll } from './components/MessageList'
import ChatInput from './components/ChatInput'
import { UsageLimitError, deleteMessages, fetchMessages, postMessage } from './api/messagesApi'
import { fetchMe, login, logout, LockedError, LoginFailedError, SessionExpiredError } from './api/authApi'
import { AlreadyRecordedError, recordDiagnosis } from './api/diagnosesApi'
import {
  postReport,
  ReportUploadError,
  UPLOAD_FAILED_MESSAGE,
  validateReportFile,
} from './api/reportsApi'
import LoginForm from './components/LoginForm'
import HeaderMenu from './components/HeaderMenu'
import ConfirmModal from './components/ConfirmModal'
import NavLinks, { ViewLink } from './components/NavLinks'
import RecordsView from './components/RecordsView'
import InsightsView from './components/InsightsView'
import AccountsView from './components/AccountsView'
import ChangePasswordModal from './components/ChangePasswordModal'
import { readViewFromUrl, VIEW_PATHS, type View } from './view'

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

// 내 대화를 불러옴. 세션 만료는 그대로 던지고, 그 밖의 실패는 빈 대화와 실패 표시를 돌려줌
async function loadConversation(): Promise<{ messages: ChatMessage[]; loadFailed: boolean }> {
  try {
    return { messages: await fetchMessages(), loadFailed: false }
  } catch (error) {
    if (error instanceof SessionExpiredError) throw error
    return { messages: [], loadFailed: true }
  }
}

// 진단 id에 해당하는 채팅 진단·보고서 카드의 "실행 목록에 있음" 값을 바꾼 새 목록을 돌려줌 (해당 없는 메시지는 그대로 둠)
function setRecordedInMessages(
  messages: ChatMessage[],
  diagnosisId: number,
  recorded: boolean,
): ChatMessage[] {
  return messages.map((message) => {
    let next = message

    if (message.diagnosis?.id === diagnosisId) {
      next = { ...next, diagnosis: { ...message.diagnosis, recorded } }
    }

    const report = message.report
    if (report && report.cards.some((card) => card.diagnosisId === diagnosisId)) {
      next = {
        ...next,
        report: {
          ...report,
          cards: report.cards.map((card) =>
            card.diagnosisId === diagnosisId ? { ...card, recorded } : card,
          ),
        },
      }
    }

    return next
  })
}

function App() {
  const [messages, setMessages] = useState<ChatMessage[]>([])

  // 답장을 기다리는 중인지 저장
  const [isLoading, setIsLoading] = useState(false)

  // 저장된 대화를 불러오지 못했는지 저장
  const [loadFailed, setLoadFailed] = useState(false)

  // 로그인 상태: 확인 중 / 로그아웃 / 로그인
  const [authStatus, setAuthStatus] = useState<'checking' | 'loggedOut' | 'loggedIn'>('checking')

  // 로그인한 사용자 (세션이 만료돼도 지우지 않고, 다른 사람인지 비교할 때 씀)
  const [currentUser, setCurrentUser] = useState<CurrentUser | null>(null)

  // 로그인 화면에 보여줄 안내 문구
  const [loginError, setLoginError] = useState('')

  // 로그인 요청 중인지 저장 (중복 클릭 방지)
  const [isLoggingIn, setIsLoggingIn] = useState(false)

  // 대화 내역 삭제 확인 모달이 열려 있는지 저장
  const [isClearModalOpen, setIsClearModalOpen] = useState(false)

  // 대화 내역 삭제를 요청 중인지 저장
  const [isClearing, setIsClearing] = useState(false)

  // 삭제에 실패했을 때 모달에 보여줄 안내 문구
  const [clearError, setClearError] = useState('')

  // 실행 목록에 추가할지 묻는 중인 진단 id (null이면 모달이 닫혀 있음)
  const [recordTargetId, setRecordTargetId] = useState<number | null>(null)

  // 실행 목록에 추가를 요청 중인지 저장
  const [isRecording, setIsRecording] = useState(false)

  // 추가에 실패했을 때 모달에 보여줄 안내 문구
  const [recordError, setRecordError] = useState('')

  // 비밀번호 변경 모달이 열려 있는지 저장
  const [isPasswordModalOpen, setIsPasswordModalOpen] = useState(false)

  // 지금 보고 있는 화면 (처음에는 주소를 읽어 정함)
  const [view, setView] = useState<View>(readViewFromUrl)

  // 스크롤되는 대화 목록 요소 (채팅 화면이 아니면 null)
  const listRef = useRef<HTMLDivElement | null>(null)

  // 채팅 화면을 떠날 때 저장한 스크롤 위치
  const savedScrollRef = useRef<SavedScroll | null>(null)

  // 채팅으로 가서 보여 줄 메시지 id와 진단 id (없으면 null)
  const openTargetRef = useRef<{ messageId: number; diagnosisId: number } | null>(null)

  // 화면이 바뀐 뒤 남은 이동 대상을 비움 (대화 목록이 그려지면 그쪽이 먼저 씀)
  useLayoutEffect(() => {
    openTargetRef.current = null
  }, [view])

  // 맨 아래 메시지의 id (한 번만 등록되는 popstate 처리에서도 읽을 수 있게 ref에 둠)
  const lastMessageIdRef = useRef<number | undefined>(undefined)

  useLayoutEffect(() => {
    lastMessageIdRef.current = messages[messages.length - 1]?.id
  }, [messages])

  // 대화 목록이 화면에 있으면 지금 스크롤 위치를 저장 (채팅이 아닌 화면에서는 저장값을 그대로 둠)
  const saveChatScroll = () => {
    const list = listRef.current
    if (!list) return

    savedScrollRef.current = { top: list.scrollTop, lastMessageId: lastMessageIdRef.current }
  }

  // 열려 있는 확인 모달을 모두 닫고 안내 문구를 지움 (요청 중이어도 닫음)
  const closeModals = () => {
    setIsPasswordModalOpen(false)
    setIsClearModalOpen(false)
    setClearError('')
    setRecordTargetId(null)
    setRecordError('')
  }

  // 뒤로/앞으로 가기를 하면 스크롤 위치를 저장하고 모달을 닫은 뒤 주소에 맞는 화면으로 바꿈
  useEffect(() => {
    const handlePopState = () => {
      saveChatScroll()
      closeModals()
      setView(readViewFromUrl())
    }

    window.addEventListener('popstate', handlePopState)

    return () => {
      window.removeEventListener('popstate', handlePopState)
    }
  }, [])

  // 로그인한 사용자가 마스터인지 확인
  const isMaster = currentUser?.role === 'master'

  // 직원이 계정 관리 화면에 있으면 주소를 "/"로 바꾸고 채팅으로 보냄
  // (첫 진입, 뒤로/앞으로 가기, 다른 계정으로 재로그인에 모두 적용. 화면 전환은 위의 popstate 처리가 함)
  useLayoutEffect(() => {
    if (authStatus !== 'loggedIn' || view !== 'accounts' || isMaster) return

    window.history.replaceState(null, '', VIEW_PATHS.chat)
    window.dispatchEvent(new PopStateEvent('popstate'))
  }, [authStatus, view, isMaster])

  // 링크를 누르면 주소를 바꾸고 화면을 옮김. 이미 그 화면이면 아무것도 하지 않음
  const handleNavigate = (next: View) => {
    if (next === view) return

    saveChatScroll()
    window.history.pushState(null, '', VIEW_PATHS[next])
    closeModals()
    setView(next)
  }

  // 보여 줄 메시지와 진단 id를 기억하고 채팅 화면으로 이동
  const handleOpenMessage = (messageId: number, diagnosisId: number) => {
    openTargetRef.current = { messageId, diagnosisId }
    handleNavigate('chat')
  }

  // 처음 들어오면 로그인 상태를 확인하고, 로그인돼 있으면 내 대화를 불러옴
  useEffect(() => {
    let ignore = false

    const start = async () => {
      let user: CurrentUser
      try {
        user = await fetchMe()
      } catch {
        if (!ignore) setAuthStatus('loggedOut')
        return
      }

      try {
        const conversation = await loadConversation()
        if (ignore) return
        setCurrentUser(user)
        setMessages(conversation.messages)
        setLoadFailed(conversation.loadFailed)
        setAuthStatus('loggedIn')
      } catch {
        if (ignore) return
        setLoginError('로그인이 만료됐어요. 다시 로그인해 주세요.')
        setAuthStatus('loggedOut')
      }
    }

    start()

    return () => {
      ignore = true
    }
  }, [])

  // 아이디·비밀번호로 로그인하고, 필요하면 내 대화를 불러온 뒤 채팅 화면으로 전환
  const handleLogin = async (username: string, password: string) => {
    setLoginError('')
    setIsLoggingIn(true)

    try {
      await login(username, password)
      const user = await fetchMe()

      // 세션 만료 뒤 같은 계정으로 돌아오면 화면의 대화를 그대로 둠
      if (currentUser?.username !== user.username) {
        try {
          const conversation = await loadConversation()
          setMessages(conversation.messages)
          setLoadFailed(conversation.loadFailed)
        } catch {
          // 불러오는 중에 만료되면, 다음 로그인 때 다시 불러오도록 사용자와 대화를 비움
          setCurrentUser(null)
          setMessages([])
          setLoadFailed(false)
          setLoginError('로그인이 만료됐어요. 다시 로그인해 주세요.')
          return
        }
      }

      setCurrentUser(user)
      // 다시 로그인하면 맨 아래부터 보이도록 저장한 스크롤 위치를 비움
      savedScrollRef.current = null
      // 세션 만료 전에 열어 둔 비밀번호 모달이 다시 뜨지 않게 닫음
      setIsPasswordModalOpen(false)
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
    savedScrollRef.current = null
    setCurrentUser(null)
    setMessages([])
    setLoadFailed(false)
    setLoginError('')
    setIsClearModalOpen(false)
    setIsClearing(false)
    setClearError('')
    // 다음 사용자는 채팅부터 보이도록 주소와 화면을 되돌림
    window.history.replaceState(null, '', VIEW_PATHS.chat)
    setView('chat')
    setAuthStatus('loggedOut')
  }

  // 로그인 만료 안내를 남기고 로그인 화면으로 전환
  // (실행 목록이 다시 불러오지 않도록 함수가 바뀌지 않게 둠)
  const handleSessionExpired = useCallback(() => {
    setLoginError('로그인이 만료됐어요. 다시 로그인해 주세요.')
    setAuthStatus('loggedOut')
  }, [])

  // 이전 실패 문구를 지우고 삭제 확인 모달을 엶
  const handleOpenClearModal = () => {
    setClearError('')
    setIsClearModalOpen(true)
  }

  // 삭제하지 않고 모달을 닫음
  const handleCancelClear = () => {
    setIsClearModalOpen(false)
  }

  // 서버의 내 대화를 지우고 화면 대화를 비움. 세션 만료면 로그인 화면으로, 그 밖의 실패면 모달에 안내
  const handleConfirmClear = async () => {
    setIsClearing(true)
    setClearError('')

    try {
      await deleteMessages()
      setMessages([])
      setLoadFailed(false)
      setIsClearModalOpen(false)
    } catch (error) {
      if (error instanceof SessionExpiredError) {
        setIsClearModalOpen(false)
        setLoginError('로그인이 만료됐어요. 다시 로그인해 주세요.')
        setAuthStatus('loggedOut')
      } else {
        setClearError('삭제하지 못했어요. 잠시 후 다시 시도해 주세요.')
      }
    } finally {
      setIsClearing(false)
    }
  }

  // 이전 실패 문구를 지우고 실행 목록 추가 확인 모달을 엶
  const handleOpenRecordModal = (diagnosisId: number) => {
    setRecordError('')
    setRecordTargetId(diagnosisId)
  }

  // 추가하지 않고 모달을 닫음
  const handleCancelRecord = () => {
    setRecordTargetId(null)
    setRecordError('')
  }

  // 진단을 실행 목록에 추가하고 화면 표시를 바꿈. 세션 만료면 로그인 화면으로, 그 밖의 실패면 모달에 안내
  const handleConfirmRecord = async () => {
    const targetId = recordTargetId
    if (targetId === null) return

    setIsRecording(true)
    setRecordError('')

    try {
      await recordDiagnosis(targetId)
      setMessages((prev) => setRecordedInMessages(prev, targetId, true))
      setRecordTargetId(null)
    } catch (error) {
      if (error instanceof AlreadyRecordedError) {
        // 이미 실행 목록에 있으면 성공과 같게 처리
        setMessages((prev) => setRecordedInMessages(prev, targetId, true))
        setRecordTargetId(null)
        setRecordError('')
      } else if (error instanceof SessionExpiredError) {
        setRecordTargetId(null)
        setLoginError('로그인이 만료됐어요. 다시 로그인해 주세요.')
        setAuthStatus('loggedOut')
      } else {
        setRecordError((error as Error).message)
      }
    } finally {
      setIsRecording(false)
    }
  }

  // 실행 목록에서 뺀 진단의 답변에 [실행 목록에 추가] 버튼이 다시 보이게 함
  const handleRecordRemoved = useCallback((diagnosisId: number) => {
    setMessages((prev) => setRecordedInMessages(prev, diagnosisId, false))
  }, [])

  // 질문을 서버에 보냄. 성공하면 임시 질문을 저장된 질문으로 바꾸고 답변을 추가, 실패하면 안내 문구를 추가
  const requestReply = async (text: string, tempId: number) => {
    setIsLoading(true)

    try {
      const { userMessage, assistantMessage } = await postMessage(text)
      setMessages((prev) => [
        ...prev.map((message) => (message.id === tempId ? userMessage : message)),
        assistantMessage,
      ])
    } catch (error) {
      let errorText = '답변을 받지 못했어요. 잠시 후 다시 시도해 주세요.'

      // 세션이 만료되면 로그인 화면으로 전환 (대화 목록은 그대로 둠)
      if (error instanceof SessionExpiredError) {
        setLoginError('로그인이 만료됐어요. 다시 로그인해 주세요.')
        setAuthStatus('loggedOut')
        errorText = '로그인이 만료됐어요. 다시 로그인한 뒤 다시 시도를 눌러 주세요.'
      } else if (error instanceof UsageLimitError) {
        // 사용 한도 초과는 서버 문구를 그대로 보여 줌
        errorText = error.message
      }

      setMessages((prev) => [
        ...prev,
        { id: Date.now() + 1, role: 'assistant', text: errorText, isError: true, diagnosis: null },
      ])
    } finally {
      setIsLoading(false)
    }
  }

  // 메시지를 전송하면 실행된다.
  // 사용자의 메시지를 임시 id로 먼저 화면에 추가하고, 서버에 새 질문만 보낸다.
  const handleSend = async (text: string) => {
    const tempId = Date.now()
    setMessages((prev) => [...prev, { id: tempId, role: 'user', text, diagnosis: null }])
    await requestReply(text, tempId)
  }

  // 엑셀 보고서를 고르면 실행된다. 파일 이름 말풍선을 먼저 추가하고, 검사를 통과하면 서버에 올려 분석 답변을 받는다.
  const handleUploadReport = async (file: File) => {
    if (isLoading || isClearing) return

    const tempId = Date.now()
    setMessages((prev) => [
      ...prev,
      { id: tempId, role: 'user', text: `📎 ${file.name}`, diagnosis: null, report: null },
    ])

    // 파일 종류·크기가 맞지 않으면 서버에 보내지 않고 안내 문구만 보여 줌
    const invalidText = validateReportFile(file)
    if (invalidText) {
      setMessages((prev) => [
        ...prev,
        {
          id: Date.now() + 1,
          role: 'assistant',
          text: invalidText,
          isError: true,
          noRetry: true,
          diagnosis: null,
        },
      ])
      return
    }

    setIsLoading(true)

    try {
      const { userMessage, assistantMessage } = await postReport(file)
      setMessages((prev) => [
        ...prev.map((message) => (message.id === tempId ? userMessage : message)),
        assistantMessage,
      ])
    } catch (error) {
      let errorText = UPLOAD_FAILED_MESSAGE

      if (error instanceof SessionExpiredError) {
        setLoginError('로그인이 만료됐어요. 다시 로그인해 주세요.')
        setAuthStatus('loggedOut')
        errorText = '로그인이 만료됐어요. 다시 로그인한 뒤 파일을 다시 올려 주세요.'
      } else if (error instanceof ReportUploadError) {
        errorText = error.message
      }

      setMessages((prev) => [
        ...prev,
        {
          id: Date.now() + 1,
          role: 'assistant',
          text: errorText,
          isError: true,
          noRetry: true,
          diagnosis: null,
        },
      ])
    } finally {
      setIsLoading(false)
    }
  }

  // 다시 시도 버튼을 누르면 실패한 질문을 서버에 다시 요청
  const handleRetry = async (errorId: number) => {
    const errorIndex = messages.findIndex((message) => message.id === errorId)
    const question = messages[errorIndex - 1]
    if (!question) return

    setMessages((prev) => prev.filter((message) => message.id !== errorId))
    await requestReply(question.text, question.id)
  }

  // 주고받은 메시지가 하나라도 있는지 확인
  const hasMessages = messages.length > 0

  return (
    <div className="app">
      <header className="app-header">
        <h1>
          {authStatus === 'loggedIn' ? (
            <ViewLink to="chat" onNavigate={handleNavigate}>
              AID
            </ViewLink>
          ) : (
            'AID'
          )}
        </h1>
        {authStatus === 'loggedIn' && (
          <div className="header-actions">
            <NavLinks view={view} onNavigate={handleNavigate} />
            <HeaderMenu
              onLogout={handleLogout}
              isLogoutDisabled={isLoading}
              onClearMessages={handleOpenClearModal}
              isClearDisabled={isLoading || !hasMessages}
              isMaster={isMaster}
              onOpenAccounts={() => handleNavigate('accounts')}
              onChangePassword={() => setIsPasswordModalOpen(true)}
            />
          </div>
        )}
      </header>
      <main className="app-main">
        {authStatus === 'loggedIn' && view === 'records' && (
          <RecordsView
            isMaster={currentUser?.role === 'master'}
            onSessionExpired={handleSessionExpired}
            onOpenMessage={handleOpenMessage}
            onRecordRemoved={handleRecordRemoved}
          />
        )}
        {authStatus === 'loggedIn' && view === 'insights' && (
          <InsightsView onSessionExpired={handleSessionExpired} />
        )}
        {authStatus === 'loggedIn' && view === 'accounts' && isMaster && (
          <AccountsView onSessionExpired={handleSessionExpired} />
        )}
        {authStatus === 'loggedIn' && view === 'chat' && (
          <div className="chat-layout">
            {loadFailed && (
              <p className="load-error">대화 내역을 불러오지 못했어요. 새로고침해 주세요.</p>
            )}
            {hasMessages && (
              <MessageList
                messages={messages}
                listRef={listRef}
                savedScrollRef={savedScrollRef}
                openTargetRef={openTargetRef}
                onRetry={handleRetry}
                onRecordClick={handleOpenRecordModal}
              />
            )}
            <ChatInput onSend={handleSend} onUploadReport={handleUploadReport} isLoading={isLoading || isClearing} />
          </div>
        )}
        {authStatus === 'loggedOut' && (
          <LoginForm onSubmit={handleLogin} errorMessage={loginError} isSubmitting={isLoggingIn} />
        )}
      </main>
      <ConfirmModal
        isOpen={isClearModalOpen}
        title="대화 내역 삭제"
        message="대화 내역을 모두 삭제할까요? 진단 기록과 피드백은 남습니다."
        confirmText="삭제"
        cancelText="취소"
        onConfirm={handleConfirmClear}
        onCancel={handleCancelClear}
        isConfirming={isClearing}
        errorMessage={clearError}
      />
      <ConfirmModal
        isOpen={recordTargetId !== null}
        title="실행 목록에 추가"
        message="이 진단을 실행 목록에 추가할까요?"
        confirmText="추가"
        cancelText="취소"
        confirmVariant="primary"
        onConfirm={handleConfirmRecord}
        onCancel={handleCancelRecord}
        isConfirming={isRecording}
        errorMessage={recordError}
      />
      {authStatus === 'loggedIn' && (
        <ChangePasswordModal
          isOpen={isPasswordModalOpen}
          onClose={() => setIsPasswordModalOpen(false)}
          onSessionExpired={handleSessionExpired}
        />
      )}
    </div>
  )
}

export default App