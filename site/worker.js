// Cloudflare Worker: liefert die Website aus und leitet /api und /auth an Render weiter.
// So laufen Cookies als First-Party-Cookies auf derselben Domain.
export default {
  async fetch(req, env) {
    const u = new URL(req.url);
    if (u.pathname.startsWith("/api/") || u.pathname.startsWith("/auth/")) {
      const target = new URL(u.pathname + u.search, env.BACKEND_URL);
      const h = new Headers(req.headers);
      h.set("x-advance-ip", req.headers.get("cf-connecting-ip") || "");
      return fetch(new Request(target, {
        method: req.method, headers: h, redirect: "manual",
        body: ["GET", "HEAD"].includes(req.method) ? undefined : req.body,
      }));
    }
    return env.ASSETS.fetch(req);
  },
};
