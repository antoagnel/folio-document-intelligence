// Keep uploads and evidence on the same origin as the dashboard.
async function proxy(request, {params}) {
  const {path} = await params;
  const url = new URL(process.env.API_URL || "http://127.0.0.1:8000");
  url.pathname = "/" + path.map(encodeURIComponent).join("/");
  url.search = new URL(request.url).search;
  const type = request.headers.get("content-type");
  try {
    const response = await fetch(url, {
      method: request.method,
      headers: type ? {"content-type": type} : {},
      // Stream multipart bytes to the API's bounded reader without buffering the whole upload.
      ...(request.method === "POST" && request.body ? {body: request.body, duplex: "half"} : {}),
      cache: "no-store",
    });
    const headers = new Headers({"cache-control": "no-store"});
    for (const name of ["content-type","content-disposition"]) {
      if (response.headers.has(name)) headers.set(name,response.headers.get(name));
    }
    return new Response(response.body, {status:response.status, headers});
  } catch {
    return Response.json({detail:"Cannot reach the local API. Check that FastAPI is running."},{status:502});
  }
}
export { proxy as GET, proxy as POST };

export async function DELETE(request, context) {
  const {path} = await context.params;
  if (path.length !== 2 || path[0] !== "documents" || !/^[a-zA-Z0-9-]+$/.test(path[1])) {
    return Response.json({detail:"Unknown document path."},{status:404});
  }
  return proxy(request, context);
}
