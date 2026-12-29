package com.vaakpilot.app;

import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.atomic.AtomicBoolean;

public final class AgentRunner {
    public interface Listener {
        void onStatus(String text);
        void onLog(String line);
        void onHideOverlay(boolean hide);
        void onShowReticle(float x1, float y1, float x2, float y2, boolean isDrag, String label);
        void onHideReticle();
        boolean onConfirmRisk(String summary, double score);
        void onSpeak(String text);
        void onFinished(String summary);
    }

    private final Prefs prefs;
    private final Listener listener;
    private final AtomicBoolean stopped = new AtomicBoolean(false);
    private volatile CountDownLatch activeConfirm;

    public AgentRunner(Prefs prefs, Listener listener) {
        this.prefs = prefs;
        this.listener = listener;
    }

    public void stop() {
        stopped.set(true);
        CountDownLatch c = activeConfirm;
        if (c != null) c.countDown();
    }

    public boolean isStopped() {
        return stopped.get();
    }

    public static int estimateStepBudget(String goal) {
        String g = goal == null ? "" : goal.toLowerCase(Locale.ROOT);
        int steps = 8;
        if (g.length() > 60) steps += 4;
        if (g.contains(" and ") || g.contains(" then ") || g.contains(",")) steps += 6;
        if (g.contains("send") || g.contains("search") || g.contains("play") || g.contains("message") || g.contains("install")) steps += 6;
        if (g.contains("settings") || g.contains("turn on") || g.contains("turn off") || g.contains("scroll")) steps += 4;
        return Math.max(8, Math.min(35, steps));
    }

