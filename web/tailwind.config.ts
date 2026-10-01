import type { Config } from "tailwindcss";

// Every color comes from the CSS variables in app/globals.css (the single theme definition).
const token = (name: string) => `rgb(var(--${name}) / <alpha-value>)`;

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./lib/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: token("bg"), // page background
        panel: token("surface"), // panels, popovers
        card: token("surface"),
        subtle: token("subtle"), // quiet fills: chips, hover rows
        line: token("line"),
        paper: token("text"), // primary text
        mute: token("muted"), // secondary text
        lime: token("accent"), // primary action / selection (name kept for existing classes)
        accent: token("accent"),
        focus: token("focus"),
        onaccent: token("on-accent"),
        clay: token("danger"),
        ok: token("ok"),
      },
      fontFamily: {
        serif: ["var(--font-serif)", "Georgia", "serif"],
        sans: ["var(--font-sans)", "Segoe UI", "sans-serif"],
      },
      boxShadow: {
        card: "0 8px 24px rgba(16,24,40,0.10), 0 1px 3px rgba(16,24,40,0.06)",
      },
    },
  },
  plugins: [],
};

export default config;
