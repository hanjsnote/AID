import { useState, type SubmitEvent } from 'react'

// 메시지를 입력하고 전송하는 컴포넌트 파일

type ChatInputProps = {
    onSend: (text: string) => void
    isLoading: boolean
}

// 입력창과 전송 버튼 생성
function ChatInput(props: ChatInputProps) {
    const [query, setQuery] = useState('')

    // 입력한 메시지를 부모 컴포넌트에 전달하고 메시지 전송이 끝나면 입력창을 비움
    const handleSubmit = (e: SubmitEvent<HTMLFormElement>) => {
        e.preventDefault()
        const userText = query.trim()
        if (!userText || props.isLoading) return

        props.onSend(userText)
        setQuery('')
    }

    return (
        <form className="chat-input" onSubmit={handleSubmit}>
            <input
                maxLength={8000}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="메시지를 입력하세요"
            />
            <button type="submit" className="icon-button" aria-label="전송" disabled={props.isLoading}>
                ↑
            </button>
        </form>
    )
}

export default ChatInput