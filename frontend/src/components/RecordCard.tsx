import type { DiagnosisFeedback, DiagnosisRecord } from '../types/diagnosis'

// 실행 목록의 진단 카드 하나를 그리는 파일 (지금은 보여 주기만 함)

// 효과 버튼에 쓰는 값과 글자
const EFFECT_OPTIONS: { result: DiagnosisFeedback['result']; label: string }[] = [
  { result: 'effective', label: '효과 있음' },
  { result: 'not_effective', label: '효과 없음' },
]

// 서버의 UTC 시각을 사용자 컴퓨터 시간 기준 YY/MM/DD HH:mm(24시간제)로 바꿈
function formatDateTime(isoText: string): string {
  const date = new Date(isoText)
  const two = (value: number) => String(value).padStart(2, '0')
  const day = `${two(date.getFullYear() % 100)}/${two(date.getMonth() + 1)}/${two(date.getDate())}`
  return `${day} ${two(date.getHours())}:${two(date.getMinutes())}`
}

// 카드가 받는 값
type RecordCardProps = {
  record: DiagnosisRecord
}

// 날짜·아이디, 패턴, 선택한 효과(있을 때만)를 보여 줌
function RecordCard({ record }: RecordCardProps) {
  const { feedback } = record

  return (
    <li className="record-card">
      <p className="record-meta">
        {formatDateTime(record.createdAt)} · {record.username}
        {!record.userActive && <span className="record-muted"> (비활성)</span>}
      </p>
      <p className="record-pattern">
        {record.patternId} ·{' '}
        {record.diagnosisType ?? <span className="record-muted">(패턴표에 없음)</span>}
      </p>
      {feedback && (
        <div className="record-feedback">
          {EFFECT_OPTIONS.map((option) => (
            <button
              key={option.result}
              type="button"
              className={
                option.result === feedback.result
                  ? 'effect-button effect-button-selected'
                  : 'effect-button effect-button-dim'
              }
              aria-pressed={option.result === feedback.result}
              disabled
            >
              {option.label}
            </button>
          ))}
          <span className="record-feedback-by">
            {feedback.username} · {formatDateTime(feedback.createdAt)}
          </span>
        </div>
      )}
    </li>
  )
}

export default RecordCard
