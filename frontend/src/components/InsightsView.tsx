import { useEffect, useState } from 'react'
import { SessionExpiredError } from '../api/authApi'
import { fetchInsights } from '../api/insightsApi'
import type { InsightRow } from '../types/insight'

// 인사이트 통계 화면 파일. 들어올 때마다 통계를 불러와 패턴별 표로 보여 줌

// 표의 지금 상태: 불러오는 중 / 실패 / 불러옴
type InsightsState =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'ok'; rows: InsightRow[] }

// 화면이 받는 값
type InsightsViewProps = {
  // 로그인이 만료됐을 때 부름 (렌더마다 바뀌지 않는 함수여야 함)
  onSessionExpired: () => void
}

// 제목과 패턴별 효과 통계 표를 보여 줌
function InsightsView({ onSessionExpired }: InsightsViewProps) {
  // 다시 불러오기를 요청한 횟수 (바뀌면 다시 불러옴)
  const [reloadCount, setReloadCount] = useState(0)

  const [list, setList] = useState<InsightsState>({ status: 'loading' })

  // 화면에 들어오면 불러옴. 그 사이 취소된 예전 요청의 응답은 무시
  useEffect(() => {
    const controller = new AbortController()

    // 통계를 불러와 결과에 맞게 화면 상태를 바꿈
    const load = async () => {
      try {
        const rows = await fetchInsights(controller.signal)
        if (controller.signal.aborted) return
        setList({ status: 'ok', rows })
      } catch (error) {
        if (controller.signal.aborted) return

        if (error instanceof SessionExpiredError) {
          onSessionExpired()
        } else {
          setList({ status: 'error', message: (error as Error).message })
        }
      }
    }

    load()

    return () => {
      controller.abort()
    }
  }, [reloadCount, onSessionExpired])

  // 불러오는 중 표시로 바꾸고 다시 불러옴
  const handleReload = () => {
    setList({ status: 'loading' })
    setReloadCount((count) => count + 1)
  }

  return (
    <div className="insights-view">
      <h2 className="records-title">인사이트 통계</h2>

      {list.status === 'loading' && <p className="records-empty">불러오는 중…</p>}

      {list.status === 'error' && (
        <div className="records-error">
          <p>{list.message}</p>
          <button type="button" className="records-retry-button" onClick={handleReload}>
            다시 시도
          </button>
        </div>
      )}

      {list.status === 'ok' && list.rows.length === 0 && (
        <p className="records-empty">
          아직 효과를 확인한 진단이 없어요. 실행 목록에서 [효과 있음]이나 [효과 없음]을 누르면
          여기에 모여요.
        </p>
      )}

      {list.status === 'ok' && list.rows.length > 0 && (
        <table className="insights-table">
          <thead>
            <tr>
              <th scope="col">패턴 · 진단</th>
              <th scope="col" className="insights-number">
                효과 확인
              </th>
              <th scope="col" className="insights-number">
                효과 있음
              </th>
              <th scope="col" className="insights-number">
                효과 없음
              </th>
            </tr>
          </thead>
          <tbody>
            {list.rows.map((row) => (
              <tr key={row.patternId}>
                <td>
                  <div>{row.patternId}</div>
                  <div className="insights-type">
                    {row.diagnosisType ?? <span className="record-muted">(패턴표에 없음)</span>}
                  </div>
                </td>
                <td className="insights-number">{row.feedbackCount}</td>
                <td className="insights-number">{row.effectiveCount}</td>
                <td className="insights-number">{row.notEffectiveCount}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}

export default InsightsView
