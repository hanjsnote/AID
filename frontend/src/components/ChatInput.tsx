import { useRef, useState, type ChangeEvent, type SubmitEvent } from 'react'

// 메시지를 입력하고 전송하거나, 엑셀 보고서를 올리는 컴포넌트 파일

type ChatInputProps = {
    onSend: (text: string) => void
    onUploadReport: (file: File) => void
    isLoading: boolean
}

// 입력창과 전송 버튼 생성
function ChatInput(props: ChatInputProps) {
    const [query, setQuery] = useState('')
    const fileInputRef = useRef<HTMLInputElement>(null)

    // 입력한 메시지를 부모 컴포넌트에 전달하고 메시지 전송이 끝나면 입력창을 비움
    const handleSubmit = (e: SubmitEvent<HTMLFormElement>) => {
        e.preventDefault()
        const userText = query.trim()
        if (!userText || props.isLoading) return

        props.onSend(userText)
        setQuery('')
    }

    // 선택한 파일을 부모에 전달. 같은 파일을 다시 고를 수 있게 선택값은 비움
    const handleFileChange = (e: ChangeEvent<HTMLInputElement>) => {
        const file = e.target.files?.[0]
        e.target.value = ''
        if (file) props.onUploadReport(file)
    }

    return (
        <form className="chat-input" onSubmit={handleSubmit}>
            <button
                type="button"
                className="icon-button upload-button"
                aria-label="보고서 올리기"
                title="엑셀(.xlsx)·PDF 보고서 올리기"
                disabled={props.isLoading}
                onClick={() => fileInputRef.current?.click()}
            >
                +
            </button>
            <input
                type="file"
                accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,.pdf,application/pdf"
                hidden
                ref={fileInputRef}
                onChange={handleFileChange}
            />
            <input
                maxLength={8000}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="메시지를 입력하세요"
            />
            {props.isLoading && <span className="spinner" role="status" aria-label="처리 중" />}
            <button type="submit" className="icon-button" aria-label="전송" disabled={props.isLoading}>
                ↑
            </button>
        </form>
    )
}

export default ChatInput