import type { AiOpinion, ManagerNote, ReportCard, ReportPayload, ReportRow } from '../types/report'

// 보고서 분석 결과를 카드 화면으로 보여 주는 컴포넌트 파일

// 부모(MessageList)로부터 받는 보고서 결과와 실행 목록 추가 동작
type ReportResultProps = {
  report: ReportPayload
  // 실행 목록에 추가 버튼을 누르면 진단 id를 부모에 전달
  onRecordClick: (diagnosisId: number) => void
  // 대화 보기로 찾아와 잠깐 강조할 카드의 진단 id (없으면 null)
  highlightDiagnosisId: number | null
  // 강조 애니메이션이 끝나면 부모에 알림
  onHighlightEnd: () => void
}

// 원값 표 한 줄의 방향 칸: 글자와 색 클래스를 정함
function directionView(row: ReportRow): { symbol: string; className: string } {
  if (!row.included) return { symbol: '제외', className: 'report-dir-excluded' }
  if (row.direction === 'up') return { symbol: '▲', className: 'report-dir-up' }
  if (row.direction === 'down') return { symbol: '▼', className: 'report-dir-down' }
  return { symbol: '–', className: 'report-dir-same' }
}

// 카드 하나의 원값 표 (이전 값·이번 값은 서버가 만든 문자열 그대로)
function ReportTable({ card }: { card: ReportCard }) {
  return (
    <table className="report-table">
      <thead>
        <tr>
          <th className="report-col-label">지표</th>
          <th className="report-col-value">{card.prevLabel}</th>
          <th className="report-col-value">{card.currLabel}</th>
          <th className="report-col-dir">방향</th>
        </tr>
      </thead>
      <tbody>
        {card.rows.map((row) => {
          const dir = directionView(row)
          return (
            <tr key={row.label} className={row.included ? undefined : 'report-row-excluded'}>
              <td className="report-col-label">
                {row.label}
                {row.computed ? '*' : ''}
              </td>
              <td className="report-col-value">{row.prevText}</td>
              <td className="report-col-value">{row.currText}</td>
              <td className={`report-col-dir ${dir.className}`}>{dir.symbol}</td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}

// 카드 하나: 제목(진단 번호 포함), 진단 내용, 원값 표, 안내 줄, 근거 줄, 실행 목록 버튼
// 진단 번호가 있는 카드만 data-diagnosis-id를 달고, 강조 대상이면 잠깐 배경을 강조함
function ReportCardView({
  card,
  onRecordClick,
  highlightDiagnosisId,
  onHighlightEnd,
}: {
  card: ReportCard
  onRecordClick: (diagnosisId: number) => void
  highlightDiagnosisId: number | null
  onHighlightEnd: () => void
}) {
  const pattern = card.pattern
  const fields = pattern
    ? [
        { name: '진단', text: pattern.diagnosisType },
        { name: '인사이트(가설)', text: pattern.insight },
        { name: '추천 실행', text: pattern.recommendedAction },
        { name: '검증 지표', text: pattern.validationMetric },
      ].filter((field) => field.text)
    : []
  const hasComputed = card.rows.some((row) => row.computed)
  const isHighlighted = card.diagnosisId !== null && card.diagnosisId === highlightDiagnosisId

  return (
    <div
      className={isHighlighted ? 'report-card report-card-highlight' : 'report-card'}
      data-diagnosis-id={card.diagnosisId ?? undefined}
      onAnimationEnd={(event) => {
        if (event.target === event.currentTarget) onHighlightEnd()
      }}
    >
      <div className="report-card-head">
        <span className="report-card-name">{card.unitName}</span>
        {card.diagnosisId !== null && (
          <span className="report-card-id"> #{card.diagnosisId}</span>
        )}
        {card.patternId !== null && (
          <span className="report-card-pattern"> · 패턴 {card.patternId}</span>
        )}
        {card.kind === 'diagnosed' && !card.recordable && (
          <span className="report-badge">참고용</span>
        )}
      </div>

      <div className="report-body">
        {card.kind === 'diagnosed' ? (
          fields.map((field) => (
            <div key={field.name} className="report-field">
              <div className="report-field-label">{field.name}</div>
              <div className="report-field-text">{field.text}</div>
            </div>
          ))
        ) : (
          <div className="report-field-text">{card.message}</div>
        )}
      </div>

      <ReportTable card={card} />

      {hasComputed && <div className="report-footnote">* 계산값</div>}
      {card.periodNote && <div className="report-footnote">{card.periodNote}</div>}
      {card.notices.map((notice, index) => (
        <div key={index} className="report-footnote">
          {notice}
        </div>
      ))}

      <div className={`report-evidence report-evidence-${card.evidence.verification}`}>
        {card.evidence.text}
      </div>

      {card.recordable && card.recorded && (
        <div className="record-area">
          <span className="record-done">실행 목록에 있음 ✓</span>
        </div>
      )}
      {card.recordable && !card.recorded && card.diagnosisId !== null && (
        <div className="record-area">
          <button
            type="button"
            className="record-button"
            onClick={() => onRecordClick(card.diagnosisId as number)}
          >
            실행 목록에 추가
          </button>
        </div>
      )}
    </div>
  )
}

// ③ AI 참고 의견 구역: ok면 접기(제목 역할의 summary), 없음·실패는 제목 + 회색 안내
function AiOpinionSection({ opinion }: { opinion: AiOpinion }) {
  if (opinion.status !== 'ok') {
    const message =
      opinion.status === 'none'
        ? '보고서에 참고할 소재·키워드 표가 없어 AI 참고 의견을 내지 않았어요'
        : 'AI 참고 의견을 만들지 못했어요'
    return (
      <div className="report-section">
        <div className="report-section-title">AI 참고 의견</div>
        <div className="report-footnote">{message}</div>
      </div>
    )
  }
  return (
    <details className="report-fold">
      <summary className="report-fold-title">
        AI 참고 의견 {opinion.items.length}건
        <span className="report-badge">패턴 미적용</span>
      </summary>
      {opinion.items.map((item, index) => (
        <div key={index} className="report-opinion-item">
          <div className="report-opinion-title">
            {item.tableTitle} · {item.periodLabel}
          </div>
          <ul className="report-opinion-lines">
            {item.lines.map((line, lineIndex) => (
              <li key={lineIndex}>{line}</li>
            ))}
          </ul>
          <div className="report-evidence">근거: {item.basis}</div>
        </div>
      ))}
    </details>
  )
}

// ④ 보고서 담당자 의견 구역: ok·failed는 접기, 없음은 제목 + 회색 안내
function ManagerNoteSection({ note }: { note: ManagerNote }) {
  if (note.status === 'none') {
    return (
      <div className="report-section">
        <div className="report-section-title">보고서 담당자 의견</div>
        <div className="report-footnote">보고서에 담당자 의견이 없어요</div>
      </div>
    )
  }
  const failed = note.status === 'failed'
  return (
    <details className="report-fold">
      <summary className="report-fold-title">보고서 담당자 의견 {note.notes.length}건</summary>
      {failed && (
        <div className="report-footnote">AI 정리를 만들지 못해 원문을 보여 드려요</div>
      )}
      {note.notes.map((entry, index) => (
        <div key={index} className="report-opinion-item">
          <div className="report-opinion-title">{entry.title}</div>
          {failed || !entry.summary ? (
            <div className="report-note-original">{entry.original}</div>
          ) : (
            <>
              <ul className="report-opinion-lines">
                {entry.summary.map((line, lineIndex) => (
                  <li key={lineIndex}>{line}</li>
                ))}
              </ul>
              <details className="report-note-inner">
                <summary>원문 보기</summary>
                <div className="report-note-original">{entry.original}</div>
              </details>
            </>
          )}
        </div>
      ))}
    </details>
  )
}

// 보고서 분석 결과 전체: 머리, 건수 3~4칸, 구역별 카드 목록, 의견 구역
function ReportResult({
  report,
  onRecordClick,
  highlightDiagnosisId,
  onHighlightEnd,
}: ReportResultProps) {
  const diagnosed = report.cards.filter((card) => card.kind === 'diagnosed')
  const noMatch = report.cards.filter((card) => card.kind === 'noMatch')
  const subtitle = (report.reportTitle ?? report.fileName) + (report.period ? ` · ${report.period}` : '')

  const counts = [
    { label: '패턴 진단', value: report.counts.diagnosed },
    { label: '관리자 문의', value: report.counts.noMatch },
    { label: '진단 못함', value: report.counts.skipped },
  ]
  if (report.aiOpinion) {
    counts.push({ label: 'AI 참고 의견', value: report.counts.aiOpinion ?? 0 })
  }

  return (
    <div className="report-result">
      <div className="report-header">
        <div className="report-title">보고서 분석 결과</div>
        <div className="report-subtitle">{subtitle}</div>
        {report.notices.map((notice, index) => (
          <div key={index} className="report-subtitle">
            {notice}
          </div>
        ))}
      </div>

      <div className={counts.length === 4 ? 'report-counts report-counts-4' : 'report-counts'}>
        {counts.map((count) => (
          <div key={count.label} className="report-count">
            <div className="report-count-label">{count.label}</div>
            <div className="report-count-value">{count.value}건</div>
          </div>
        ))}
      </div>

      {diagnosed.length > 0 && (
        <div className="report-section">
          <div className="report-section-title">패턴 진단</div>
          {diagnosed.map((card, index) => (
            <ReportCardView
              key={`d${index}`}
              card={card}
              onRecordClick={onRecordClick}
              highlightDiagnosisId={highlightDiagnosisId}
              onHighlightEnd={onHighlightEnd}
            />
          ))}
        </div>
      )}

      {noMatch.length > 0 && (
        <div className="report-section">
          <div className="report-section-title">패턴표에 없는 조합</div>
          {noMatch.map((card, index) => (
            <ReportCardView
              key={`n${index}`}
              card={card}
              onRecordClick={onRecordClick}
              highlightDiagnosisId={highlightDiagnosisId}
              onHighlightEnd={onHighlightEnd}
            />
          ))}
        </div>
      )}

      {report.skipped.length > 0 && (
        <div className="report-section">
          <div className="report-section-title">진단하지 못한 단위</div>
          <ul className="report-skipped-list">
            {report.skipped.map((item, index) => (
              <li key={index}>
                {item.unitName} · {item.reason}
              </li>
            ))}
          </ul>
        </div>
      )}

      {report.aiOpinion && <AiOpinionSection opinion={report.aiOpinion} />}
      {report.managerNote && <ManagerNoteSection note={report.managerNote} />}
    </div>
  )
}

export default ReportResult
