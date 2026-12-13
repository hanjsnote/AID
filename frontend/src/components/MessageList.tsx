import { useEffect, useRef } from 'react'
import type { ChatMessage } from '../types/chat'

// 부모 컴포넌트(App)로부터 전달받는 대화 목록과 다시 시도·실행 목록 추가 동작

type MessageListProps = {
  messages: ChatMessage[]
  // 다시 시도 버튼을 누르면 실패 안내 메시지의 id를 부모 컴포넌트에 전달
  onRetry: (errorId: number) => void
  // 실행 목록에 추가 버튼을 누르면 진단 id를 부모 컴포넌트에 전달
  onRecordClick: (diagnosisId: number) => void
}

// 전달받은 메시지를 순서대로 화면에 표시
// 메시지를 직접 추가하거나 수정하지 않고 전달받은 내용만 보여주는 역할
function MessageList(props: MessageListProps) {
  const messages = props.messages
  const messagesEndRef = useRef<HTMLDivElement | null>(null)

  // 맨 아래 메시지의 id
  const lastMessageId = messages[messages.length - 1]?.id

  // 맨 아래 메시지가 바뀌면 맨 아래로 스크롤 (예전 답변의 실행 목록 표시만 바뀔 때는 그대로)
  useEffect(() => {
    const end = messagesEndRef.current
    if (end) {
      end.scrollIntoView({ behavior: 'smooth' })
    }
  }, [lastMessageId])

  return (                                   // ← 컴포넌트의 return (1)
    <div className="chat-messages">
      {messages.map((message, index) => {
        const showRetry = message.isError && index === messages.length - 1
        const diagnosis = message.role === 'assistant' ? message.diagnosis : null

        return (                             // ← map 안의 return (2)
          <div key={message.id} className={`chat-message chat-message-${message.role}`}>
            <div className="chat-message-bubble">
              {message.text}
              {showRetry && (
                <button
                  type="button"
                  className="retry-button"
                  onClick={() => props.onRetry(message.id)}
                >
                  다시 시도
                </button>
              )}
            </div>
            {diagnosis && (
              <div className="record-area">
                {diagnosis.recorded ? (
                  <span className="record-done">실행 목록에 있음 ✓</span>
                ) : (
                  <button
                    type="button"
                    className="record-button"
                    onClick={() => props.onRecordClick(diagnosis.id)}
                  >
                    실행 목록에 추가
                  </button>
                )}
              </div>
            )}
          </div>
        )
      })}
      <div ref={messagesEndRef} />
    </div>
  )
}

export default MessageList