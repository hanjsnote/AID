import { Fragment } from 'react'

// 페이지 번호를 10개씩 묶어 보여 주는 파일 (목록 내용은 모르고 번호만 다룸)

// 한 번에 보여 주는 페이지 번호 개수
const GROUP_SIZE = 10

// 컴포넌트가 받는 값
type PaginationProps = {
  totalPages: number
  // 지금 페이지 (1부터)
  currentPage: number
  onPageChange: (page: number) => void
}

// 지금 페이지가 속한 번호 묶음을 보여 주고, ··· 로 이전·다음 묶음에 감
function Pagination({ totalPages, currentPage, onPageChange }: PaginationProps) {
  if (totalPages <= 1) return null

  const start = Math.floor((currentPage - 1) / GROUP_SIZE) * GROUP_SIZE + 1
  const end = Math.min(start + GROUP_SIZE - 1, totalPages)
  const pages = Array.from({ length: end - start + 1 }, (_, index) => start + index)

  return (
    <nav className="pagination" aria-label="페이지">
      {start > 1 && (
        <button
          type="button"
          className="pagination-button"
          aria-label="이전 페이지 묶음"
          onClick={() => onPageChange(start - 1)}
        >
          ···
        </button>
      )}
      {pages.map((page) => (
        <Fragment key={page}>
          {page > start && (
            <span className="pagination-separator" aria-hidden="true">
              ·
            </span>
          )}
          <button
            type="button"
            className="pagination-button"
            aria-current={page === currentPage ? 'page' : undefined}
            disabled={page === currentPage}
            onClick={() => onPageChange(page)}
          >
            {page}
          </button>
        </Fragment>
      ))}
      {end < totalPages && (
        <button
          type="button"
          className="pagination-button"
          aria-label="다음 페이지 묶음"
          onClick={() => onPageChange(end + 1)}
        >
          ···
        </button>
      )}
    </nav>
  )
}

export default Pagination
