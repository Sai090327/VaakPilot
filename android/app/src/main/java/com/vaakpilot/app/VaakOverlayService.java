package com.vaakpilot.app;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.PixelFormat;
import android.graphics.drawable.GradientDrawable;
import android.media.MediaPlayer;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.speech.tts.TextToSpeech;
import android.text.TextUtils;
import android.util.DisplayMetrics;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodManager;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.io.File;
import java.io.FileOutputStream;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * Compact mobile-first floating overlay:
 * - Collapsed state: tiny 56dp draggable edge-snapping LivingOrb bubble (minimal screen footprint).
 * - Expanded state: sleek 1-row bottom-anchored thumb sheet (Orb + Input + Go/Stop + Collapse).
 * - Secondary chips (Lang, LIVE/DRY, Setup, Stop) & clef risk confirm bar expand only on demand.
 */
public class VaakOverlayService extends Service {
    public static final String ACTION_STOP = "com.vaakpilot.app.ACTION_STOP";
    private static final String CHANNEL_ID = "vaakpilot_overlay";
    private static final int NOTIF_ID = 4201;

    private static volatile boolean running = false;
    private static final List<String> logBuffer = new ArrayList<>();
    private static volatile LogListener logListener;

    public interface LogListener {
        void onLogUpdated(String latestLine);
    }

    public static boolean isRunning() {
        return running;
    }

    public static void setLogListener(LogListener l) {
        logListener = l;
    }

    public static List<String> getLogs() {
        synchronized (logBuffer) {
            return new ArrayList<>(logBuffer);
        }
    }

    public static void clearLogs() {
        synchronized (logBuffer) {
            logBuffer.clear();
        }
    }

    public static void appendLog(String line) {
        synchronized (logBuffer) {
            logBuffer.add(line);
            if (logBuffer.size() > 80) logBuffer.remove(0);
        }
        LogListener l = logListener;
        if (l != null) l.onLogUpdated(line);
    }

    private Prefs prefs;
    private WindowManager wm;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final ExecutorService bg = Executors.newCachedThreadPool();

    private ReticleView reticleView;
    private WindowManager.LayoutParams reticleLp;

    private FrameLayout bubbleRoot;
    private WindowManager.LayoutParams bubbleLp;
    private TextView bubbleGlyph;
    private GradientDrawable bubbleBg;

    private LinearLayout sheetRoot;
    private WindowManager.LayoutParams sheetLp;
    private TextView statusText;
    private LinearLayout confirmBar;
    private TextView confirmText;
    private LinearLayout chipRow;
    private Button langChip;
    private Button modeChip;
    private EditText cmdInput;
    private Button orbBtn;
    private Button goBtn;

    private boolean expanded = false;
    private boolean chipsOpen = false;
    private boolean busy = false;
    private boolean listening = false;
    private boolean handsFree = false;
    private boolean speaking = false;
    private boolean inputFocused = false;
    private boolean micCancelledByUser = false;

    private VoiceRecorder recorder;
    private AgentRunner activeRunner;
    private TextToSpeech tts;
    private MediaPlayer mp;

    @Override
    public void onCreate() {
        super.onCreate();
        prefs = new Prefs(this);
        wm = (WindowManager) getSystemService(WINDOW_SERVICE);
        running = true;

        tts = new TextToSpeech(this, status -> {
            if (status == TextToSpeech.SUCCESS) {
                tts.setLanguage(new Locale("en", "IN"));
            }
        });

        createNotificationChannel();
        startForeground(NOTIF_ID, buildNotification("Floating orb active"));

        addReticleOverlay();
        addBubbleOverlay();
        addSheetOverlay();
        appendLog("Floating orb started (" + prefs.providerName() + " · " + prefs.model() + ")");
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent != null && ACTION_STOP.equals(intent.getAction())) {
            stopSelf();
            return START_NOT_STICKY;
        }
        return START_STICKY;
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    @Override
    public void onDestroy() {
        running = false;
        stopCurrentTask();
        stopSpeech();
        if (tts != null) {
            tts.stop();
            tts.shutdown();
        }
        safeRemove(reticleView);
        safeRemove(bubbleRoot);
        safeRemove(sheetRoot);
        bg.shutdownNow();
        appendLog("Floating orb stopped.");
        super.onDestroy();
    }

