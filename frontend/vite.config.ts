import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const proxy = { '/api': { target: 'http://127.0.0.1:8080', changeOrigin: true } }
const websocket = { '/inference': { target: 'http://127.0.0.1:8080', ws: true, changeOrigin: true } }
export default defineConfig({ plugins: [react()], server: { proxy: { ...proxy, ...websocket } }, preview: { proxy } })
