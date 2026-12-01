import type { ChatMessage } from '../types/chat'

// 부모 컴포넌트(App)로부터 전달받는 대화 목록

type MessageListProps = {
  messages: ChatMessage[]
}

// 전달받은 메시지를 순서대로 화면에 표시
// 메시지를 직접 추가하거나 수정하지 않고 전달받은 내용만 보여주는 역할
function MessageList(props: MessageListProps) {
  const messages = props.messages

  return (
    <div className="chat-messages">
      {messages.map((message) => (
        <div key={message.id} className={'chat-message chat-message-${message.role}'}>
          <div className="chat-message-bubble">{message.text}</div>
        </div>
      ))}
    </div>
  )
}

export default MessageList