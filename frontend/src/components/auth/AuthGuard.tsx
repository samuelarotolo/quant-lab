"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { fetchMe } from "@/lib/api";
import styles from "./auth.module.css";

type Props = {
  children: React.ReactNode;
};

/**
 * Client-side auth gate: checks /api/auth/me on mount and redirects to
 * /login on 401 (or any failure).
 */
export function AuthGuard({ children }: Props) {
  const router = useRouter();
  const [isAuthenticated, setIsAuthenticated] = useState(false);

  useEffect(() => {
    let isCancelled = false;
    fetchMe()
      .then(() => {
        if (!isCancelled) setIsAuthenticated(true);
      })
      .catch(() => {
        if (!isCancelled) router.replace("/login");
      });
    return () => {
      isCancelled = true;
    };
  }, [router]);

  if (!isAuthenticated) {
    return (
      <div className={styles.checking}>
        <span className={styles.checkingLabel}>authenticating</span>
        <span className={styles.cursor} aria-hidden="true" />
      </div>
    );
  }

  return <>{children}</>;
}
