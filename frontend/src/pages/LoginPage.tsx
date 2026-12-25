import { type FormEvent, useState } from "react";
import { errorText, post, type User } from "../api";
import { Ticket } from "lucide-react";
import { Button } from "../components/ui/button";
import { Card, CardContent } from "../components/ui/card";
import { Input } from "../components/ui/input";
import { Label } from "../components/ui/label";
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
    <main className="hall grid min-h-dvh content-start justify-items-center gap-10 px-4 pb-10">
      <div className="stage" aria-hidden="true">
        <Ticket className="size-6 -rotate-12" />
      </div>
      <div className="max-w-sm text-center">
        <h1 className="text-white">Concert seats</h1>
        <p className="mt-2">Sign in to choose seats or to see how your event is selling.</p>
      </div>
      <Card className="w-full max-w-sm">
        <CardContent>
          <form onSubmit={submit} className="grid gap-4">
            <div className="grid gap-2">
              <Label htmlFor="email">Email</Label>
              <Input id="email" name="email" type="email" autoComplete="username" required />
            </div>
            <div className="grid gap-2">
              <Label htmlFor="password">Password</Label>
              <Input id="password" name="password" type="password" autoComplete="current-password" required />
            </div>
            {error && <Notice kind="error" text={error} />}
            <Button size="lg" disabled={busy}>
              {busy ? "Signing in…" : "Sign in"}
            </Button>
          </form>
        </CardContent>
      </Card>
    </main>
  );
}
