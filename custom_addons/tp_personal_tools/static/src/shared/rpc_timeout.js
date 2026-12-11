import { browser } from "@web/core/browser/browser";

/** Keep the scoped ORM's guards; bound only the transport of this view's uncached RPCs. */
export function withRpcTimeout(orm, timeout = 20000) {
    const scoped = Object.create(orm);
    scoped.rpc = (url, params, settings = {}) => {
        if (settings.cache) {
            return orm.rpc(url, params, settings);
        }
        const xhr = new browser.XMLHttpRequest();
        xhr.timeout = timeout;
        // Core RPC listens to error/load, but a native timeout otherwise leaves its promise pending.
        xhr.addEventListener("timeout", () => xhr.dispatchEvent(new Event("error")), { once: true });
        const options = { ...settings, xhr };
        delete options.cache; // Core rejects cache + xhr even when cache is false.
        return orm.rpc(url, params, options);
    };
    return scoped;
}
