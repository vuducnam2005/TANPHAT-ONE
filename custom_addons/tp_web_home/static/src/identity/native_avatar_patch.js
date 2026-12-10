import { useEffect } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { AvatarTag } from "@web/core/tags_list/avatar_tag";
import { ImageField } from "@web/views/fields/image/image_field";
import { Many2OneAvatarField } from "@web/views/fields/many2one_avatar/many2one_avatar_field";

const PLACEHOLDER = "/web/static/img/placeholder.png";
const AVATAR_MODELS = new Set(["res.partner", "res.users", "hr.employee", "hr.employee.public"]);
const AVATAR_FIELDS = new Set([
    "image_1920",
    "image_1024",
    "image_512",
    "image_256",
    "image_128",
    "avatar_1920",
    "avatar_1024",
    "avatar_512",
    "avatar_256",
    "avatar_128",
]);

function useOptionalIdentity(component) {
    return component?.env?.services?.tp_identity || null;
}

patch(ImageField.prototype, {
    setup() {
        super.setup();
        this.tpIdentity = useOptionalIdentity(this);
        useEffect(
            (seq) => {
                void seq;
                const info = this._tpTargetEntity();
                if (info && this.tpIdentity) {
                    const ver = this.tpIdentity.getVersion(info.model, info.id);
                    if (ver && ver !== this._tpLastFailedVer) {
                        this.state.isValid = true;
                    }
                }
            },
            () => [this.tpIdentity?.state?.versionSeq]
        );
    },

    _tpTargetEntity() {
        const record = this.props.record;
        if (!record) {
            return null;
        }
        if (this.fieldType === "many2one") {
            const rel = record.fields?.[this.props.name]?.relation;
            const val = record.data?.[this.props.name];
            if (rel && val?.id && AVATAR_MODELS.has(rel)) {
                return { model: rel, id: val.id };
            }
            return null;
        }
        if (AVATAR_MODELS.has(record.resModel) && record.resId && AVATAR_FIELDS.has(this.props.name)) {
            return { model: record.resModel, id: record.resId };
        }
        return null;
    },

    onImageError() {
        const info = this._tpTargetEntity();
        this._tpLastFailedVer = info && this.tpIdentity ? this.tpIdentity.getVersion(info.model, info.id) : "";
        super.onImageError?.();
    },

    getUrl(imageFieldName) {
        if (!this.props.reload && this.lastURL) {
            return this.lastURL;
        }
        const info = this._tpTargetEntity();
        const tpIdentity = this.tpIdentity;
        if (info && tpIdentity) {
            void tpIdentity.state.versionSeq;
            const data = this.props.record.data[imageFieldName];
            const content = data?.content || this.props.record.data[this.props.name]?.content;
            if (!content && !this.props.record.dirty) {
                const live = tpIdentity.getEntityInfo(info.model, info.id);
                if (live?.version) {
                    if (live.hasImage === false && !this.props.record.data[this.props.name]) {
                        return PLACEHOLDER;
                    }
                    if (!this.state.isValid) {
                        return PLACEHOLDER;
                    }
                    this.lastURL = tpIdentity.versionedUrl(
                        info.model,
                        info.id,
                        imageFieldName || this.props.name,
                        live.version
                    );
                    return this.lastURL;
                }
            }
        }
        return super.getUrl(imageFieldName);
    },
});

patch(Many2OneAvatarField.prototype, {
    setup() {
        super.setup();
        this.tpIdentity = useOptionalIdentity(this);
    },

    get uniqueId() {
        const relation = this.props.record?.fields?.[this.props.name]?.relation;
        if (relation && this.value?.id && this.tpIdentity) {
            const v = this.tpIdentity.getVersion(relation, this.value.id);
            if (v) {
                return v;
            }
        }
        return super.uniqueId;
    },

    getAvatarItemUrl(relation, id) {
        if (this.tpIdentity && relation && id) {
            return this.tpIdentity.versionedUrl(relation, id, "avatar_128");
        }
        return `/web/image/${relation}/${id}/avatar_128`;
    },
});

patch(AvatarTag.prototype, {
    setup() {
        super.setup?.();
        this.tpIdentity = useOptionalIdentity(this);
    },

    get resolvedImageUrl() {
        if (this.tpIdentity && this.props.imageUrl) {
            return this.tpIdentity.versionedUrl(this.props.imageUrl);
        }
        return this.props.imageUrl;
    },
});
