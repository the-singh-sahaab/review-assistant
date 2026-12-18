import type { Config } from 'tailwindcss'

export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: { extend: { colors: { accent: '#99caff', muted: '#abb9d3', line: '#32415e' } } },
} satisfies Config
