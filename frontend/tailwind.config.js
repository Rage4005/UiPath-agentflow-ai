/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        navy: {
          950: '#060A14',
          900: '#0B1120',
          850: '#10172A',
          800: '#161F35',
          700: '#1E293B',
        },
        charcoal: {
          950: '#0D1017',
          900: '#121620',
          800: '#1A202E',
          700: '#252D3D',
        },
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', '-apple-system', 'sans-serif'],
        mono: ['JetBrains Mono', 'ui-monospace', 'SFMono-Regular', 'monospace'],
      },
    },
  },
  plugins: [],
};
