import http from 'node:http';
import net from 'node:net';

const PROXY_HOST = process.env.PROXY_HOST || '127.0.0.1';
const PROXY_PORT = Number(process.env.PROXY_PORT || 8080);
const FRONTEND_URL = new URL(process.env.FRONTEND_URL || 'http://127.0.0.1:5173');
const BACKEND_URL = new URL(process.env.BACKEND_URL || 'http://127.0.0.1:8000');

const BACKEND_EXACT_PATHS = new Set(['/docs', '/redoc', '/openapi.json']);
const BACKEND_PREFIXES = ['/api/', '/docs/', '/redoc/'];

function selectUpstream(urlPath = '/') {
  const pathname = urlPath.split('?')[0] || '/';
  if (
    pathname === '/api' ||
    BACKEND_EXACT_PATHS.has(pathname) ||
    BACKEND_PREFIXES.some((prefix) => pathname.startsWith(prefix))
  ) {
    return BACKEND_URL;
  }
  return FRONTEND_URL;
}

function buildForwardedHeaders(req, upstreamUrl) {
  const headers = { ...req.headers };
  const remoteIp = req.socket.remoteAddress || '127.0.0.1';
  const priorFor = req.headers['x-forwarded-for'];
  const incomingProto = req.headers['x-forwarded-proto'] || 'http';
  const incomingHost = req.headers['x-forwarded-host'] || req.headers.host || `${PROXY_HOST}:${PROXY_PORT}`;

  headers['x-forwarded-for'] = priorFor ? `${priorFor}, ${remoteIp}` : remoteIp;
  headers['x-forwarded-proto'] = incomingProto;
  headers['x-forwarded-host'] = incomingHost;
  headers['x-real-ip'] = req.headers['x-real-ip'] || remoteIp;
  headers.host = upstreamUrl.host;
  return headers;
}

const server = http.createServer((req, res) => {
  const upstream = selectUpstream(req.url);
  const proxyReq = http.request(
    {
      hostname: upstream.hostname,
      port: Number(upstream.port),
      path: req.url,
      method: req.method,
      headers: buildForwardedHeaders(req, upstream),
      timeout: 90000,
    },
    (proxyRes) => {
      res.writeHead(proxyRes.statusCode || 502, proxyRes.headers);
      proxyRes.pipe(res, { end: true });
    },
  );

  proxyReq.on('timeout', () => {
    proxyReq.destroy(new Error('Upstream request timed out'));
  });

  proxyReq.on('error', (err) => {
    if (!res.headersSent) {
      res.writeHead(502, { 'Content-Type': 'application/json' });
      res.end(
        JSON.stringify({
          detail: {
            code: 'PROXY_UPSTREAM_UNAVAILABLE',
            message: `Upstream service unavailable (${upstream.origin}): ${err.message}`,
          },
        }),
      );
    } else {
      res.end();
    }
  });

  req.pipe(proxyReq, { end: true });
});

server.on('upgrade', (req, socket, head) => {
  const upstream = selectUpstream(req.url);
  const upstreamSocket = net.connect(Number(upstream.port), upstream.hostname, () => {
    const headerLines = Object.entries(buildForwardedHeaders(req, upstream)).map(
      ([k, v]) => `${k}: ${Array.isArray(v) ? v.join(', ') : v}`,
    );
    const rawRequest = `${req.method} ${req.url} HTTP/${req.httpVersion}\r\n${headerLines.join('\r\n')}\r\n\r\n`;
    upstreamSocket.write(rawRequest);
    if (head?.length) {
      upstreamSocket.write(head);
    }
    upstreamSocket.pipe(socket);
    socket.pipe(upstreamSocket);
  });

  upstreamSocket.on('error', () => socket.destroy());
  socket.on('error', () => upstreamSocket.destroy());
});

server.listen(PROXY_PORT, PROXY_HOST, () => {
  console.log(
    `[BriefReady Proxy] Listening on http://${PROXY_HOST}:${PROXY_PORT} -> frontend ${FRONTEND_URL.origin}, backend ${BACKEND_URL.origin}`,
  );
});

const shutdown = () => {
  server.close(() => process.exit(0));
};

process.on('SIGINT', shutdown);
process.on('SIGTERM', shutdown);
