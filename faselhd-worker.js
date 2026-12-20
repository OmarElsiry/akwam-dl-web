// ============================================================
//  FaselhdWorker — Client-Side FaselHD Helper
//  Delegates to server API; provides direct embed resolution
//  fallback via the same-origin provider endpoint.
// ============================================================

const FaselhdWorker = (() => {
    const corsFetch = url => requestProviderPage(url);

    async function resolveEmbedDirectly(embedUrl) {
        try {
            const html = await corsFetch(embedUrl);
            const srcMatch = html.match(/src=["']([^"']+)["']/i);
            if (srcMatch) return srcMatch[1];
            const fileMatch = html.match(/file["']?\s*:\s*["']([^"']+)["']/i);
            if (fileMatch) return fileMatch[1];
            return null;
        } catch {
            return null;
        }
    }

    return {
        resolveEmbedDirectly,
        corsFetch,
    };
})();
