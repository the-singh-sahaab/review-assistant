// Static import for the same CDN reason as in Account.tsx (no dynamic chunks).
import { CreateMLCEngine, type MLCEngine } from '@mlc-ai/web-llm'
import { API_BASE, accessToken, tab } from './index'

export const browserName = 'Browser · Qwen 2.5 1.5B'
let socket: WebSocket | undefined
let engine: MLCEngine | undefined

export async function connectBrowser(progress: (message:string) => void) {
  if (socket?.readyState === WebSocket.OPEN) return
  if (!('gpu' in navigator)) throw new Error('WebGPU is unavailable. Use a hosted model or a WebGPU browser.')
  if (!engine) {
    await navigator.storage?.persist?.().catch(() => false)
    engine = await CreateMLCEngine('Qwen2.5-1.5B-Instruct-q4f16_1-MLC', {
      initProgressCallback: ({text}) => progress(text),
    }, {context_window_size: 8192})
  }
  progress('Connecting browser model…')
  const wsUrl = API_BASE
    ? `${API_BASE.replace(/^http/, 'ws')}/inference`
    : `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/inference`
  const ws = new WebSocket(wsUrl)
  socket = ws
  await new Promise<void>((resolve,reject) => {
    ws.onopen = () => ws.send(JSON.stringify({token:accessToken, tab}))
    ws.onclose = () => reject(new Error('Browser model disconnected. Try reconnecting.'))
    ws.onmessage = async event => {
      const {id, ready, messages, schema} = JSON.parse(event.data)
      if (ready) return resolve()
      try {
        const stream = await engine!.chat.completions.create({
          messages, temperature:0.1, max_tokens:1200, stream:true,
          ...(schema ? {response_format:{type:'json_object' as const, schema: JSON.stringify(schema)}} : {}),
        })
        for await (const chunk of stream) {
          const token = chunk.choices[0]?.delta.content
          if (token) ws.send(JSON.stringify({id,token}))
        }
        ws.send(JSON.stringify({id,done:true}))
      } catch {
        if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({id,error:true}))
      }
    }
  })
}
