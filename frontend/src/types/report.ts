// 보고서 분석 결과 카드(payload)의 데이터 타입을 정의하는 파일. aid/report/compose.py 의 build_payload·with_recorded 와 맞춘다.

// 원값 표의 지표 한 줄
export type ReportRow = {
    label: string
    prev: number | null
    curr: number | null
    // 화면에 그대로 보여 줄 문자열
    prevText: string
    currText: string
    direction: 'up' | 'down' | 'same'
    // 계산해서 만든 값인지
    computed: boolean
    // 진단에 쓴 지표인지 (false면 "제외" 표시)
    included: boolean
}

// 매칭된 패턴의 화면용 문구
export type ReportPattern = {
    diagnosisType: string
    insight: string
    recommendedAction: string
    validationMetric: string
}

// 카드 아래 근거 줄 (verification 에 따라 색이 달라짐)
export type ReportEvidence = {
    text: string
    verification: 'match' | 'mismatch' | 'none'
}

// 결과 카드 한 장 (패턴 진단 또는 패턴표에 없는 조합)
export type ReportCard = {
    kind: 'diagnosed' | 'noMatch'
    unitName: string
    level: 'total' | 'media'
    diagnosisId: number | null
    // 실행 목록에 추가할 수 있는 카드인지
    recordable: boolean
    // 실행 목록에 이미 있는지 (응답 때 서버가 붙임)
    recorded: boolean
    patternId: number | string | null
    pattern: ReportPattern | null
    // noMatch 카드의 안내 문구, diagnosed면 null
    message: string | null
    prevLabel: string
    currLabel: string
    periodNote: string | null
    rows: ReportRow[]
    notices: string[]
    evidence: ReportEvidence
}

// 진단하지 못한 단위
export type ReportSkipped = {
    unitName: string
    level: 'total' | 'media'
    reason: string
}

// 결과 건수 3종 + AI 참고 의견 건수 (예전 저장분에는 aiOpinion 없음)
export type ReportCounts = {
    diagnosed: number
    noMatch: number
    skipped: number
    aiOpinion?: number
}

// 의견 구역 공통 상태: 정상 / 해당 없음 / 실패
export type OpinionStatus = 'ok' | 'none' | 'failed'

// AI 참고 의견 한 항목 (표 하나에 대한 의견 줄들과 근거)
export type AiOpinionItem = {
    tableTitle: string
    periodLabel: string
    basis: string
    lines: string[]
}

// AI 참고 의견 전체
export type AiOpinion = {
    status: OpinionStatus
    items: AiOpinionItem[]
}

// 보고서 담당자 의견 한 칸 (원문만 보여 준다. summary는 예전 저장분에만 있고 화면에서 쓰지 않는다)
export type ManagerNoteEntry = {
    title: string
    original: string
    summary?: string[] | null
}

// 보고서 담당자 의견 전체
export type ManagerNote = {
    status: OpinionStatus
    notes: ManagerNoteEntry[]
}

// 보고서 분석 결과 전체
export type ReportPayload = {
    version: number
    fileName: string
    reportTitle: string | null
    reportType: string
    period: string | null
    notices: string[]
    counts: ReportCounts
    cards: ReportCard[]
    skipped: ReportSkipped[]
    // 예전 저장분에는 없을 수 있음
    aiOpinion?: AiOpinion
    managerNote?: ManagerNote
}
