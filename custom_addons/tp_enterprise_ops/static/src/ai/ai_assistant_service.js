/** @odoo-module */
import { proxy } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { session } from "@web/session";
import { saveError } from "@tp_web_home/validation/validation";
import { CorrectionFormDialog } from "@tp_hr_attendance/mine";
import { parseStoredPosition } from "./ai_launcher_geometry";

// AI-FLOATING-001: only the launcher position (never tokens or conversation) is persisted.
function launcherStorageKey() {
    return `tp_ai_launcher.v1.${session?.db || "db"}.${user?.userId || 0}`;
}

function readLauncherPosition() {
    try {
        return parseStoredPosition(browser.localStorage?.getItem(launcherStorageKey()));
    } catch {
        return { docked: true, x: null, y: null };
    }
}

function writeLauncherPosition(pos) {
    try {
        browser.localStorage?.setItem(
            launcherStorageKey(),
            JSON.stringify(pos.docked ? { docked: true } : { docked: false, x: pos.x, y: pos.y })
        );
    } catch {
        // Storage unavailable (private mode / quota): keep the in-memory state only.
    }
}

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

        const stored = readLauncherPosition();
        const state = proxy({
            // Floating widget state machine: collapsed | dragging | returning | open.
            phase: "collapsed",
            open: false,
            // Single source of truth for the launcher position (docked = default bottom-right).
            launcher: { docked: stored.docked, x: stored.x, y: stored.y },
            launcherAttached: 0,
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

        let bootstrapPromise = null;

        function loadBootstrap(force = false, opts = {}) {
            if (state.bootstrap && !force) {
                return Promise.resolve();
            }
            if (bootstrapPromise && !force) {
                return bootstrapPromise; // never fire the same bootstrap twice
            }
            bootstrapPromise = doLoadBootstrap(Boolean(opts.silent)).finally(() => {
                bootstrapPromise = null;
            });
            return bootstrapPromise;
        }

        function applyBootstrapPatch(patch) {
            if (!patch || !state.bootstrap) {
                return;
            }
            state.bootstrap = { ...state.bootstrap, ...patch };
        }

        async function doLoadBootstrap(silent = false) {
            const epoch = ++requestEpoch;
            if (!silent) {
                state.loading = true;
            }
            state.inlineError = null;
            try {
                const data = await orm.call("tp.ai.assistant", "tp_bootstrap", [state.surface, state.pageContext]);
                if (epoch !== requestEpoch) {
                    return;
                }
                const prev = state.bootstrap;
                const roleOrContextChanged = Boolean(
                    prev
                    && (prev.user_id !== data.user_id || prev.company_id !== data.company_id || prev.perm_signature !== data.perm_signature)
                );
                state.bootstrap = data;
                if (roleOrContextChanged || !silent || !state.messages.length) {
                    state.conversationId = data.active_conversation_id || false;
                    state.conversations = data.conversations || [];
                    state.messages = data.messages || [];
                    if (roleOrContextChanged) {
                        state.lastFailedText = "";
                    }
                } else {
                    state.conversations = data.conversations || state.conversations;
                }
            } catch (err) {
                if (epoch === requestEpoch && !silent) {
                    state.inlineError = saveError(err, { verb: "tải trợ lý AI" });
                }
            } finally {
                if (epoch === requestEpoch && !silent) {
                    state.loading = false;
                }
            }
        }

        function setPageContext(ctx = {}) {
            const nextSurface = ctx.surface || state.surface || "hr";
            state.surface = nextSurface;
            state.pageContext = Object.assign({}, ctx);
        }

        function setPhase(phase) {
            state.phase = phase;
            state.open = phase === "open";
        }

        function setLauncher(pos) {
            state.launcher = pos.docked
                ? { docked: true, x: null, y: null }
                : { docked: false, x: Math.round(pos.x), y: Math.round(pos.y) };
            writeLauncherPosition(state.launcher);
        }

        /**
         * Every entry point (floating icon, HR/Chấm công buttons, bus events) opens through here:
         * the icon first returns to the default dock, then the popup opens right above it.
         */
        async function openDrawer(opts = {}) {
            if (opts.surface || opts.pageContext) {
                setPageContext({ surface: opts.surface || state.surface, ...(opts.pageContext || {}) });
            }
            const curCompId = env.services?.company?.currentCompany?.id;
            if (state.bootstrap && curCompId && state.bootstrap.company_id !== curCompId) {
                resetSessionCache();
            }
            if (opts.prefillPrompt) {
                state.draftText = opts.prefillPrompt;
            }
            if (state.phase === "open" || state.phase === "returning") {
                return loadBootstrap(Boolean(state.bootstrap), { silent: Boolean(state.bootstrap) });
            }
            if (state.phase === "dragging") {
                return; // the pointer still holds the icon; the next click opens it
            }
            if (!state.launcher.docked && state.launcherAttached > 0) {
                setLauncher({ docked: true });
                setPhase("returning"); // the launcher animates to the dock, then calls finishReturn()
            } else {
                if (!state.launcher.docked) {
                    setLauncher({ docked: true });
                }
                setPhase("open");
            }
            return loadBootstrap(Boolean(state.bootstrap), { silent: Boolean(state.bootstrap) });
        }

        function finishReturn() {
            if (state.phase === "returning") {
                setPhase("open");
            }
        }

        function closeDrawer() {
            if (state.phase === "open" || state.phase === "returning") {
                setPhase("collapsed");
            }
            state.confirmDeleteId = null;
        }

        /** Drag really started (threshold passed): fold the popup, keep conversation and draft. */
        function beginDrag() {
            if (state.phase === "returning") {
                return false;
            }
            state.confirmDeleteId = null;
            setPhase("dragging");
            return true;
        }

        /** Drop: the icon stays exactly where the user put it; the chat never opens by itself. */
        function endDrag(pos) {
            if (pos && Number.isFinite(pos.x) && Number.isFinite(pos.y)) {
                setLauncher({ docked: false, x: pos.x, y: pos.y });
            }
            setPhase("collapsed");
        }

        function attachLauncher() {
            state.launcherAttached += 1;
            return () => {
                state.launcherAttached = Math.max(0, state.launcherAttached - 1);
                if (!state.launcherAttached && state.phase === "returning") {
                    setPhase("open");
                }
            };
        }

        async function toggleDrawer(opts = {}) {
            if (state.phase === "returning") {
                return;
            }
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
                const prevSig = state.bootstrap?.perm_signature;
                const roleChanged = Boolean(prevSig && res.perm_signature && prevSig !== res.perm_signature);
                if (res.bootstrap_patch) {
                    applyBootstrapPatch(res.bootstrap_patch);
                }
                state.conversationId = res.conversation_id;
                const filtered = roleChanged
                    ? []
                    : state.messages.filter((m) => m.id !== optimisticUser.id);
                state.messages = [...filtered, res.user_message, res.assistant_message];
                if (res.assistant_message?.retry_allowed) {
                    state.lastFailedText = text;
                }
                if (roleChanged && res.conversation_id) {
                    // Replace any client-cached prior turns immediately with backend-redacted history.
                    orm.call("tp.ai.assistant", "tp_get_conversation", [res.conversation_id])
                        .then((convData) => {
                            if (epoch === requestEpoch && state.conversationId === res.conversation_id) {
                                state.messages = convData.messages || state.messages;
                            }
                        })
                        .catch(() => {});
                }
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
            if (state.sending || state.loading) {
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
                if (res.perm_signature && state.bootstrap?.perm_signature && res.perm_signature !== state.bootstrap.perm_signature) {
                    loadBootstrap(true, { silent: true });
                }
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

        // The widget is global: a pending answer survives page navigation and lands in the same
        // conversation. Only a company switch resets the cached session.
        env.bus.addEventListener("ACTION_MANAGER:UI-UPDATED", () => {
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
            finishReturn,
            beginDrag,
            endDrag,
            attachLauncher,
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
