import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { SessionExpiredError } from '../api/authApi'
import { fetchDiagnoses } from '../api/diagnosesApi'
import type { DiagnosisRecord, FeedbackFilter } from '../types/diagnosis'
import Pagination from './Pagination'
import RecordCard from './RecordCard'

// 실행 목록 화면 파일. 탭을 고르면 그 목록을 불러와 카드로 나눠 보여 줌

// 한 페이지에 보여 주는 카드 개수
const PAGE_SIZE = 20

// 탭에 쓰는 값·이름·빈 목록 문구
const TABS: { filter: FeedbackFilter; label: string; emptyText: string }[] = [
  {
    filter: 'pending',
    label: '효과 확인 전',
    emptyText: '효과를 확인할 진단이 없어요. 채팅에서 [실행 목록에 추가]로 올려 주세요.',
  },
  { filter: 'done', label: '효과 확인 완료', emptyText: '효과를 확인한 진단이 없어요.' },
]

// 목록의 지금 상태: 불러오는 중 / 실패 / 불러옴
type ListState =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'ok'; records: DiagnosisRecord[] }

// 화면이 받는 값
type RecordsViewProps = {
  // 로그인이 만료됐을 때 부름 (렌더마다 바뀌지 않는 함수여야 함)
  onSessionExpired: () => void
}

// 제목, 탭 두 개, 고른 탭의 진단 목록(한 페이지씩)을 보여 줌
function RecordsView({ onSessionExpired }: RecordsViewProps) {
  const [tab, setTab] = useState<FeedbackFilter>('pending')

  // [다시 시도]를 누른 횟수 (바뀌면 다시 불러옴)
  const [reloadCount, setReloadCount] = useState(0)

  const [list, setList] = useState<ListState>({ status: 'loading' })

  // 지금 보고 있는 페이지 (1부터)
  const [page, setPage] = useState(1)

  // 목록이 스크롤되는 영역
  const scrollRef = useRef<HTMLDivElement>(null)

  // 목록이 줄어 지금 페이지가 없어졌으면 마지막 페이지로 맞춤
  if (list.status === 'ok') {
    const lastPage = Math.max(Math.ceil(list.records.length / PAGE_SIZE), 1)
    if (page > lastPage) setPage(lastPage)
  }

  // 페이지가 바뀌면 목록을 맨 위로 올림
  useLayoutEffect(() => {
    if (scrollRef.current) scrollRef.current.scrollTop = 0
  }, [page])

  // 화면에 들어오거나 탭을 바꾸면 불러옴. 그 사이 취소된 예전 요청의 응답은 무시
  useEffect(() => {
    const controller = new AbortController()

    const load = async () => {
      try {
        const records = await fetchDiagnoses(tab, controller.signal)
        if (controller.signal.aborted) return
        setList({ status: 'ok', records })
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
  }, [tab, reloadCount, onSessionExpired])

  // 다른 탭을 누르면 이전 목록을 치우고 그 탭을 불러옴. 같은 탭이면 아무것도 하지 않음
  const handleSelectTab = (next: FeedbackFilter) => {
    if (next === tab) return

    setList({ status: 'loading' })
    setPage(1)
    setTab(next)
  }

  // 같은 탭을 다시 불러옴
  const handleReload = () => {
    setList({ status: 'loading' })
    setPage(1)
    setReloadCount((count) => count + 1)
  }

  return (
    <div className="records-view" ref={scrollRef}>
      <h2 className="records-title">실행 목록</h2>
      <div className="records-tabs">
        {TABS.map(({ filter, label }) => (
          <button
            key={filter}
            type="button"
            className="records-tab"
            aria-pressed={tab === filter}
            onClick={() => handleSelectTab(filter)}
          >
            {label}
          </button>
        ))}
      </div>

      {list.status === 'loading' && <p className="records-empty">불러오는 중…</p>}

      {list.status === 'error' && (
        <div className="records-error">
          <p>{list.message}</p>
          <button type="button" className="records-retry-button" onClick={handleReload}>
            다시 시도
          </button>
        </div>
      )}

      {list.status === 'ok' && list.records.length === 0 && (
        <p className="records-empty">{TABS.find(({ filter }) => filter === tab)?.emptyText}</p>
      )}

      {list.status === 'ok' && list.records.length > 0 && (
        <>
          <ul className="records-list">
            {list.records.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE).map((record) => (
              <RecordCard key={record.id} record={record} />
            ))}
          </ul>
          <Pagination
            totalPages={Math.ceil(list.records.length / PAGE_SIZE)}
            currentPage={page}
            onPageChange={setPage}
          />
        </>
      )}
    </div>
  )
}

export default RecordsView
