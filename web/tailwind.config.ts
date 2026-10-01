import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./lib/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#0e1110",
        panel: "#171c19",
        card: "#1e2621",
        line: "#2c3530",
        paper: "#f3f0e7",
        mute: "#a39e91",
        lime: "#d6ff4a",
        clay: "#e09a62",
      },
      fontFamily: {
        serif: ["var(--font-serif)", "Georgia", "serif"],
        sans: ["var(--font-sans)", "Segoe UI", "sans-serif"],
      },
      boxShadow: {
        card: "0 16px 40px rgba(0,0,0,0.28)",
      },
    },
  },
  plugins: [],
};

export default config;
