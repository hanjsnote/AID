import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { SessionExpiredError } from '../api/authApi'
import { fetchInsights } from '../api/insightsApi'
import type { InsightRow } from '../types/insight'
import Pagination from './Pagination'

// 인사이트 통계 화면 파일. 들어올 때마다 통계를 불러와 패턴별 표로 보여 줌.
// 열 이름을 누르면 받아 둔 전체를 정렬해 한 페이지씩 보여 줌

// 한 페이지에 보여 주는 행 개수
const PAGE_SIZE = 20

// 정렬할 수 있는 열의 값 이름
type SortKey = 'feedbackCount' | 'effectiveCount' | 'notEffectiveCount'

// 지금 정렬 중인 열과 방향
type SortState = { key: SortKey; direction: 'desc' | 'asc' }

// 정렬할 수 있는 열. 이름은 좁은 화면에서 head / tail 두 줄로 나뉨
const SORT_COLUMNS: { key: SortKey; head: string; tail: string }[] = [
  { key: 'feedbackCount', head: '효과', tail: '확인' },
  { key: 'effectiveCount', head: '효과', tail: '있음' },
  { key: 'notEffectiveCount', head: '효과', tail: '없음' },
]

// 고른 열의 값으로 두 행의 순서를 정함. 값이 같으면 방향과 상관없이 패턴 ID 오름차순
function compareRows(a: InsightRow, b: InsightRow, { key, direction }: SortState) {
  const diff = a[key] - b[key]
  if (diff !== 0) return direction === 'asc' ? diff : -diff
  return a.patternId.localeCompare(b.patternId, undefined, { numeric: true })
}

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

// 제목과 패턴별 효과 통계 표(한 페이지씩)를 보여 줌
function InsightsView({ onSessionExpired }: InsightsViewProps) {
  // 다시 불러오기를 요청한 횟수 (바뀌면 다시 불러옴)
  const [reloadCount, setReloadCount] = useState(0)

  const [list, setList] = useState<InsightsState>({ status: 'loading' })

  // 정렬 상태 (다시 불러와도 유지)
  const [sort, setSort] = useState<SortState>({ key: 'feedbackCount', direction: 'desc' })

  // 지금 보고 있는 페이지 (1부터)
  const [page, setPage] = useState(1)

  // 표가 스크롤되는 영역
  const scrollRef = useRef<HTMLDivElement>(null)

  const rows = list.status === 'ok' ? list.rows : null

  // 받아 둔 전체를 복사해 정렬
  const sortedRows = useMemo(
    () => (rows ? [...rows].sort((a, b) => compareRows(a, b, sort)) : []),
    [rows, sort],
  )
  const totalPages = Math.ceil(sortedRows.length / PAGE_SIZE)

  // 목록이 줄어 지금 페이지가 없어졌으면 마지막 페이지로 맞춤
  if (list.status === 'ok') {
    const lastPage = Math.max(totalPages, 1)
    if (page > lastPage) setPage(lastPage)
  }

  // 페이지나 정렬이 바뀌면 표를 맨 위로 올림
  useLayoutEffect(() => {
    if (scrollRef.current) scrollRef.current.scrollTop = 0
  }, [page, sort])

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

  // 누른 열로 정렬하고 1페이지로 감. 같은 열을 다시 누르면 방향을 뒤집음
  const handleSort = (key: SortKey) => {
    setSort({ key, direction: sort.key === key && sort.direction === 'desc' ? 'asc' : 'desc' })
    setPage(1)
  }

  return (
    <div className="insights-view" ref={scrollRef}>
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
        <>
          <table className="insights-table">
            <thead>
              <tr>
                <th scope="col">패턴 · 진단</th>
                {SORT_COLUMNS.map(({ key, head, tail }) => {
                  const isSorted = sort.key === key
                  const ariaSort = sort.direction === 'asc' ? 'ascending' : 'descending'

                  return (
                    <th
                      key={key}
                      scope="col"
                      className="insights-number"
                      aria-sort={isSorted ? ariaSort : undefined}
                    >
                      <button
                        type="button"
                        className="insights-sort-button"
                        onClick={() => handleSort(key)}
                      >
                        {head}{' '}
                        <span className="insights-sort-tail">
                          {tail}
                          <span className="insights-sort-arrow" aria-hidden="true">
                            {isSorted && sort.direction === 'asc' ? '▲' : '▼'}
                          </span>
                        </span>
                      </button>
                    </th>
                  )
                })}
              </tr>
            </thead>
            <tbody>
              {sortedRows.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE).map((row) => (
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
          <Pagination totalPages={totalPages} currentPage={page} onPageChange={setPage} />
        </>
      )}
    </div>
  )
}

export default InsightsView
