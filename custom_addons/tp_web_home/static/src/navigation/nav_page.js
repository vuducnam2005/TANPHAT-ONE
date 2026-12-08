import { Component, computed, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import {
    LEGACY_NAV_SECTION_MAP,
    NAV_GROUP_BY_KEY,
    NAV_PAGE_TAG,
    NAV_STATUS,
    NAV_STATUS_LABELS,
    indexMenus,
    navRelease,
    resolveGroup,
} from "./nav_catalog";
import { isModifiedNavClick, openNavLeaf } from "./nav_open";

const HOME_ACTION = "tp_web_home.action_home";
const HOME_MENU_XMLID = "tp_web_home.menu_home";

/**
 * NAV-GROUPS-001 — group hub ("Nhân sự và Hành chính", "Văn phòng số", …) and section status page
 * ("Chưa phát hành" / "Chưa phát triển").
 *
 * Static by design: it only reads the catalog, the server-filtered menu tree and the release
 * flags in the session. No business RPC, no sample figure, no create/approve/sign button.
 */
export class TpNavPage extends Component {
    static template = "tp_web_home.NavPage";
    props = useProps();

    setup() {
        this.menu = useService("menu");
        this.action = useService("action");
    }

    get params() {
        return this.props?.action?.params || {};
    }

    get sectionKey() {
        const raw = this.params.section || "";
        return (raw && LEGACY_NAV_SECTION_MAP[`${this.params.group}:${raw}`]) || raw;
    }

    group = computed(() => {
        const spec = NAV_GROUP_BY_KEY[this.params.group];
        if (!spec) {
            return null;
        }
        const menus = indexMenus(this.menu.getMenuAsTree("root"));
        return resolveGroup(spec, menus, { release: navRelease(), debug: odoo.debug || "" });
    });

    sectionSpec = computed(() => {
        const spec = NAV_GROUP_BY_KEY[this.params.group];
        return spec?.sections?.find((s) => s.key === this.sectionKey) || null;
    });

    section = computed(() => {
        const group = this.group();
        if (!group || !this.sectionKey) {
            return null;
        }
        return group.sections.find((s) => s.key === this.sectionKey) || null;
    });

    get isHub() {
        return !this.sectionKey;
    }

    get isHidden() {
        return Boolean(this.sectionKey && this.sectionSpec() && !this.section());
    }

    statusLabel(status) {
        return NAV_STATUS_LABELS[status] || "";
    }

    isPlaceholder(section) {
        return Boolean(section && section.status !== NAV_STATUS.ACTIVE);
    }

    statusText(section) {
        if (!section) {
            return "";
        }
        if (section.status === NAV_STATUS.UNRELEASED) {
            return (
                section.placeholderNote ||
                "Chức năng này đã có trong kế hoạch phát triển nhưng chưa được phát hành chính thức trên hệ thống."
            );
        }
        if (section.status === NAV_STATUS.UNDEVELOPED) {
            return section.placeholderNote || "Chức năng này chưa được phát triển.";
        }
        return section.description;
    }

    previewLeaves(section) {
        return (section?.leaves || []).slice(0, 4);
    }

    async onLeafClick(ev, leaf) {
        if (isModifiedNavClick(ev)) {
            return;
        }
        ev.preventDefault();
        await openNavLeaf({ menu: this.menu, action: this.action }, leaf);
    }

    async openHub(ev) {
        if (ev && isModifiedNavClick(ev)) {
            return;
        }
        ev?.preventDefault();
        const group = this.group();
        if (group?.hub) {
            await openNavLeaf({ menu: this.menu, action: this.action }, group.hub);
        }
    }

    async goHome(ev) {
        if (ev && isModifiedNavClick(ev)) {
            return;
        }
        ev?.preventDefault();
        await this.action.doAction(HOME_ACTION, { clearBreadcrumbs: true });
        const home = this.menu.getAll().find((m) => m.xmlid === HOME_MENU_XMLID);
        if (home) {
            this.menu.setCurrentMenu(home);
        }
    }
}

registry.category("actions").add(NAV_PAGE_TAG, TpNavPage);
