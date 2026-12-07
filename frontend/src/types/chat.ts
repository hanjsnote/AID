// 채팅 기능에서 사용하는 데이터 타입을 정의하는 파일

// 채팅 메시지 하나가 어떤 정보를 가져야 하는지 정의
export type ChatMessage = {
    id: number
    role: 'user' | 'assistant'
    text: string
    // 서버 응답을 받지 못했을 때의 안내 메시지인지 표시
    isError?: boolean
}