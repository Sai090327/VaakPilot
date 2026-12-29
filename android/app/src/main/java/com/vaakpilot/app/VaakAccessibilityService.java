package com.vaakpilot.app;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.GestureDescription;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.graphics.Bitmap;
import android.graphics.Path;
import android.graphics.Rect;
import android.hardware.HardwareBuffer;
import android.os.Build;
import android.os.Bundle;
import android.util.Base64;
import android.util.DisplayMetrics;
import android.view.Display;
import android.view.WindowManager;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;

import java.io.ByteArrayOutputStream;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;

public class VaakAccessibilityService extends AccessibilityService {
    private static volatile VaakAccessibilityService instance;
    private final ExecutorService shotExec = Executors.newSingleThreadExecutor();

    public static VaakAccessibilityService getInstance() {
        return instance;
    }

    public static boolean isConnected() {
        return instance != null;
    }

    @Override
    protected void onServiceConnected() {
        super.onServiceConnected();
        instance = this;
    }

    @Override
    public void onAccessibilityEvent(AccessibilityEvent event) {
        // On-demand capture & tree reads avoid background CPU overhead.
    }

    @Override
    public void onInterrupt() {}

    @Override
    public void onDestroy() {
        if (instance == this) instance = null;
        shotExec.shutdownNow();
        super.onDestroy();
    }

    public static final class ScreenFrame {
        public final String base64Jpeg;
        public final int imgW;
        public final int imgH;
        public final int screenW;
        public final int screenH;
        public final String uiHints;

        ScreenFrame(String b64, int imgW, int imgH, int screenW, int screenH, String uiHints) {
            this.base64Jpeg = b64;
            this.imgW = imgW;
            this.imgH = imgH;
            this.screenW = screenW;
            this.screenH = screenH;
            this.uiHints = uiHints;
        }

        public float toScreenX(float modelX) {
            return Math.max(0f, Math.min(screenW - 1, modelX * screenW / Math.max(1f, imgW)));
        }

        public float toScreenY(float modelY) {
            return Math.max(0f, Math.min(screenH - 1, modelY * screenH / Math.max(1f, imgH)));
        }
    }

    public int[] getRealScreenSize() {
        WindowManager wm = (WindowManager) getSystemService(WINDOW_SERVICE);
        DisplayMetrics dm = new DisplayMetrics();
        wm.getDefaultDisplay().getRealMetrics(dm);
        return new int[]{dm.widthPixels, dm.heightPixels};
    }

