// 인사이트 통계에서 쓰는 데이터 모양을 정하는 파일

// 패턴 하나의 통계 한 줄 (diagnosisType은 패턴표에 없는 패턴이면 null)
export type InsightRow = {
  patternId: string
  diagnosisType: string | null
  feedbackCount: number
  effectiveCount: number
  notEffectiveCount: number
}
