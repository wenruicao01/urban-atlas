// Proxy API calls to the Vercel deployment so this mirror works
// in regions where vercel.app is unreachable.
export async function onRequest(context) {
  const url = new URL(context.request.url);
  const upstream = "https://koala-atlas.vercel.app" + url.pathname + url.search;
  const response = await fetch(upstream, {
    method: context.request.method,
    headers: { "accept": "application/json" },
  });
  return new Response(response.body, {
    status: response.status,
    headers: { "content-type": response.headers.get("content-type") || "application/json" },
  });
}
