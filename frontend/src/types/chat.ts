// 채팅 기능에서 사용하는 데이터 타입을 정의하는 파일

// 진단 답변에 연결된 진단 id와, 실행 목록에 추가했는지 여부
export type MessageDiagnosis = {
    id: number
    recorded: boolean
}

// 보고서 분석 결과 카드의 내용. 상세 카드 타입은 다음 작업에서 정함
export type ReportPayload = Record<string, unknown>

// 채팅 메시지 하나가 어떤 정보를 가져야 하는지 정의
export type ChatMessage = {
    id: number
    role: 'user' | 'assistant'
    text: string
    // 진단 답변이면 진단 정보, 질문·일반 답변·임시 메시지는 null
    diagnosis: MessageDiagnosis | null
    // 서버 응답을 받지 못했을 때의 안내 메시지인지 표시
    isError?: boolean
    // 보고서 분석 답변이면 결과 카드 내용, 그 외는 null
    report?: ReportPayload | null
    // true면 오류 말풍선에 [다시 시도]를 보이지 않음
    noRetry?: boolean
}