import axios from 'axios'

// 生产环境挂载在 /web 下，API 路径为 /web/api
// 开发环境通过 vite proxy 转发 /web/api → localhost:8080/web/api
const http = axios.create({ baseURL: '/web/api', timeout: 15000 })

// ── 统计 ──────────────────────────────────────────────
export const getStats = () => http.get('/stats')

// ── 记忆 ──────────────────────────────────────────────
export const getMemories = (params: {
  page?: number
  page_size?: number
  user_id?: string
  keyword?: string
}) => http.get('/memories', { params })

export const deleteMemory = (id: number) => http.delete(`/memories/${id}`)

export const getMemoryUsers = () => http.get('/memories/users')

// ── 图谱 ──────────────────────────────────────────────
export const getEntities = (params: {
  page?: number
  page_size?: number
  user_id?: string
  keyword?: string
}) => http.get('/graph/entities', { params })

export const getRelations = (params: {
  page?: number
  page_size?: number
  user_id?: string
}) => http.get('/graph/relations', { params })

// ── 配置 ──────────────────────────────────────────────
export const listConfigs = () => http.get('/config')
export const getConfig = (name: string) => http.get(`/config/${name}`)
export const updateConfig = (name: string, content: string) =>
  http.put(`/config/${name}`, { content })

// ── 日志 ──────────────────────────────────────────────
export const getLogs = (name: string, params: { lines?: number; filter?: string }) =>
  http.get(`/logs/${name}`, { params })
