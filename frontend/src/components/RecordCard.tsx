import type { DiagnosisFeedback, DiagnosisRecord } from '../types/diagnosis'

// 실행 목록의 진단 카드 하나를 그리는 파일. 버튼을 누르면 어떤 동작인지만 알려 줌

// 카드에서 할 수 있는 동작: 효과 있음 / 효과 없음 / 목록에서 빼기 / 되돌리기
export type RecordAction = DiagnosisFeedback['result'] | 'remove' | 'revert'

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
  // 마스터면 효과 확인이 끝난 카드에도 되돌리기·빼기를 보여 줌
  isMaster: boolean
  // 버튼을 눌렀을 때 부름
  onAction: (action: RecordAction) => void
  // 대화 보기를 눌렀을 때 그 답변의 메시지 id와 진단 id를 넘김
  onOpenMessage: (messageId: number, diagnosisId: number) => void
}

// 날짜·아이디와 대화 보기, 진단 번호·패턴(보고서 진단이면 출처 태그), 효과 버튼과 쓸 수 있는 글자 버튼을 보여 줌
function RecordCard({ record, isMaster, onAction, onOpenMessage }: RecordCardProps) {
  const { feedback, messageId } = record

  return (
    <li className="record-card">
      <div className="record-head">
        <p className="record-meta">
          {formatDateTime(record.createdAt)} · {record.username}
          {!record.userActive && <span className="record-muted"> (비활성)</span>}
        </p>
        {messageId !== null && (
          <button
            type="button"
            className="record-text-button record-open-button"
            onClick={() => onOpenMessage(messageId, record.id)}
          >
            대화 보기 →
          </button>
        )}
      </div>
      <p className="record-pattern">
        {record.source === 'report' && (
          <span className="record-source-tag">
            {record.unitName ? `보고서 · ${record.unitName}` : '보고서'}
          </span>
        )}
        #{record.id} · {record.patternId} ·{' '}
        {record.diagnosisType ?? <span className="record-muted">(패턴표에 없음)</span>}
      </p>
      <div className="record-feedback">
        {EFFECT_OPTIONS.map((option) =>
          feedback ? (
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
          ) : (
            <button
              key={option.result}
              type="button"
              className="effect-button effect-button-action"
              onClick={() => onAction(option.result)}
            >
              {option.label}
            </button>
          ),
        )}
        {feedback && (
          <span className="record-feedback-by">
            {feedback.username} · {formatDateTime(feedback.createdAt)}
          </span>
        )}
        {(!feedback || isMaster) && (
          <span className="record-actions">
            {feedback && (
              <button type="button" className="record-text-button" onClick={() => onAction('revert')}>
                되돌리기
              </button>
            )}
            {feedback && <span aria-hidden="true">·</span>}
            <button type="button" className="record-text-button" onClick={() => onAction('remove')}>
              삭제
            </button>
          </span>
        )}
      </div>
    </li>
  )
}

export default RecordCard
