/** @odoo-module */
import { proxy } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { saveError } from "@tp_web_home/validation/validation";
import { CorrectionFormDialog } from "@tp_hr_attendance/mine";

function randomTurnToken() {
    if (typeof crypto !== "undefined" && crypto.randomUUID) {
        return crypto.randomUUID().replace(/[^A-Za-z0-9]/g, "").slice(0, 24);
    }
    return `t${Date.now()}${Math.random().toString(36).slice(2, 10)}`;
}

export const tpAiAssistantService = {
    dependencies: ["orm", "action", "dialog"],

    start(env, { orm, action, dialog }) {
        let requestEpoch = 0;

        const state = proxy({
            open: false,
            expanded: false,
            surface: "hr",
            pageContext: {},
            loading: false,
            sending: false,
            bootstrap: null,
            conversationId: false,
            conversations: [],
            messages: [],
            draftText: "",
            lastFailedText: "",
            inlineError: null,
            confirmDeleteId: null,
            adminModalOpen: false,
        });

        function resetSessionCache() {
            requestEpoch++;
            state.sending = false;
            state.loading = false;
            state.bootstrap = null;
            state.conversationId = false;
            state.conversations = [];
            state.messages = [];
            state.inlineError = null;
            state.confirmDeleteId = null;
            state.lastFailedText = "";
        }

        async function loadBootstrap(force = false) {
            if (state.bootstrap && !force) {
                return;
            }
            const epoch = ++requestEpoch;
            state.loading = true;
            state.inlineError = null;
            try {
                const data = await orm.call("tp.ai.assistant", "tp_bootstrap", [state.surface, state.pageContext]);
                if (epoch !== requestEpoch) {
                    return;
                }
                // Guard session/company mismatch across stale tabs
                if (state.bootstrap && (state.bootstrap.user_id !== data.user_id || state.bootstrap.company_id !== data.company_id)) {
                    state.messages = [];
                }
                state.bootstrap = data;
                state.conversationId = data.active_conversation_id || false;
                state.conversations = data.conversations || [];
                state.messages = data.messages || [];
            } catch (err) {
                if (epoch === requestEpoch) {
                    state.inlineError = saveError(err, { verb: "tải trợ lý AI" });
                }
            } finally {
                if (epoch === requestEpoch) {
                    state.loading = false;
                }
            }
        }

        function setPageContext(ctx = {}) {
            const nextSurface = ctx.surface || state.surface || "hr";
            state.surface = nextSurface;
            state.pageContext = Object.assign({}, ctx);
        }

        async function openDrawer(opts = {}) {
            if (opts.surface || opts.pageContext) {
                setPageContext({ surface: opts.surface || state.surface, ...(opts.pageContext || {}) });
            }
            const curCompId = env.services?.company?.currentCompany?.id;
            if (state.bootstrap && curCompId && state.bootstrap.company_id !== curCompId) {
                resetSessionCache();
            }
            state.open = true;
            await loadBootstrap(false);
            if (opts.prefillPrompt) {
                state.draftText = opts.prefillPrompt;
            }
        }

        function closeDrawer() {
            state.open = false;
            state.confirmDeleteId = null;
        }

        async function toggleDrawer(opts = {}) {
            if (state.open) {
                closeDrawer();
                return;
            }
            await openDrawer(opts);
        }

        function toggleExpand() {
            state.expanded = !state.expanded;
        }

        async function sendMessage(rawText) {
            const text = String(rawText ?? state.draftText ?? "").trim();
            if (!text || state.sending) {
                return;
            }
            const epoch = ++requestEpoch;
            const turnToken = randomTurnToken();
            state.sending = true;
            state.inlineError = null;
            state.lastFailedText = "";

            const optimisticUser = {
                id: `tmp-${turnToken}`,
                role: "user",
                content: text,
                created_at: "",
                citations: [],
                optimistic: true,
            };
            state.messages = [...state.messages, optimisticUser];
            if (rawText === undefined) {
                state.draftText = "";
            }

            try {
                const res = await orm.call("tp.ai.assistant", "tp_send_message", [
                    state.conversationId || false,
                    text,
                    state.surface,
                    state.pageContext,
                    turnToken,
                ]);
                if (epoch !== requestEpoch) {
                    return;
                }
                state.conversationId = res.conversation_id;
                const filtered = state.messages.filter((m) => m.id !== optimisticUser.id);
                state.messages = [...filtered, res.user_message, res.assistant_message];
                // Refresh conversation selector title without losing active thread
                if (!state.conversations.some((c) => c.id === res.conversation_id)) {
                    state.conversations = [
                        { id: res.conversation_id, name: res.conversation_name, surface: state.surface, last_message_at: res.assistant_message.created_at },
                        ...state.conversations,
                    ];
                } else {
                    state.conversations = state.conversations.map((c) =>
                        c.id === res.conversation_id ? { ...c, name: res.conversation_name, last_message_at: res.assistant_message.created_at } : c
                    );
                }
            } catch (err) {
                if (epoch !== requestEpoch) {
                    return;
                }
                state.messages = state.messages.filter((m) => m.id !== optimisticUser.id);
                state.lastFailedText = text;
                if (!state.draftText) {
                    state.draftText = text;
                }
                state.inlineError = saveError(err, { verb: "gửi câu hỏi cho trợ lý" });
            } finally {
                if (epoch === requestEpoch) {
                    state.sending = false;
                }
            }
        }

        async function retryLast() {
            if (state.lastFailedText && !state.sending) {
                await sendMessage(state.lastFailedText);
            }
        }

        async function startNewConversation() {
            if (state.sending) {
                return;
            }
            const epoch = ++requestEpoch;
            state.loading = true;
            state.inlineError = null;
            try {
                const res = await orm.call("tp.ai.assistant", "tp_reset_conversation", [state.surface]);
                if (epoch !== requestEpoch) {
                    return;
                }
                state.conversationId = res.conversation_id;
                state.messages = [];
                state.conversations = [
                    { id: res.conversation_id, name: "Cuộc trò chuyện mới", surface: state.surface, last_message_at: "" },
                    ...state.conversations,
                ];
            } catch (err) {
                if (epoch === requestEpoch) {
                    state.inlineError = saveError(err, { verb: "tạo cuộc trò chuyện mới" });
                }
            } finally {
                if (epoch === requestEpoch) {
                    state.loading = false;
                }
            }
        }

        async function selectConversation(convId) {
            const targetId = Number(convId);
            if (!targetId || state.sending) {
                return;
            }
            const epoch = ++requestEpoch;
            state.loading = true;
            state.inlineError = null;
            try {
                const res = await orm.call("tp.ai.assistant", "tp_get_conversation", [targetId]);
                if (epoch !== requestEpoch) {
                    return;
                }
                state.conversationId = res.id;
                state.messages = res.messages || [];
            } catch (err) {
                if (epoch === requestEpoch) {
                    state.inlineError = saveError(err, { verb: "mở hội thoại" });
                }
            } finally {
                if (epoch === requestEpoch) {
                    state.loading = false;
                }
            }
        }

        async function deleteHistory(convId = false) {
            if (state.sending) {
                return;
            }
            const epoch = ++requestEpoch;
            state.loading = true;
            state.inlineError = null;
            state.confirmDeleteId = null;
            try {
                await orm.call("tp.ai.assistant", "tp_delete_history", [convId || false]);
                if (epoch !== requestEpoch) {
                    return;
                }
                if (!convId || convId === state.conversationId) {
                    state.conversationId = false;
                    state.messages = [];
                }
                await loadBootstrap(true);
            } catch (err) {
                if (epoch === requestEpoch) {
                    state.inlineError = saveError(err, { verb: "xóa lịch sử hội thoại" });
                }
            } finally {
                if (epoch === requestEpoch) {
                    state.loading = false;
                }
            }
        }

        async function openCitation(cit) {
            if (!cit?.action_xmlid) {
                return;
            }
            try {
                const act = await orm.call("tp.ai.assistant", "tp_open_citation", [
                    cit.action_xmlid,
                    cit.res_model || false,
                    cit.res_id || false,
                    cit.params || false,
                ]);
                await action.doAction(act);
            } catch (err) {
                state.inlineError = saveError(err, { verb: "mở hồ sơ trích dẫn" });
            }
        }

        function openCorrectionPreview(draftCard) {
            if (!draftCard) {
                return;
            }
            dialog.add(CorrectionFormDialog, {
                workDate: draftCard.work_date || "",
                requestedIn: draftCard.requested_in || "",
                requestedOut: draftCard.requested_out || "",
                initialReason: draftCard.reason || "",
                onSaved: () => {
                    env.bus.trigger("TP_ATTENDANCE:REFRESH");
                },
            });
        }

        function openAdminConfigModal() {
            if (!state.bootstrap?.capabilities?.can_technical_config) {
                return;
            }
            state.adminModalOpen = true;
        }

        function closeAdminConfigModal() {
            state.adminModalOpen = false;
        }

        // Cancel stale pending turn when navigating/closing or company switches
        env.bus.addEventListener("ACTION_MANAGER:UI-UPDATED", () => {
            if (state.sending) {
                requestEpoch++;
                state.sending = false;
            }
            const curCompId = env.services?.company?.currentCompany?.id;
            if (state.bootstrap && curCompId && state.bootstrap.company_id !== curCompId) {
                resetSessionCache();
            }
        });
        env.bus.addEventListener("TP_AI:TOGGLE", (ev) => toggleDrawer(ev.detail || {}));
        env.bus.addEventListener("TP_AI:OPEN", (ev) => openDrawer(ev.detail || {}));
        env.bus.addEventListener("TP_AI:CONTEXT", (ev) => setPageContext(ev.detail || {}));

        return {
            state,
            loadBootstrap,
            setPageContext,
            openDrawer,
            closeDrawer,
            toggleDrawer,
            toggleExpand,
            sendMessage,
            retryLast,
            startNewConversation,
            selectConversation,
            deleteHistory,
            openCitation,
            openCorrectionPreview,
            openAdminConfigModal,
            closeAdminConfigModal,
            resetSessionCache,
        };
    },
};

registry.category("services").add("tp_ai_assistant", tpAiAssistantService);
