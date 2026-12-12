import { useState, type SubmitEvent } from 'react'

// 아이디와 비밀번호를 입력받는 로그인 화면 파일

// 부모(App)에게서 받는 값
type LoginFormProps = {
  onSubmit: (username: string, password: string) => void
  errorMessage: string
  isSubmitting: boolean
}

// 아이디·비밀번호 입력창을 보여주고, 입력한 값을 부모에게 전달
function LoginForm(props: LoginFormProps) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')

  // 확인 버튼이나 Enter를 누르면 실행 (아이디만 앞뒤 공백 제거)
  const handleSubmit = (event: SubmitEvent) => {
    event.preventDefault()
    const trimmedUsername = username.trim()
    if (props.isSubmitting || !trimmedUsername || !password) return

    props.onSubmit(trimmedUsername, password)
  }

  return (
    <form className="login-form" onSubmit={handleSubmit}>
      <input
        type="text"
        value={username}
        onChange={(event) => setUsername(event.target.value)}
        placeholder="아이디"
        autoComplete="username"
      />
      <input
        type="password"
        value={password}
        onChange={(event) => setPassword(event.target.value)}
        placeholder="비밀번호"
        autoComplete="current-password"
      />
      <button type="submit" disabled={props.isSubmitting}>
        확인
      </button>
      {props.errorMessage && <p>{props.errorMessage}</p>}
    </form>
  )
}

export default LoginForm
