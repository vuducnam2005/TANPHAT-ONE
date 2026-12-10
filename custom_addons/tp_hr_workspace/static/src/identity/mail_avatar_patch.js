import { patch } from "@web/core/utils/patch";
import { Avatar } from "@mail/views/web/fields/avatar/avatar";
import { AvatarCard } from "@mail/core/web/avatar_card/avatar_card";
import { Many2OneAvatarUserField } from "@mail/views/web/fields/many2one_avatar_user_field/many2one_avatar_user_field";
import { ResPartner } from "@mail/core/common/res_partner_model";
import { ResUsers } from "@mail/core/common/res_users_model";

function useOptionalIdentity(component) {
    return component?.env?.services?.tp_identity || null;
}

patch(Many2OneAvatarUserField.prototype, {
    setup() {
        super.setup();
        this.tpIdentity = useOptionalIdentity(this);
    },

    get uniqueId() {
        const relation = this.relation;
        if (relation && this.value?.id && this.tpIdentity) {
            const v = this.tpIdentity.getVersion(relation, this.value.id);
            if (v) {
                return v;
            }
        }
        return super.uniqueId;
    },
});

patch(Avatar.prototype, {
    setup() {
        super.setup();
        this.tpIdentity = useOptionalIdentity(this);
    },

    get src() {
        const base = super.src;
        if (this.tpIdentity && this.props.resModel && this.props.resId) {
            return this.tpIdentity.versionedUrl(
                this.props.resModel,
                this.props.resId,
                "avatar_128",
                this.props.uniqueId || ""
            );
        }
        return base;
    },
});

patch(AvatarCard.prototype, {
    setup() {
        super.setup();
        this.tpIdentity = useOptionalIdentity(this);
    },

    get avatarUrl() {
        const url = super.avatarUrl;
        if (this.tpIdentity && url) {
            return this.tpIdentity.versionedUrl(url);
        }
        return url;
    },
});

patch(ResPartner.prototype, {
    get avatarUrl() {
        const base = super.avatarUrl;
        const tpIdentity = this.store?.env?.services?.tp_identity;
        if (tpIdentity && this.id) {
            return tpIdentity.versionedUrl(base);
        }
        return base;
    },
});

patch(ResUsers.prototype, {
    get avatarUrl() {
        const base = super.avatarUrl;
        const tpIdentity = this.store?.env?.services?.tp_identity;
        if (tpIdentity && this.id) {
            return tpIdentity.versionedUrl(base);
        }
        return base;
    },
});
