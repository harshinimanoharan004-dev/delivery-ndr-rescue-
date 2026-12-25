/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      colors: {
        wa: {
          dark: '#075E54',
          teal: '#128C7E',
          green: '#25D366',
          light: '#DCF8C6',
          bg: '#EFEAE2',
        },
      },
    },
  },
  plugins: [],
}
