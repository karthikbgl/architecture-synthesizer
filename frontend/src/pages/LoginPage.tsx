import React, { useEffect, useState } from "react";
import type { ApiClient } from "../api/client";
import { ThemeToggle } from "../components/ThemeToggle";
import type { PluginDescriptor, Role, TokenResponse } from "../types/api";

interface LoginPageProps {
  api: ApiClient;
  onAuthenticated: (auth: TokenResponse) => void;
}

const FALLBACK_PROVIDERS: Array<{ name: string; display_name: string }> = [
  { name: "local", display_name: "Local Account (Built-in)" },
  { name: "ldap", display_name: "LDAP / Active Directory" },
  { name: "oidc", display_name: "OIDC / Entra ID / Okta" },
];

export const LoginPage: React.FC<LoginPageProps> = ({ api, onAuthenticated }) => {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [provider, setProvider] = useState("local");
  const [providers, setProviders] = useState<Array<{ name: string; display_name: string }>>(
    FALLBACK_PROVIDERS
  );
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<Role>("architect");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    void api
      .listIdentityProviders()
      .then((list: PluginDescriptor[]) => {
        if (!cancelled && Array.isArray(list) && list.length > 0) {
          setProviders(list.map((p) => ({ name: p.name, display_name: p.display_name })));
        }
      })
      .catch(() => {
        // Keep fallback directory list when offline or unmocked
      });
    return () => {
      cancelled = true;
    };
  }, [api]);

  const handleSubmit = async (e: React.FormEvent): Promise<void> => {
    e.preventDefault();
    setError(null);
    try {
      if (mode === "register") {
        await api.register(email, fullName, password, role);
      }
      const tokenResp = await api.login(email, password, mode === "register" ? "local" : provider);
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
            onClick={() => {
              setMode("register");
              setProvider("local");
            }}
          >
            Register
          </button>
        </div>

        {mode === "login" ? (
          <div style={{ marginBottom: "0.75rem" }}>
            <label>
              Identity Directory
              <select
                aria-label="Identity Directory"
                value={provider}
                onChange={(e) => setProvider(e.target.value)}
              >
                {providers.map((p) => (
                  <option key={p.name} value={p.name}>
                    {p.display_name}
                  </option>
                ))}
              </select>
            </label>
            {provider === "local" ? (
              <div className="row-between" style={{ gap: "0.4rem", marginTop: "0.35rem" }}>
                <button
                  type="button"
                  className="outline secondary btn-compact"
                  onClick={() => {
                    setEmail("superuser@archsynth.local");
                    setPassword("SuperUser123!");
                  }}
                >
                  Fill Super User
                </button>
                <button
                  type="button"
                  className="outline secondary btn-compact"
                  onClick={() => {
                    setEmail("architect@archsynth.local");
                    setPassword("Architect123!");
                  }}
                >
                  Fill Architect
                </button>
              </div>
            ) : (
              <small className="muted">
                Roles (Super User / Architect / Viewer) are mapped automatically from directory groups.
              </small>
            )}
          </div>
        ) : null}

        <form onSubmit={(e) => void handleSubmit(e)}>
          {mode === "register" ? (
            <label>
              Full Name
              <input value={fullName} onChange={(e) => setFullName(e.target.value)} required />
            </label>
          ) : null}

          <label>
            {provider === "ldap" ? "Directory Username or Email" : "Email"}
            <input
              type={provider === "ldap" ? "text" : "email"}
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            />
          </label>

          <label>
            {provider === "oidc" ? "OIDC Access Token" : "Password"}
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              minLength={provider === "local" ? 8 : 1}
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
