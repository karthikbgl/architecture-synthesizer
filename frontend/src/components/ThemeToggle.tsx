import React, { useEffect, useState } from "react";
import { applyTheme, getInitialTheme, type ThemeMode } from "../utils/theme";

export const ThemeToggle: React.FC = () => {
  const [theme, setTheme] = useState<ThemeMode>(() => getInitialTheme());

  useEffect(() => {
    applyTheme(theme);
  }, [theme]);

  const next: ThemeMode = theme === "light" ? "dark" : "light";

  return (
    <button
      type="button"
      className="outline secondary theme-btn"
      aria-label={`Switch to ${next} mode`}
      onClick={() => setTheme(next)}
    >
      {theme === "light" ? "Dark Mode" : "Light Mode"}
    </button>
  );
};
