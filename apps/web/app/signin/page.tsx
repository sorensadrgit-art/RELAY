"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { setToken } from "@/lib/auth";
import { BUTTON, INPUT, PANEL, PRIVACY_URL } from "@/lib/ui";

const JWT_SHAPE = /^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/;

export default function SignInPage() {
  const router = useRouter();
  const [value, setValue] = useState("");
  const token = value.trim();
  const valid = JWT_SHAPE.test(token);

  return (
    <form
      className={`${PANEL} mt-6`}
      onSubmit={(e) => {
        e.preventDefault();
        if (!valid) return;
        setToken(token);
        router.replace("/");
      }}
    >
      <h1 className="text-xl font-semibold">Sign in</h1>
      <p className="text-muted">
        RELAY is in private development. Sign in with a development token issued by the project
        owner; hosted sign-in is not available yet.
      </p>
      <p className="text-muted">
        Your requests go to Google and Tavily to find an answer, so leave out personal or
        confidential information.{" "}
        <a href={PRIVACY_URL} className="text-info underline" rel="noreferrer">
          Privacy notice
        </a>
      </p>
      <label className="flex flex-col gap-2">
        <span className="font-medium">Development token</span>
        <textarea
          className={`${INPUT} min-h-28 py-3 font-mono text-sm`}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          autoComplete="off"
          spellCheck={false}
          aria-describedby="token-hint"
          aria-invalid={token.length > 0 && !valid}
        />
      </label>
      {/* role=status announces the hint when invalid input replaces it. */}
      <p id="token-hint" role="status" className="text-sm text-muted">
        {token && !valid
          ? "A token has three dot-separated parts and no spaces."
          : "The token is kept in this browser only."}
      </p>
      <button type="submit" disabled={!valid} className={`${BUTTON} self-start`}>
        Sign in
      </button>
    </form>
  );
}
