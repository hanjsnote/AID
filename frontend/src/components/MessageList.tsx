import type { ChatMessage } from '../types/chat'

// 대화 메시지 목록을 화면에 보여주는 컴포넌트 파일

type MessageListProps = {
  messages: ChatMessage[]
}

/** 받은 메시지를 순서대로 화면에 그린다 (저장·수정은 하지 않음) */
function MessageList(props: MessageListProps) {
  const messages = props.messages

  return (
    <div className="chat-messages">
      {messages.map((message) => (
        <div key={message.id}>
          <strong>{message.role}</strong>: {message.text}
        </div>
      ))}
    </div>
  )
}

export default MessageList