    public void run(String goal) {
        stopped.set(false);
        VaakAccessibilityService acc = VaakAccessibilityService.getInstance();
        if (acc == null) {
            String msg = "Enable VaakPilot Screen Control in Accessibility settings first.";
            listener.onStatus(msg);
            listener.onLog("ERR: " + msg);
            listener.onSpeak(msg);
            listener.onFinished(msg);
            return;
        }

        int maxSteps = estimateStepBudget(goal);
        boolean live = prefs.liveMode();
        List<String> history = new ArrayList<>();
        String lastSummary = "Stopped.";
        String lastSig = "";
        int repeats = 0;

        listener.onLog("GOAL (" + (live ? "LIVE" : "DRY") + ", max " + maxSteps + "): " + goal);

        for (int step = 1; step <= maxSteps && !stopped.get(); step++) {
            listener.onStatus("Step " + step + "/" + maxSteps + " — capturing screen...");
            listener.onHideReticle();
            listener.onHideOverlay(true);
            sleepQuiet(190);

            VaakAccessibilityService.ScreenFrame frame = acc.captureScreen(1080);
            listener.onHideOverlay(false);

            if (stopped.get()) break;
            if (frame == null) {
                lastSummary = "Screen capture needs Android 11+ and Accessibility enabled.";
                listener.onLog("ERR: " + lastSummary);
                break;
            }

            listener.onStatus("Step " + step + "/" + maxSteps + " — thinking (" + prefs.model() + ")...");
            String sysPrompt = buildSystemPrompt(frame.imgW, frame.imgH, prefs.lang());
            StringBuilder hist = new StringBuilder();
            int from = Math.max(0, history.size() - 8);
            for (int i = from; i < history.size(); i++) {
                hist.append(history.get(i)).append('\n');
            }
            String userText = "Goal: " + goal
                    + "\nStep: " + step + " of " + maxSteps
                    + "\nImage size: " + frame.imgW + "x" + frame.imgH + " pixels."
                    + "\nPrevious steps:\n" + (hist.length() == 0 ? "(none yet)" : hist.toString())
                    + "\nVisible UI elements:\n" + (frame.uiHints.isEmpty() ? "(none read)" : frame.uiHints);

            JSONObject plan;
            try {
                plan = AiClient.planStep(prefs, sysPrompt, userText, frame.base64Jpeg);
            } catch (Exception e) {
                lastSummary = "Planner error: " + e.getMessage();
                listener.onLog("ERR: " + lastSummary);
                break;
            }
            if (stopped.get()) break;

            String action = plan.optString("action", "done").toLowerCase(Locale.ROOT);
            String target = plan.optString("target", action);
            String reason = plan.optString("reason", "").trim();
            String textVal = plan.optString("text", "");
            int mx = plan.optInt("x", -1);
            int my = plan.optInt("y", -1);
            int mx2 = plan.optInt("x2", -1);
            int my2 = plan.optInt("y2", -1);

            if ("done".equals(action)) {
                lastSummary = reason.isEmpty() ? "Done." : reason;
                listener.onLog("DONE: " + lastSummary);
                listener.onSpeak(lastSummary);
                break;
            }
            if ("ask_user".equals(action)) {
                lastSummary = reason.isEmpty() ? target : reason;
                listener.onLog("ASK: " + lastSummary);
                listener.onSpeak(lastSummary);
                break;
            }

            String sig = action + ":" + mx + ":" + my + ":" + textVal;
            if (sig.equals(lastSig)) repeats++;
            else { repeats = 0; lastSig = sig; }
            if (repeats >= 2 && ("tap".equals(action) || "open_app".equals(action))) {
                listener.onLog("WARN: repeated action detected, nudging planner");
                history.add("Step " + step + ": WARNING repeating " + action + " on " + target + " had no effect; try another control or scroll.");
                continue;
            }

            // Risk check via Sarvam clef (or heuristic fallback)
            double risk = 0.0;
            try {
                JSONObject riskState = new JSONObject()
                        .put("goal", goal)
                        .put("action", action)
                        .put("target", target)
                        .put("text", textVal)
                        .put("reason", reason);
                risk = AiClient.scoreRisk(prefs, riskState);
            } catch (Exception ignored) {}

            if (risk >= 0.55 && live) {
                String warn = action + " -> " + target + (textVal.isEmpty() ? "" : " (\"" + textVal + "\")");
                listener.onLog(String.format(Locale.US, "CLEF HOLD (%.2f): %s", risk, warn));
                boolean approved = listener.onConfirmRisk(warn, risk);
                if (!approved || stopped.get()) {
                    lastSummary = "Cancelled risky action.";
                    listener.onLog("CANCELLED by user.");
                    listener.onSpeak("Cancelled.");
                    break;
                }
            }

            float sx = frame.toScreenX(mx);
            float sy = frame.toScreenY(my);
            float sx2 = frame.toScreenX(mx2);
            float sy2 = frame.toScreenY(my2);

            if (mx >= 0 && my >= 0 && ("tap".equals(action) || "double_tap".equals(action) || "long_press".equals(action) || "drag".equals(action))) {
                boolean isDrag = "drag".equals(action) && mx2 >= 0 && my2 >= 0;
                listener.onShowReticle(sx, sy, isDrag ? sx2 : sx, isDrag ? sy2 : sy, isDrag, target);
                sleepQuiet(220);
            }

            listener.onLog(String.format(Locale.US, "S%d [%s] %s (%d,%d) clef=%.2f %s",
                    step, action, target, mx, my, risk, reason));
            listener.onStatus("Step " + step + ": " + (reason.isEmpty() ? action + " " + target : reason));

            if (!live) {
                sleepQuiet(900);
                listener.onHideReticle();
                history.add("Step " + step + " (DRY): would " + action + " on " + target);
                if (step >= 3) {
                    lastSummary = "Dry run preview complete (" + step + " steps). Switch to LIVE to tap.";
                    break;
                }
                continue;
            }

            // Hide overlay briefly during touch injection so it never blocks target coordinates
            listener.onHideOverlay(true);
            sleepQuiet(90);

            boolean ok = false;
            switch (action) {
                case "tap":
                    ok = mx >= 0 && my >= 0 && acc.tap(sx, sy);
                    break;
                case "double_tap":
                    ok = mx >= 0 && my >= 0 && acc.doubleTap(sx, sy);
                    break;
                case "long_press":
                    ok = mx >= 0 && my >= 0 && acc.longPress(sx, sy);
                    break;
                case "drag":
                    ok = mx >= 0 && my >= 0 && mx2 >= 0 && my2 >= 0 && acc.drag(sx, sy, sx2, sy2, 460);
                    break;
                case "scroll":
                    ok = acc.scroll(plan.optString("direction", textVal.isEmpty() ? "down" : textVal));
                    break;
                case "type":
                    if (mx >= 0 && my >= 0) {
                        acc.tap(sx, sy);
                        sleepQuiet(260);
                    }
                    ok = acc.typeText(textVal);
                    if (ok && plan.optBoolean("press_enter", false)) {
                        sleepQuiet(150);
                        acc.pressEnter();
                    }
                    break;
                case "enter":
                    ok = acc.pressEnter();
                    break;
                case "back":
                case "home":
                case "recents":
                case "notifications":
                    ok = acc.doGlobal(action);
                    break;
                case "open_app":
                    String opened = acc.openApp(textVal.isEmpty() ? target : textVal);
                    ok = opened != null;
                    if (ok) {
                        history.add("Step " + step + ": opened app " + opened);
                        sleepQuiet(1200);
                    }
                    break;
                case "wait":
                    sleepQuiet(1100);
                    ok = true;
                    break;
                default:
                    ok = false;
            }

            listener.onHideReticle();
            listener.onHideOverlay(false);

            if (!"open_app".equals(action)) {
                history.add("Step " + step + ": " + action + " '" + target + "' "
                        + (textVal.isEmpty() ? "" : "text=\"" + textVal + "\" ")
                        + (ok ? "OK" : "FAILED"));
            }
            sleepQuiet("scroll".equals(action) ? 550 : 650);
            lastSummary = reason.isEmpty() ? "Step " + step + " finished." : reason;
        }

        listener.onHideReticle();
        listener.onHideOverlay(false);
        if (stopped.get()) lastSummary = "Stopped.";
        listener.onStatus(lastSummary);
        listener.onFinished(lastSummary);
    }

