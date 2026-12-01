import { useContext, useState } from 'react';
import { UserContext } from './UserContext';

export function LoginForm() {
  const { user, login } = useContext(UserContext);

  // Form control.
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState(null);
  const [submitting, setSubmitting] = useState(false);

  // Send credentials to the backend. On success the server sets an httpOnly auth cookie
  // and returns the user, which `login` saves to the user context.
  const handleLogin = async (event) => {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await login(username, password);
    } catch (err) {
      setError(err.status === 401 ? 'Invalid username or password.' : 'Unable to log in. Please try again.');
    } finally {
      setSubmitting(false);
    }
  };

  if (user) return null;

  return (
    <div className='login-form'>
      <form onSubmit={ handleLogin }>
        <h2>Log in</h2>
        <div className="inputs">
          <input
            type="text"
            id="username"
            name="username"
            placeholder="Username or email"
            autoComplete="username"
            required
            value={ username }
            onChange={ (event) => setUsername(event.target.value) }
          />
          <input
            type="password"
            id="password"
            name="password"
            placeholder="Password"
            autoComplete="current-password"
            required
            value={ password }
            onChange={ (event) => setPassword(event.target.value) }
          />
          { error && <p className="error" role="alert">{ error }</p> }
          <button type="submit" disabled={ submitting }>
            { submitting ? 'Logging in…' : 'Login' }
          </button>
        </div>
      </form>
    </div>
  );
}
