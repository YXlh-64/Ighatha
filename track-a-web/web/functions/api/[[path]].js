// Keep the Wabel session on the Pages origin. Bind these values in Production.
export async function onRequest({ request, env }) {
  const incoming = new URL(request.url)
  if (incoming.protocol !== 'https:') return new Response('HTTPS required.', { status: 400 })
  if (incoming.hostname !== env.SITE_HOST || !env.API_ORIGIN || !env.ORIGIN_KEY) {
    return new Response('API setup is incomplete.', { status: 503 })
  }

  const upstream = new URL(env.API_ORIGIN)
  if (upstream.protocol !== 'https:') return new Response(null, { status: 503 })
  upstream.pathname = incoming.pathname
  upstream.search = incoming.search

  const headers = new Headers({ 'X-Wabel-Origin-Key': env.ORIGIN_KEY })
  const clientIp = request.headers.get('CF-Connecting-IP')
  if (clientIp) headers.set('X-Wabel-Client-IP', clientIp)
  for (const name of ['Accept', 'Content-Type', 'X-CSRF-Token', 'Idempotency-Key', 'If-Match']) {
    if (request.headers.has(name)) headers.set(name, request.headers.get(name))
  }
  const session = request.headers.get('Cookie')?.split(';').map(part => part.trim())
    .find(part => part.startsWith('cr_session='))
  if (session) headers.set('Cookie', session)

  const response = await fetch(upstream, {
    method: request.method, headers, body: request.body, redirect: 'manual', cache: 'no-store',
  })
  const outgoing = new Response(response.body, response)
  outgoing.headers.set('Cache-Control', 'no-store')
  return outgoing
}
