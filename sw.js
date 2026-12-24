// Keep notices live. Never present a cached deadline as current.
self.addEventListener('fetch', event => {
  const req = event.request;
  if (req.mode === 'navigate' && req.url.startsWith(self.registration.scope)) {
    event.respondWith(fetch(req).catch(() => new Response(
      '<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>교육입법 모니터링</title><body style="background:#fff5ef;text-align:center;padding:15vh 1em;font:16px sans-serif"><h2>교육입법 모니터링</h2><p>인터넷 연결을 확인해 주세요.</p><a href="./">다시 시도</a></body></html>',
      {headers:{'Content-Type':'text/html; charset=utf-8'}}
    )));
  }
});