    private void safeRemove(View v) {
        if (v != null && wm != null) {
            try { wm.removeView(v); } catch (Exception ignored) {}
        }
    }

    private int dp(int v) {
        return (int) TypedValue.applyDimension(
                TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics()
        );
    }

    private GradientDrawable roundBg(String hex, int radiusDp, String strokeHex) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(Color.parseColor(hex));
        g.setCornerRadius(dp(radiusDp));
        if (strokeHex != null) g.setStroke(dp(1), Color.parseColor(strokeHex));
        return g;
    }

    private int overlayType() {
        return Build.VERSION.SDK_INT >= Build.VERSION_CODES.O
                ? WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
                : WindowManager.LayoutParams.TYPE_PHONE;
    }

    private void createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationChannel ch = new NotificationChannel(
                    CHANNEL_ID, "VaakPilot Floating Orb", NotificationManager.IMPORTANCE_LOW
            );
            NotificationManager nm = getSystemService(NotificationManager.class);
            if (nm != null) nm.createNotificationChannel(ch);
        }
    }

    private Notification buildNotification(String text) {
        Intent openIntent = new Intent(this, MainActivity.class);
        PendingIntent openPi = PendingIntent.getActivity(
                this, 1, openIntent, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT
        );
        Intent stopIntent = new Intent(this, VaakOverlayService.class).setAction(ACTION_STOP);
        PendingIntent stopPi = PendingIntent.getService(
                this, 2, stopIntent, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT
        );
        Notification.Builder nb = Build.VERSION.SDK_INT >= Build.VERSION_CODES.O
                ? new Notification.Builder(this, CHANNEL_ID)
                : new Notification.Builder(this);
        return nb.setSmallIcon(R.drawable.ic_launcher)
                .setContentTitle("VaakPilot")
                .setContentText(text)
                .setContentIntent(openPi)
                .addAction(new Notification.Action.Builder(null, "Stop", stopPi).build())
                .setOngoing(true)
                .build();
    }

    private void addReticleOverlay() {
        reticleView = new ReticleView(this);
        reticleView.setVisibility(View.GONE);
        reticleLp = new WindowManager.LayoutParams(
                WindowManager.LayoutParams.MATCH_PARENT,
                WindowManager.LayoutParams.MATCH_PARENT,
                overlayType(),
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE
                        | WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE
                        | WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN
                        | WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
                PixelFormat.TRANSLUCENT
        );
        wm.addView(reticleView, reticleLp);
    }

    private void addBubbleOverlay() {
        DisplayMetrics dm = getResources().getDisplayMetrics();
        int size = dp(54);

        bubbleRoot = new FrameLayout(this);
        bubbleBg = new GradientDrawable();
        bubbleBg.setShape(GradientDrawable.OVAL);
        bubbleBg.setColor(Color.parseColor("#E6FF6B2C"));
        bubbleBg.setStroke(dp(2), Color.parseColor("#FFD4BE"));
        bubbleRoot.setBackground(bubbleBg);
        bubbleRoot.setElevation(dp(8));

        bubbleGlyph = new TextView(this);
        bubbleGlyph.setText("V");
        bubbleGlyph.setTextColor(Color.WHITE);
        bubbleGlyph.setTextSize(20);
        bubbleGlyph.getPaint().setFakeBoldText(true);
        bubbleGlyph.setGravity(Gravity.CENTER);
        bubbleRoot.addView(bubbleGlyph, new FrameLayout.LayoutParams(size, size));

        bubbleLp = new WindowManager.LayoutParams(
                size, size, overlayType(),
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
                PixelFormat.TRANSLUCENT
        );
        bubbleLp.gravity = Gravity.TOP | Gravity.START;
        bubbleLp.x = dm.widthPixels - size - dp(10);
        bubbleLp.y = (int) (dm.heightPixels * 0.62f);

        bubbleRoot.setOnTouchListener(new View.OnTouchListener() {
            int initX, initY;
            float downX, downY;
            boolean moved;

            @Override
            public boolean onTouch(View v, MotionEvent e) {
                switch (e.getAction()) {
                    case MotionEvent.ACTION_DOWN:
                        initX = bubbleLp.x;
                        initY = bubbleLp.y;
                        downX = e.getRawX();
                        downY = e.getRawY();
                        moved = false;
                        return true;
                    case MotionEvent.ACTION_MOVE:
                        int dx = Math.round(e.getRawX() - downX);
                        int dy = Math.round(e.getRawY() - downY);
                        if (Math.abs(dx) > dp(6) || Math.abs(dy) > dp(6)) moved = true;
                        bubbleLp.x = Math.max(0, Math.min(dm.widthPixels - size, initX + dx));
                        bubbleLp.y = Math.max(dp(28), Math.min(dm.heightPixels - size - dp(24), initY + dy));
                        wm.updateViewLayout(bubbleRoot, bubbleLp);
                        return true;
                    case MotionEvent.ACTION_UP:
                        if (!moved) {
                            if (busy) {
                                stopCurrentTask();
                                setExpanded(true);
                                showStatus("Stopped.");
                            } else {
                                setExpanded(true);
                            }
                        } else {
                            // Snap neatly to closest screen edge so center stays unobstructed
                            int mid = bubbleLp.x + size / 2;
                            bubbleLp.x = mid < dm.widthPixels / 2 ? dp(8) : dm.widthPixels - size - dp(8);
                            wm.updateViewLayout(bubbleRoot, bubbleLp);
                        }
                        return true;
                }
                return false;
            }
        });

        wm.addView(bubbleRoot, bubbleLp);
    }

    private void addSheetOverlay() {
        sheetRoot = new LinearLayout(this);
        sheetRoot.setOrientation(LinearLayout.VERTICAL);
        sheetRoot.setPadding(dp(10), dp(8), dp(10), dp(10));
        sheetRoot.setBackground(roundBg("#EE0E1320", 22, "#32405E"));
        sheetRoot.setElevation(dp(10));
        sheetRoot.setVisibility(View.GONE);

        // 1. Optional clef risk confirm bar (shown only when risk >= 0.55)
        confirmBar = new LinearLayout(this);
        confirmBar.setOrientation(LinearLayout.VERTICAL);
        confirmBar.setPadding(dp(10), dp(8), dp(10), dp(8));
        confirmBar.setBackground(roundBg("#3B1A16", 14, "#FF6B2C"));
        confirmBar.setVisibility(View.GONE);

        confirmText = new TextView(this);
        confirmText.setTextColor(Color.parseColor("#FFE4D6"));
        confirmText.setTextSize(12);
        confirmBar.addView(confirmText);

        LinearLayout confirmBtns = new LinearLayout(this);
        confirmBtns.setOrientation(LinearLayout.HORIZONTAL);
        confirmBtns.setGravity(Gravity.END);
        confirmBtns.setPadding(0, dp(6), 0, 0);

        Button cancelBtn = makeChip("Cancel", "#2B3245", "#F4F7FC");
        Button allowBtn = makeChip("Allow", "#FF6B2C", "#FFFFFF");
        LinearLayout.LayoutParams allowLp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, dp(32));
        allowLp.setMarginStart(dp(8));
        confirmBtns.addView(cancelBtn, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, dp(32)));
        confirmBtns.addView(allowBtn, allowLp);
        confirmBar.addView(confirmBtns);
        cancelBtn.setOnClickListener(v -> resolveConfirm(false));
        allowBtn.setOnClickListener(v -> resolveConfirm(true));
        sheetRoot.addView(confirmBar, marginBottom(dp(6)));

        // 2. Slim status line (shown only when active)
        statusText = new TextView(this);
        statusText.setTextColor(Color.parseColor("#B6C3DA"));
        statusText.setTextSize(11);
        statusText.setSingleLine(true);
        statusText.setEllipsize(TextUtils.TruncateAt.END);
        statusText.setPadding(dp(6), 0, dp(6), dp(4));
        statusText.setVisibility(View.GONE);
        sheetRoot.addView(statusText);

        // 3. Expandable compact chips row (hidden until user taps ...)
        chipRow = new LinearLayout(this);
        chipRow.setOrientation(LinearLayout.HORIZONTAL);
        chipRow.setGravity(Gravity.CENTER_VERTICAL);
        chipRow.setVisibility(View.GONE);

        langChip = makeChip(prefs.lang(), "#1D263B", "#EEF2F8");
        langChip.setOnClickListener(v -> {
            String next = prefs.cycleLang();
            langChip.setText(next);
            showStatus("Language: " + next);
        });

        modeChip = makeChip(prefs.liveMode() ? "LIVE" : "DRY", prefs.liveMode() ? "#3A2218" : "#1C2E2B", prefs.liveMode() ? "#FF9C63" : "#6EE7B7");
        modeChip.setOnClickListener(v -> {
            boolean next = !prefs.liveMode();
            prefs.setLiveMode(next);
            modeChip.setText(next ? "LIVE" : "DRY");
            modeChip.setBackground(roundBg(next ? "#3A2218" : "#1C2E2B", 14, next ? "#FF6B2C" : "#34D399"));
            modeChip.setTextColor(Color.parseColor(next ? "#FF9C63" : "#6EE7B7"));
            showStatus(next ? "LIVE mode: taps real screen" : "DRY mode: reticle preview only");
        });

        Button setupChip = makeChip("Setup", "#1D263B", "#EEF2F8");
        setupChip.setOnClickListener(v -> {
            setExpanded(false);
            Intent i = new Intent(this, MainActivity.class);
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
            startActivity(i);
        });

        Button stopSvcChip = makeChip("Exit", "#311C22", "#FDA4AF");
        stopSvcChip.setOnClickListener(v -> stopSelf());

        chipRow.addView(langChip, chipLp(0));
        chipRow.addView(modeChip, chipLp(6));
        chipRow.addView(setupChip, chipLp(6));
        chipRow.addView(stopSvcChip, chipLp(6));
        sheetRoot.addView(chipRow, marginBottom(dp(6)));

        // 4. Primary compact 1-row bar (thumb-friendly)
        LinearLayout bar = new LinearLayout(this);
        bar.setOrientation(LinearLayout.HORIZONTAL);
        bar.setGravity(Gravity.CENTER_VERTICAL);

        orbBtn = new Button(this);
        orbBtn.setText("●");
        orbBtn.setTextColor(Color.WHITE);
        orbBtn.setTextSize(16);
        orbBtn.setAllCaps(false);
        orbBtn.setPadding(0, 0, 0, 0);
        orbBtn.setBackground(roundBg("#FF6B2C", 22, "#FFD4BE"));
        orbBtn.setOnClickListener(v -> onOrbTap());
        LinearLayout.LayoutParams orbLp = new LinearLayout.LayoutParams(dp(42), dp(42));
        orbLp.setMarginEnd(dp(6));
        bar.addView(orbBtn, orbLp);

        cmdInput = new EditText(this);
        cmdInput.setHint("Speak or type...");
        cmdInput.setHintTextColor(Color.parseColor("#8190AB"));
        cmdInput.setTextColor(Color.WHITE);
        cmdInput.setTextSize(13);
        cmdInput.setSingleLine(true);
        cmdInput.setImeOptions(EditorInfo.IME_ACTION_GO);
        cmdInput.setBackground(roundBg("#182032", 18, "#2C3956"));
        cmdInput.setPadding(dp(12), dp(8), dp(10), dp(8));
        cmdInput.setOnTouchListener((v, e) -> {
            if (e.getAction() == MotionEvent.ACTION_DOWN) setFocusable(true);
            return false;
        });
        cmdInput.setOnEditorActionListener((v, actionId, event) -> {
            if (actionId == EditorInfo.IME_ACTION_GO) {
                submitInput();
                return true;
            }
            return false;
        });
        bar.addView(cmdInput, new LinearLayout.LayoutParams(0, dp(40), 1f));

        goBtn = new Button(this);
        goBtn.setText("Go");
        goBtn.setTextColor(Color.parseColor("#0A0D14"));
        goBtn.setTextSize(12);
        goBtn.getPaint().setFakeBoldText(true);
        goBtn.setAllCaps(false);
        goBtn.setPadding(0, 0, 0, 0);
        goBtn.setBackground(roundBg("#F4F7FC", 18, null));
        goBtn.setOnClickListener(v -> {
            if (busy) stopCurrentTask();
            else submitInput();
        });
        LinearLayout.LayoutParams goLp = new LinearLayout.LayoutParams(dp(46), dp(38));
        goLp.setMarginStart(dp(6));
        bar.addView(goBtn, goLp);

        Button moreBtn = new Button(this);
        moreBtn.setText("⋯");
        moreBtn.setTextColor(Color.parseColor("#CBD5E1"));
        moreBtn.setTextSize(16);
        moreBtn.setPadding(0, 0, 0, 0);
        moreBtn.setBackground(roundBg("#182032", 16, "#2C3956"));
        moreBtn.setOnClickListener(v -> {
            chipsOpen = !chipsOpen;
            chipRow.setVisibility(chipsOpen ? View.VISIBLE : View.GONE);
            if (chipsOpen) {
                langChip.setText(prefs.lang());
            }
        });
        LinearLayout.LayoutParams moreLp = new LinearLayout.LayoutParams(dp(34), dp(38));
        moreLp.setMarginStart(dp(5));
        bar.addView(moreBtn, moreLp);

        Button closeBtn = new Button(this);
        closeBtn.setText("×");
        closeBtn.setTextColor(Color.parseColor("#CBD5E1"));
        closeBtn.setTextSize(16);
        closeBtn.setPadding(0, 0, 0, 0);
        closeBtn.setBackground(roundBg("#182032", 16, "#2C3956"));
        closeBtn.setOnClickListener(v -> setExpanded(false));
        LinearLayout.LayoutParams clsLp = new LinearLayout.LayoutParams(dp(32), dp(38));
        clsLp.setMarginStart(dp(4));
        bar.addView(closeBtn, clsLp);

        sheetRoot.addView(bar);

        DisplayMetrics dm = getResources().getDisplayMetrics();
        int width = Math.min(dm.widthPixels - dp(16), dp(460));
        sheetLp = new WindowManager.LayoutParams(
                width,
                WindowManager.LayoutParams.WRAP_CONTENT,
                overlayType(),
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE
                        | WindowManager.LayoutParams.FLAG_WATCH_OUTSIDE_TOUCH,
                PixelFormat.TRANSLUCENT
        );
        sheetLp.gravity = Gravity.BOTTOM | Gravity.CENTER_HORIZONTAL;
        sheetLp.y = dp(18);
        sheetLp.softInputMode = WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE;
        wm.addView(sheetRoot, sheetLp);
    }

    private LinearLayout.LayoutParams marginBottom(int px) {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        );
        lp.bottomMargin = px;
        return lp;
    }

    private LinearLayout.LayoutParams chipLp(int startDp) {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, dp(30), 1f);
        if (startDp > 0) lp.setMarginStart(dp(startDp));
        return lp;
    }

    private Button makeChip(String text, String bgHex, String fgHex) {
        Button b = new Button(this);
        b.setText(text);
        b.setTextColor(Color.parseColor(fgHex));
        b.setTextSize(11);
        b.setAllCaps(false);
        b.setPadding(dp(8), 0, dp(8), 0);
        b.setBackground(roundBg(bgHex, 14, "#31405E"));
        return b;
    }

    private void setFocusable(boolean focusable) {
        if (sheetRoot == null || inputFocused == focusable) return;
        inputFocused = focusable;
        if (focusable) {
            sheetLp.flags &= ~WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE;
            wm.updateViewLayout(sheetRoot, sheetLp);
            cmdInput.requestFocus();
            main.postDelayed(() -> {
                InputMethodManager imm = (InputMethodManager) getSystemService(INPUT_METHOD_SERVICE);
                if (imm != null) imm.showSoftInput(cmdInput, InputMethodManager.SHOW_IMPLICIT);
            }, 60);
        } else {
            InputMethodManager imm = (InputMethodManager) getSystemService(INPUT_METHOD_SERVICE);
            if (imm != null) imm.hideSoftInputFromWindow(cmdInput.getWindowToken(), 0);
            sheetLp.flags |= WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE;
            wm.updateViewLayout(sheetRoot, sheetLp);
        }
    }

    private void setExpanded(boolean exp) {
        this.expanded = exp;
        if (exp) {
            bubbleRoot.setVisibility(View.GONE);
            sheetRoot.setVisibility(View.VISIBLE);
        } else {
            setFocusable(false);
            chipsOpen = false;
            chipRow.setVisibility(View.GONE);
            sheetRoot.setVisibility(View.GONE);
            bubbleRoot.setVisibility(View.VISIBLE);
            updateBubbleAppearance();
        }
    }

    private void updateBubbleAppearance() {
        if (listening) {
            bubbleBg.setColor(Color.parseColor("#E6EF4444"));
            bubbleGlyph.setText("●");
        } else if (busy) {
            bubbleBg.setColor(Color.parseColor("#E63B82F6"));
            bubbleGlyph.setText("■");
        } else {
            bubbleBg.setColor(Color.parseColor("#E6FF6B2C"));
            bubbleGlyph.setText("V");
        }
    }

    private void showStatus(String msg) {
        main.post(() -> {
            if (msg == null || msg.isEmpty()) {
                statusText.setVisibility(View.GONE);
            } else {
                statusText.setText(msg);
                statusText.setVisibility(View.VISIBLE);
            }
        });
    }

    private void setBusyUi(boolean isBusy) {
        busy = isBusy;
        main.post(() -> {
            goBtn.setText(isBusy ? "Stop" : "Go");
            goBtn.setBackground(roundBg(isBusy ? "#EF4444" : "#F4F7FC", 18, null));
            goBtn.setTextColor(Color.parseColor(isBusy ? "#FFFFFF" : "#0A0D14"));
            updateBubbleAppearance();
        });
    }

    private void submitInput() {
        String txt = cmdInput.getText().toString().trim();
        if (txt.isEmpty()) {
            showStatus("Type a command or tap the orange orb to talk.");
            return;
        }
        cmdInput.setText("");
        setFocusable(false);
        startAgent(txt);
    }

    private void onOrbTap() {
        stopSpeech();
        if (busy) {
            handsFree = false;
            stopCurrentTask();
            showStatus("Stopped.");
            return;
        }
        if (listening && recorder != null) {
            micCancelledByUser = false;
            recorder.stopAndSubmit();
            return;
        }
        if (checkSelfPermission(android.Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            showStatus("Grant Mic permission inside VaakPilot first.");
            return;
        }
        if (prefs.sarvamKey().isEmpty()) {
            showStatus("Add Sarvam key in Setup for saaras:v4 mic — or type command.");
            return;
        }
        handsFree = prefs.alwaysListen();
        micCancelledByUser = false;
        startVoiceCapture();
    }

    private void startVoiceCapture() {
        if (listening || busy || !running) return;
        listening = true;
        main.post(() -> {
            orbBtn.setBackground(roundBg("#EF4444", 22, "#FECACA"));
            updateBubbleAppearance();
        });
        recorder = new VoiceRecorder();
        bg.execute(() -> {
            String transcript = "";
            boolean errored = false;
            try {
                byte[] wav = recorder.recordWav(prefs.silenceMs(), this::showStatus);
                if (wav != null) {
                    showStatus("Transcribing (saaras:v4)...");
                    transcript = AiClient.transcribeWav(prefs, wav, prefs.lang());
                    appendLog("VOICE: " + transcript);
                }
            } catch (Exception e) {
                errored = true;
                showStatus("Mic error: " + e.getMessage());
                appendLog("MIC ERR: " + e.getMessage());
            } finally {
                listening = false;
                recorder = null;
                main.post(() -> {
                    orbBtn.setBackground(roundBg("#FF6B2C", 22, "#FFD4BE"));
                    updateBubbleAppearance();
                });
            }
            if (errored) {
                handsFree = false;
                return;
            }
            if (micCancelledByUser) {
                micCancelledByUser = false;
                showStatus("Mic paused. Tap orb to listen again.");
                return;
            }
            if (transcript != null && !transcript.isEmpty()) {
                final String goal = transcript;
                main.post(() -> cmdInput.setText(goal));
                startAgent(goal);
            } else if (handsFree && prefs.alwaysListen() && running && !busy) {
                scheduleRearm(350);
            } else {
                showStatus("No speech heard. Tap orb to try again.");
            }
        });
    }

    private void scheduleRearm(long delayMs) {
        if (!handsFree || !prefs.alwaysListen() || !running) return;
        main.postDelayed(() -> {
            if (!handsFree || !prefs.alwaysListen() || !running || busy || listening) return;
            if (speaking) {
                scheduleRearm(450);
                return;
            }
            startVoiceCapture();
        }, delayMs);
    }

    private volatile CountDownLatch confirmLatch;
    private final AtomicBoolean confirmApproved = new AtomicBoolean(false);

    private void resolveConfirm(boolean approved) {
        confirmApproved.set(approved);
        main.post(() -> confirmBar.setVisibility(View.GONE));
        CountDownLatch l = confirmLatch;
        if (l != null) l.countDown();
    }

    private void stopCurrentTask() {
        handsFree = false;
        micCancelledByUser = true;
        if (recorder != null) recorder.cancel();
        if (activeRunner != null) activeRunner.stop();
        resolveConfirm(false);
        setBusyUi(false);
    }

    private void startAgent(String goal) {
        stopSpeech();
        if (activeRunner != null) activeRunner.stop();
        setBusyUi(true);
        // Collapse into tiny bubble while working so screen stays unobstructed!
        main.post(() -> {
            setFocusable(false);
            setExpanded(false);
        });

        AgentRunner runner = new AgentRunner(prefs, new AgentRunner.Listener() {
            @Override
            public void onStatus(String text) {
                showStatus(text);
            }

            @Override
            public void onLog(String line) {
                appendLog(line);
            }

            @Override
            public void onHideOverlay(boolean hide) {
                main.post(() -> {
                    int vis = hide ? View.INVISIBLE : View.VISIBLE;
                    if (expanded) sheetRoot.setVisibility(vis);
                    else bubbleRoot.setVisibility(vis);
                });
            }

            @Override
            public void onShowReticle(float x1, float y1, float x2, float y2, boolean isDrag, String label) {
                main.post(() -> reticleView.showTarget(x1, y1, x2, y2, isDrag, label));
            }

            @Override
            public void onHideReticle() {
                main.post(() -> reticleView.hideTarget());
            }

            @Override
            public boolean onConfirmRisk(String summary, double score) {
                confirmApproved.set(false);
                confirmLatch = new CountDownLatch(1);
                main.post(() -> {
                    setExpanded(true);
                    confirmText.setText(String.format(Locale.US, "⚠ Risky action (clef %.2f): %s", score, summary));
                    confirmBar.setVisibility(View.VISIBLE);
                });
                try { confirmLatch.await(); } catch (InterruptedException ignored) {}
                return confirmApproved.get();
            }

            @Override
            public void onSpeak(String text) {
                if (prefs.speak()) speakText(text);
            }

            @Override
            public void onFinished(String summary) {
                main.post(() -> {
                    setBusyUi(false);
                    showStatus(summary);
                    setExpanded(true);
                    if (handsFree && prefs.alwaysListen()) {
                        scheduleRearm(900);
                    }
                });
            }
        });
        activeRunner = runner;
        bg.execute(() -> runner.run(goal));
    }

    private void stopSpeech() {
        speaking = false;
        if (mp != null) {
            try { mp.stop(); mp.release(); } catch (Exception ignored) {}
            mp = null;
        }
        if (tts != null) {
            try { tts.stop(); } catch (Exception ignored) {}
        }
    }

    private void speakText(String text) {
        if (text == null || text.trim().isEmpty()) return;
        speaking = true;
        bg.execute(() -> {
            if (!prefs.sarvamKey().isEmpty()) {
                try {
                    byte[] audio = AiClient.synthesizeSpeech(prefs, text, prefs.lang());
                    if (audio != null && audio.length > 0) {
                        File tmp = File.createTempFile("vp_tts_", ".mp3", getCacheDir());
                        try (FileOutputStream fos = new FileOutputStream(tmp)) {
                            fos.write(audio);
                        }
                        main.post(() -> {
                            stopSpeech();
                            speaking = true;
                            try {
                                mp = new MediaPlayer();
                                mp.setDataSource(tmp.getAbsolutePath());
                                mp.setOnCompletionListener(m -> {
                                    m.release();
                                    mp = null;
                                    speaking = false;
                                    //noinspection ResultOfMethodCallIgnored
                                    tmp.delete();
                                    if (handsFree && prefs.alwaysListen() && !busy) scheduleRearm(450);
                                });
                                mp.prepare();
                                mp.start();
                            } catch (Exception e) {
                                speaking = false;
                                //noinspection ResultOfMethodCallIgnored
                                tmp.delete();
                            }
                        });
                        return;
                    }
                } catch (Exception ignored) {}
            }
            if (tts != null) {
                tts.speak(text.length() > 320 ? text.substring(0, 320) : text,
                        TextToSpeech.QUEUE_FLUSH, null, "vp_reply");
            }
            main.postDelayed(() -> speaking = false, 2600);
        });
    }
}
