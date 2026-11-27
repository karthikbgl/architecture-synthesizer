import React, { useState } from "react";
import type { ApiClient } from "../api/client";
import { ThemeToggle } from "../components/ThemeToggle";
import type { Role, TokenResponse } from "../types/api";

interface LoginPageProps {
  api: ApiClient;
  onAuthenticated: (auth: TokenResponse) => void;
}

export const LoginPage: React.FC<LoginPageProps> = ({ api, onAuthenticated }) => {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<Role>("architect");
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent): Promise<void> => {
    e.preventDefault();
    setError(null);
    try {
      if (mode === "register") {
        await api.register(email, fullName, password, role);
      }
      const tokenResp = await api.login(email, password);
      onAuthenticated(tokenResp);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    }
  };

  return (
    <main className="container auth-container">
      <article>
        <header className="row-between">
          <div>
            <h1 style={{ marginBottom: 0 }}>ArchSynth</h1>
            <small className="muted">Ontology-Driven Architecture Studio</small>
          </div>
          <ThemeToggle />
        </header>

        <div role="group" style={{ marginBottom: "1rem" }}>
          <button
            type="button"
            className={mode === "login" ? "" : "outline secondary"}
            onClick={() => setMode("login")}
          >
            Sign In
          </button>
          <button
            type="button"
            className={mode === "register" ? "" : "outline secondary"}
            onClick={() => setMode("register")}
          >
            Register
          </button>
        </div>

        <form onSubmit={(e) => void handleSubmit(e)}>
          {mode === "register" ? (
            <label>
              Full Name
              <input value={fullName} onChange={(e) => setFullName(e.target.value)} required />
            </label>
          ) : null}

          <label>
            Email
            <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
          </label>

          <label>
            Password
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              minLength={8}
              required
            />
          </label>

          {mode === "register" ? (
            <label>
              Role
              <select value={role} onChange={(e) => setRole(e.target.value as Role)}>
                <option value="architect">Architect</option>
                <option value="viewer">Viewer</option>
              </select>
            </label>
          ) : null}

          {error ? <p className="error-banner">{error}</p> : null}
          <button type="submit">{mode === "login" ? "Sign In" : "Create Account"}</button>
        </form>
      </article>
    </main>
  );
};
