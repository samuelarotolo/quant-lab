"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { ApiError, login } from "@/lib/api";
import styles from "./login.module.css";

export default function LoginPage() {
  const router = useRouter();
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const handleSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!password || isSubmitting) return;
    setIsSubmitting(true);
    setError(null);
    try {
      await login(password);
      router.push("/projects");
    } catch (err: unknown) {
      if (err instanceof ApiError && err.status === 401) {
        setError("Wrong password. Access denied.");
      } else {
        setError("Login failed. Is the backend reachable?");
      }
      setIsSubmitting(false);
    }
  };

  return (
    <main className={styles.page}>
      <section className={styles.card} aria-labelledby="login-heading">
        <header className={styles.brand}>
          <h1 id="login-heading" className={styles.wordmark}>
            quant-lab<span className={styles.cursor} aria-hidden="true">_</span>
          </h1>
          <p className={styles.tagline}>research workstation // authorized access only</p>
        </header>

        <form className={styles.form} onSubmit={handleSubmit}>
          <label className={styles.label} htmlFor="password">
            passphrase
          </label>
          <input
            id="password"
            className={styles.input}
            type="password"
            autoFocus
            autoComplete="current-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            placeholder="••••••••••••"
            disabled={isSubmitting}
          />
          {error && (
            <p className={styles.error} role="alert">
              {error}
            </p>
          )}
          <button
            className={styles.submit}
            type="submit"
            disabled={!password || isSubmitting}
          >
            {isSubmitting ? "verifying…" : "enter"}
          </button>
        </form>

        <footer className={styles.meta}>
          <span>single-user session</span>
          <span className={styles.metaDot} aria-hidden="true" />
          <span>httpOnly cookie auth</span>
        </footer>
      </section>
    </main>
  );
}
