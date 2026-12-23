/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        paper: "#faf7f0",
        card: "#fffdf8",
        ink: "#171614",
        "ink-soft": "#3a3731",
        muted: "#666057",
        rule: "#d5cdbd",
        crimson: "#8b1e24",
        forest: "#1f5f3a",
        ochre: "#8a5a00",
      },
      fontFamily: {
        display: ['"Playfair Display"', "Georgia", '"Times New Roman"', "serif"],
        serif: ['"Newsreader"', '"Source Serif 4"', "Georgia", "serif"],
        sans: ['"Inter"', "-apple-system", "BlinkMacSystemFont", '"Segoe UI"', "sans-serif"],
        mono: ['"IBM Plex Mono"', "ui-monospace", "SFMono-Regular", "monospace"],
      },
    },
  },
  plugins: [],
};