    private String buildSystemPrompt(int w, int h, String lang) {
        return "You are VaakPilot, a high-precision Android phone agent controlling a real touchscreen.\n"
                + "Current screenshot dimensions: " + w + "x" + h + " pixels. Use pixel coordinates inside [0.." + (w - 1) + "] x [0.." + (h - 1) + "].\n"
                + "Output ONE JSON object ONLY with keys:\n"
                + "  action: tap | double_tap | long_press | type | enter | scroll | drag | open_app | back | home | recents | notifications | wait | ask_user | done\n"
                + "  target: short name of element\n"
                + "  x, y: integer pixel coordinates inside image (when tapping/typing/long_press/drag start)\n"
                + "  x2, y2: drag end pixel coordinates (only for drag)\n"
                + "  text: text to type, app name for open_app, or direction for scroll (up/down/left/right)\n"
                + "  direction: up | down | left | right (for scroll)\n"
                + "  press_enter: boolean (optional, for type)\n"
                + "  reason: 1 short sentence describing this step or final result. " + Prefs.langHint(lang) + "\n"
                + "Rules:\n"
                + "- Prefer open_app (e.g. text='YouTube', 'WhatsApp', 'Chrome', 'Settings') instead of hunting home icons.\n"
                + "- Never claim 'done' until the requested result is visibly confirmed on screen.\n"
                + "- Use Visible UI elements coordinates to verify pixel accuracy.\n"
                + "- If a sensitive/destructive screen appears (payments, delete, uninstall, send money), still emit the intended action honestly so VaakPilot's clef safety gate can ask the user.\n"
                + "- If asked for info visible on screen, answer it directly in 'reason' with action='done'.";
    }

    private static void sleepQuiet(long ms) {
        try { Thread.sleep(ms); } catch (InterruptedException ignored) {}
    }
}
