import axios from 'axios'

const client = axios.create({
  baseURL: '/api/v1',
  headers: { 'Content-Type': 'application/json' },
  timeout: 15_000,
})

// Intercept errors for global handling
client.interceptors.response.use(
  (res) => res,
  (err) => {
    const msg =
      err?.response?.data?.detail ||
      err?.message ||
      'An unexpected error occurred'
    console.error('[API]', msg, err?.response?.status)
    return Promise.reject(new Error(msg))
  },
)

export default client
