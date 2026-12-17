// 실행 목록에서 사용하는 데이터 타입을 정의하는 파일

// 어느 탭의 목록인지: 효과 확인 전(pending) / 효과 확인 완료(done)
export type FeedbackFilter = 'pending' | 'done'

// 선택한 효과와, 누가 언제 선택했는지
export type DiagnosisFeedback = {
  result: 'effective' | 'not_effective'
  username: string
  createdAt: string
}

// 서버가 돌려주는 실행 목록의 진단 1건 (시각은 UTC 글자)
export type DiagnosisRecord = {
  id: number
  username: string
  userActive: boolean
  isMine: boolean
  patternId: string
  // 패턴표에 없는 패턴이면 null
  diagnosisType: string | null
  createdAt: string
  recordedAt: string
  // 효과를 아직 선택하지 않았으면 null
  feedback: DiagnosisFeedback | null
  // 내 진단일 때만 대화 메시지 id가 옴 (대화를 지운 보고서 진단은 null)
  messageId: number | null
  // 채팅 진단('chat')인지 보고서 분석 진단('report')인지
  source: 'chat' | 'report'
  // 보고서 진단의 단위(캠페인 등) 이름. 채팅 진단이거나 대화를 지웠으면 null
  unitName: string | null
}
