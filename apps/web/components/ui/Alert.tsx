import Link from "next/link";

import { EXPIRED_MESSAGE } from "@/lib/auth";

export function Alert({ children }: { children: React.ReactNode }) {
  return (
    <p role="alert" className="rounded-lg border border-danger/40 px-3 py-2 text-danger">
      {children}
      {children === EXPIRED_MESSAGE && (
        <>
          {" "}
          <Link href="/signin" className="text-info underline">
            Sign in
          </Link>
        </>
      )}
    </p>
  );
}
