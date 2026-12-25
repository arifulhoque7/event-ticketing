import { type FormEvent, useState } from "react";
import { errorText, post, type User } from "../api";
import { Notice } from "../ui";

export function LoginPage({ onSignedIn }: { onSignedIn: (user: User) => void }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      onSignedIn(await post<User>("/auth/login", { email: form.get("email"), password: form.get("password") }));
    } catch (problem) {
      setError(errorText(problem));
      setBusy(false);
    }
  };

  return (
    <main className="login">
      <h1>Concert seats</h1>
      <p>Sign in to choose seats or to see how your event is selling.</p>
      <form onSubmit={submit}>
        <label>
          Email
          <input name="email" type="email" autoComplete="username" required />
        </label>
        <label>
          Password
          <input name="password" type="password" autoComplete="current-password" required />
        </label>
        {error && <Notice kind="error" text={error} />}
        <button className="primary" disabled={busy}>
          {busy ? "Signing in…" : "Sign in"}
        </button>
      </form>
    </main>
  );
}
