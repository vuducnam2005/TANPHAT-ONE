/** @odoo-module **/
import { Component, onMounted, onWillStart, proxy, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { InlineErrors } from "@tp_web_home/validation/inline_errors";
import { saveError } from "@tp_web_home/validation/validation";
import { TpRequestCreateModal } from "../create/create_modal";
import { foldText } from "../prefs";

export class TpRequestCatalog extends Component {
    static template = "tp_request.Catalog";
    static components = { InlineErrors, TpRequestCreateModal };
    props = useProps();

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");

        this.state = proxy({
            loading: true,
            error: null,
            data: null,
            search: "",
            category: "all",
            favoritesOnly: false,
            previewType: null,
            createTypeId: 0,
        });

        onWillStart(() => this.load());
        onMounted(() => {});
    }

    async load() {
        this.state.loading = true;
        this.state.error = null;
        try {
            this.state.data = await this.orm.call("tp.request", "tp_catalog_data", []);
        } catch (err) {
            this.state.error = saveError(err, { verb: "tải danh mục mẫu yêu cầu", write: false });
        } finally {
            this.state.loading = false;
        }
    }

    get filteredTypes() {
        const list = this.state.data?.types || [];
        const q = foldText(this.state.search);
        const cat = this.state.category || "all";
        return list.filter((t) => {
            if (cat !== "all" && t.category !== cat) {
                return false;
            }
            if (this.state.favoritesOnly && !t.is_favorite) {
                return false;
            }
            if (!q) {
                return true;
            }
            const hay = foldText(
                `${t.name} ${t.code} ${t.description || ""} ${t.guidance || ""} ${t.category_label || ""}`
            );
            return hay.includes(q);
        });
    }

    get favoriteCount() {
        return (this.state.data?.types || []).filter((t) => t.is_favorite).length;
    }

    async toggleFavorite(ev, t) {
        ev.stopPropagation();
        try {
            const res = await this.orm.call("tp.request", "tp_toggle_favorite_type", [t.id]);
            t.is_favorite = Boolean(res?.is_favorite);
        } catch (err) {
            this.notification.add(err?.data?.message || "Không thể cập nhật yêu thích.", { type: "danger" });
        }
    }

    openCreateFromType(t) {
        this.state.previewType = null;
        this.state.createTypeId = t.id;
    }

    onCreated() {
        this.state.createTypeId = 0;
        this.env.bus.trigger("TP_REQUEST:REFRESH_COUNTS");
    }
}

registry.category("actions").add("tp_request.catalog", TpRequestCatalog);
