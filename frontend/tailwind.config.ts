import type { Config } from 'tailwindcss'

/**
 * The 8-point grid. This replaces Tailwind's scale instead of extending it, so an off-grid
 * class such as `p-3` produces nothing. 4px is the one half-step, for gaps inside a component.
 */
const spacing = {
  0: '0', px: '1px', 1: '4px', 2: '8px', 4: '16px', 6: '24px', 8: '32px', 10: '40px', 12: '48px', 14: '56px',
  16: '64px', 20: '80px', 24: '96px', 32: '128px', 40: '160px', 48: '192px', 64: '256px', 72: '288px',
}

export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    spacing,
    borderRadius: { none: '0', sm: '4px', DEFAULT: '8px', lg: '16px', full: '9999px' },
    // Eight sizes, named by role. Line heights sit on the 4px half-step.
    fontSize: {
      micro: ['11px', '16px'],
      caption: ['12px', '16px'],
      small: ['13px', '20px'],
      body: ['14px', '24px'],
      lead: ['16px', '28px'],
      title: ['20px', '28px'],
      heading: ['24px', '32px'],
      display: ['32px', '40px'],
    },
    extend: {
      colors: {
        base: '#050506',
        // Opaque stand-in for glass, where text must not show through.
        solid: '#121315',
        // Neutrals are light laid over the ambient background, so every layer picks up its tint.
        raised: 'rgb(255 255 255 / .05)',
        hover: 'rgb(255 255 255 / .08)',
        line: 'rgb(255 255 255 / .08)',
        edge: 'rgb(255 255 255 / .18)',
        // Three text levels: read this, supporting, reference.
        ink: '#f1f1f0',
        dim: '#b3b3b1',
        faint: '#9a9a98',
        // Highlighter yellow marks evidence (citations, saved chats) and nothing decorative.
        mark: '#ecd94f',
        good: '#7ddb9a',
        bad: '#ff9187',
      },
      fontFamily: {
        sans: ['Inter Variable', 'system-ui', 'sans-serif'],
        mono: ['ui-monospace', 'Cascadia Code', 'SF Mono', 'Menlo', 'monospace'],
      },
    },
  },
} satisfies Config