    public ScreenFrame captureScreen(int maxDim) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R) {
            return null;
        }
        AtomicReference<Bitmap> ref = new AtomicReference<>();
        CountDownLatch latch = new CountDownLatch(1);
        takeScreenshot(Display.DEFAULT_DISPLAY, shotExec, new TakeScreenshotCallback() {
            @Override
            public void onSuccess(ScreenshotResult result) {
                HardwareBuffer hb = null;
                Bitmap hwBmp = null;
                try {
                    hb = result.getHardwareBuffer();
                    hwBmp = Bitmap.wrapHardwareBuffer(hb, result.getColorSpace());
                    if (hwBmp != null) {
                        ref.set(hwBmp.copy(Bitmap.Config.ARGB_8888, false));
                    }
                } catch (Throwable ignored) {
                } finally {
                    if (hwBmp != null) hwBmp.recycle();
                    if (hb != null) hb.close();
                    latch.countDown();
                }
            }

            @Override
            public void onFailure(int errorCode) {
                latch.countDown();
            }
        });
        try {
            latch.await(4500, TimeUnit.MILLISECONDS);
        } catch (InterruptedException e) {
            return null;
        }
        Bitmap full = ref.get();
        if (full == null) return null;

        int screenW = full.getWidth();
        int screenH = full.getHeight();
        float scale = Math.min(1f, (float) maxDim / Math.max(screenW, screenH));
        int imgW = Math.max(1, Math.round(screenW * scale));
        int imgH = Math.max(1, Math.round(screenH * scale));
        Bitmap scaled = (scale < 0.99f)
                ? Bitmap.createScaledBitmap(full, imgW, imgH, true)
                : full;
        ByteArrayOutputStream bos = new ByteArrayOutputStream();
        scaled.compress(Bitmap.CompressFormat.JPEG, 72, bos);
        if (scaled != full) scaled.recycle();
        full.recycle();

        String b64 = Base64.encodeToString(bos.toByteArray(), Base64.NO_WRAP);
        String hints = dumpVisibleContext(screenW, screenH, imgW, imgH);
        return new ScreenFrame(b64, imgW, imgH, screenW, screenH, hints);
    }

    private String dumpVisibleContext(int screenW, int screenH, int imgW, int imgH) {
        AccessibilityNodeInfo root = getRootInActiveWindow();
        if (root == null) return "";
        List<String> items = new ArrayList<>();
        String pkg = root.getPackageName() != null ? root.getPackageName().toString() : "";
        if (!pkg.isEmpty()) items.add("active_app=" + pkg);
        collectNodes(root, screenW, screenH, imgW, imgH, items, 0);
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < items.size(); i++) {
            if (i > 0) sb.append('\n');
            sb.append(items.get(i));
        }
        return sb.toString();
    }

    private void collectNodes(AccessibilityNodeInfo node, int sw, int sh, int iw, int ih, List<String> out, int depth) {
        if (node == null || depth > 14 || out.size() >= 40) return;
        CharSequence txt = node.getText();
        CharSequence desc = node.getContentDescription();
        String label = (txt != null && txt.length() > 0) ? txt.toString()
                : (desc != null && desc.length() > 0 ? desc.toString() : "");
        label = label.replace('\n', ' ').trim();
        if (label.length() > 40) label = label.substring(0, 40);

        boolean interesting = node.isClickable() || node.isEditable() || node.isScrollable();
        if (interesting && (!label.isEmpty() || node.isEditable())) {
            Rect r = new Rect();
            node.getBoundsInScreen(r);
            if (r.width() > 6 && r.height() > 6 && r.centerX() >= 0 && r.centerY() >= 0 && r.centerX() <= sw && r.centerY() <= sh) {
                int mx = Math.round(r.centerX() * (float) iw / sw);
                int my = Math.round(r.centerY() * (float) ih / sh);
                String tag = node.isEditable() ? "INPUT" : (node.isClickable() ? "BTN" : "SCROLL");
                out.add(tag + " \"" + (label.isEmpty() ? "field" : label) + "\" @(" + mx + "," + my + ")");
            }
        }
        int count = node.getChildCount();
        for (int i = 0; i < count && out.size() < 40; i++) {
            collectNodes(node.getChild(i), sw, sh, iw, ih, out, depth + 1);
        }
    }

    public boolean tap(float x, float y) {
        Path p = new Path();
        p.moveTo(x, y);
        return dispatchPath(p, 0, 65);
    }

    public boolean doubleTap(float x, float y) {
        boolean first = tap(x, y);
        try { Thread.sleep(110); } catch (InterruptedException ignored) {}
        return tap(x, y) && first;
    }

    public boolean longPress(float x, float y) {
        Path p = new Path();
        p.moveTo(x, y);
        return dispatchPath(p, 0, 600);
    }

    public boolean drag(float x1, float y1, float x2, float y2, long durationMs) {
        Path p = new Path();
        p.moveTo(x1, y1);
        float midX = (x1 + x2) / 2f;
        float midY = (y1 + y2) / 2f;
        p.quadTo(midX, midY, x2, y2);
        return dispatchPath(p, 0, Math.max(220, Math.min(1200, durationMs)));
    }

    public boolean scroll(String direction) {
        int[] sz = getRealScreenSize();
        float cx = sz[0] * 0.5f;
        float cy = sz[1] * 0.52f;
        String d = direction == null ? "down" : direction.toLowerCase(Locale.ROOT);
        switch (d) {
            case "up":
                return drag(cx, sz[1] * 0.28f, cx, sz[1] * 0.78f, 340);
            case "left":
                return drag(sz[0] * 0.20f, cy, sz[0] * 0.85f, cy, 320);
            case "right":
                return drag(sz[0] * 0.85f, cy, sz[0] * 0.20f, cy, 320);
            default: // down (finger moves up)
                return drag(cx, sz[1] * 0.78f, cx, sz[1] * 0.26f, 340);
        }
    }

    private boolean dispatchPath(Path path, long startMs, long durationMs) {
        GestureDescription.StrokeDescription stroke = new GestureDescription.StrokeDescription(path, startMs, durationMs);
        GestureDescription gd = new GestureDescription.Builder().addStroke(stroke).build();
        CountDownLatch latch = new CountDownLatch(1);
        final boolean[] ok = {false};
        boolean dispatched = dispatchGesture(gd, new GestureResultCallback() {
            @Override
            public void onCompleted(GestureDescription gestureDescription) {
                ok[0] = true;
                latch.countDown();
            }

            @Override
            public void onCancelled(GestureDescription gestureDescription) {
                latch.countDown();
            }
        }, null);
        if (!dispatched) return false;
        try { latch.await(durationMs + 1500, TimeUnit.MILLISECONDS); } catch (InterruptedException ignored) {}
        return ok[0];
    }

    public boolean typeText(String text) {
        if (text == null) return false;
        AccessibilityNodeInfo target = findEditableNode();
        if (target != null) {
            Bundle args = new Bundle();
            args.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, text);
            if (target.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args)) {
                return true;
            }
            ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
            if (cm != null) {
                cm.setPrimaryClip(ClipData.newPlainText("vaakpilot", text));
                target.performAction(AccessibilityNodeInfo.ACTION_FOCUS);
                return target.performAction(AccessibilityNodeInfo.ACTION_PASTE);
            }
        }
        return false;
    }

    public boolean pressEnter() {
        AccessibilityNodeInfo target = findEditableNode();
        if (target != null && Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            if (target.performAction(AccessibilityNodeInfo.AccessibilityAction.ACTION_IME_ENTER.getId())) {
                return true;
            }
        }
        return false;
    }

    private AccessibilityNodeInfo findEditableNode() {
        AccessibilityNodeInfo focused = findFocus(AccessibilityNodeInfo.FOCUS_INPUT);
        if (focused != null && focused.isEditable()) return focused;
        return findFirstEditable(getRootInActiveWindow(), 0);
    }

    private AccessibilityNodeInfo findFirstEditable(AccessibilityNodeInfo node, int depth) {
        if (node == null || depth > 14) return null;
        if (node.isEditable() && node.isVisibleToUser()) return node;
        for (int i = 0; i < node.getChildCount(); i++) {
            AccessibilityNodeInfo hit = findFirstEditable(node.getChild(i), depth + 1);
            if (hit != null) return hit;
        }
        return null;
    }

    public boolean doGlobal(String action) {
        if ("back".equals(action)) return performGlobalAction(GLOBAL_ACTION_BACK);
        if ("home".equals(action)) return performGlobalAction(GLOBAL_ACTION_HOME);
        if ("recents".equals(action)) return performGlobalAction(GLOBAL_ACTION_RECENTS);
        if ("notifications".equals(action)) return performGlobalAction(GLOBAL_ACTION_NOTIFICATIONS);
        return false;
    }

    public String openApp(String query) {
        if (query == null || query.trim().isEmpty()) return null;
        String q = query.trim().toLowerCase(Locale.ROOT);
        PackageManager pm = getPackageManager();
        Intent main = new Intent(Intent.ACTION_MAIN);
        main.addCategory(Intent.CATEGORY_LAUNCHER);
        List<ResolveInfo> apps = pm.queryIntentActivities(main, 0);

        ResolveInfo best = null;
        int bestScore = 0;
        String bestLabel = "";
        for (ResolveInfo ri : apps) {
            String pkg = ri.activityInfo.packageName;
            if (pkg.equals(getPackageName())) continue;
            String label = ri.loadLabel(pm).toString();
            String ll = label.toLowerCase(Locale.ROOT);
            String pl = pkg.toLowerCase(Locale.ROOT);
            int score = 0;
            if (ll.equals(q) || pl.equals(q)) score = 100;
            else if (ll.startsWith(q)) score = 80;
            else if (ll.contains(q) || pl.contains(q)) score = 60;
            else if (q.contains(ll) && ll.length() >= 3) score = 50;
            if (score > bestScore) {
                bestScore = score;
                best = ri;
                bestLabel = label;
            }
        }
        if (best == null) return null;
        Intent launch = pm.getLaunchIntentForPackage(best.activityInfo.packageName);
        if (launch == null) return null;
        launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        startActivity(launch);
        return bestLabel;
    }
}
