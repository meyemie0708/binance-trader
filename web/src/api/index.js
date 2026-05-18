import axios from 'axios'

const http = axios.create({ baseURL: '/api' })

const apiToken = import.meta.env.VITE_API_TOKEN || localStorage.getItem('BINANCE_TRADER_API_TOKEN')
if (apiToken) {
  http.defaults.headers.common['X-API-Token'] = apiToken
}

export const getAccount  = ()          => http.get('/account').then(r => r.data)
export const getPositions = ()         => http.get('/positions').then(r => r.data)
export const getTrades   = (limit=20)  => http.get('/trades', { params: { limit } }).then(r => r.data)
export const getSignals  = ()          => http.get('/signals').then(r => r.data)
export const getStatus   = ()          => http.get('/status').then(r => r.data)
export const closePosition  = (symbol)  => http.post(`/positions/${symbol}/close`).then(r => r.data)
export const getOrders      = ()        => http.get('/orders').then(r => r.data)
export const cancelOrder    = (orderId, symbol, isAlgo) =>
  http.delete(`/orders/${orderId}`, { params: { symbol, is_algo: isAlgo } }).then(r => r.data)
export const getBreakout    = ()        => http.get('/breakout').then(r => r.data)
