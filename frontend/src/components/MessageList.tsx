import { useLayoutEffect, useRef, useState, type RefObject } from 'react'
import type { ChatMessage } from '../types/chat'
import ReportResult from './ReportResult'

// 대화 목록을 보여주고, 새 메시지나 지정한 메시지로 스크롤하거나 떠날 때의 스크롤 위치를 되돌리는 컴포넌트 파일

// 채팅 화면을 떠날 때 저장하는 값: 스크롤 위치와 그때의 맨 아래 메시지 id
export type SavedScroll = {
  top: number
  lastMessageId: number | undefined
}

// 부모 컴포넌트(App)로부터 전달받는 대화 목록, 스크롤 정보, 다시 시도·실행 목록 추가 동작
type MessageListProps = {
  messages: ChatMessage[]
  // 스크롤되는 목록 요소 (부모가 떠나기 전에 위치를 읽음)
  listRef: RefObject<HTMLDivElement | null>
  // 저장해 둔 스크롤 위치 (복원에 쓰고 나면 비움)
  savedScrollRef: RefObject<SavedScroll | null>
  // 가운데에 보여 줄 메시지 id와 진단 id (쓰고 나면 비움)
  openTargetRef: RefObject<{ messageId: number; diagnosisId: number } | null>
  // 다시 시도 버튼을 누르면 실패 안내 메시지의 id를 부모 컴포넌트에 전달
  onRetry: (errorId: number) => void
  // 실행 목록에 추가 버튼을 누르면 진단 id를 부모 컴포넌트에 전달
  onRecordClick: (diagnosisId: number) => void
}

// 전달받은 메시지를 순서대로 화면에 표시
// 메시지를 직접 추가하거나 수정하지 않고 전달받은 내용만 보여주는 역할
function MessageList(props: MessageListProps) {
  const { messages, listRef, savedScrollRef, openTargetRef } = props
  const messagesEndRef = useRef<HTMLDivElement | null>(null)

  // 잠깐 강조 표시 중인 메시지 id (없으면 null)
  const [highlightId, setHighlightId] = useState<number | null>(null)

  // 잠깐 강조 표시 중인 보고서 카드의 진단 id (없으면 null)
  const [highlightDiagnosisId, setHighlightDiagnosisId] = useState<number | null>(null)

  // 저장한 위치 복원이나 지정한 메시지 이동을 했을 때의 맨 아래 메시지 id
  const restoredIdRef = useRef<number | undefined>(undefined)

  // 맨 아래 메시지의 id
  const lastMessageId = messages[messages.length - 1]?.id

  // 화면에 그려지기 전에 스크롤 위치를 정함.
  // 지정한 진단(없으면 지정한 메시지)이 있으면 그 자리로, 떠난 뒤 새 메시지가 없으면 저장한 위치로,
  // 그 밖에는 맨 아래로 (실행 목록 표시만 바뀔 때는 그대로)
  useLayoutEffect(() => {
    const saved = savedScrollRef.current
    savedScrollRef.current = null
    const target = openTargetRef.current
    openTargetRef.current = null

    const list = listRef.current
    if (target !== null && list) {
      // 진단 id로 채팅 진단 메시지나 보고서 카드를 먼저 찾고, 없으면 메시지 id의 말풍선을 찾음
      const holder = list.querySelector<HTMLElement>(`[data-diagnosis-id="${target.diagnosisId}"]`)
      const isCard = holder?.classList.contains('report-card') ?? false
      const el = holder
        ? isCard
          ? holder
          : holder.querySelector<HTMLElement>('.chat-message-bubble')
        : list.querySelector<HTMLElement>(
            `[data-message-id="${target.messageId}"] .chat-message-bubble`,
          )

      if (el) {
        // 화면보다 긴 답변은 첫 줄이 보이도록 위에 맞춤
        const block = el.offsetHeight < list.clientHeight ? 'center' : 'start'
        el.scrollIntoView({ block })
        if (isCard) {
          setHighlightDiagnosisId(target.diagnosisId)
        } else {
          setHighlightId(target.messageId)
        }
      } else {
        list.scrollTop = list.scrollHeight
      }

      restoredIdRef.current = lastMessageId
      return
    }

    if (saved && saved.lastMessageId === lastMessageId && listRef.current) {
      listRef.current.scrollTop = saved.top
      restoredIdRef.current = lastMessageId
      return
    }

    // 개발 모드에서 effect가 한 번 더 실행돼도 복원한 위치를 유지
    if (restoredIdRef.current === lastMessageId) return

    restoredIdRef.current = undefined
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [lastMessageId, listRef, savedScrollRef, openTargetRef])

  return (                                   // ← 컴포넌트의 return (1)
    <div className="chat-messages" ref={listRef}>
      {messages.map((message, index) => {
        const showRetry = message.isError && !message.noRetry && index === messages.length - 1
        const diagnosis = message.role === 'assistant' ? message.diagnosis : null

        // 보고서 분석 답변은 말풍선 대신 결과 카드 화면으로 보여 줌
        if (message.role === 'assistant' && message.report) {
          return (
            <div
              key={message.id}
              className="chat-message chat-message-assistant chat-message-report"
              data-message-id={message.id}
            >
              <ReportResult
                report={message.report}
                onRecordClick={props.onRecordClick}
                highlightDiagnosisId={highlightDiagnosisId}
                onHighlightEnd={() => setHighlightDiagnosisId(null)}
              />
            </div>
          )
        }

        return (                             // ← map 안의 return (2)
          <div
            key={message.id}
            className={`chat-message chat-message-${message.role}`}
            data-message-id={message.isError ? undefined : message.id}
            data-diagnosis-id={diagnosis ? diagnosis.id : undefined}
          >
            <div
              className={
                message.id === highlightId
                  ? 'chat-message-bubble chat-message-highlight'
                  : 'chat-message-bubble'
              }
              onAnimationEnd={() => setHighlightId(null)}
            >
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
                <span className="diagnosis-id">#{diagnosis.id}</span>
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