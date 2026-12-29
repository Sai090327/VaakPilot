package com.vaakpilot.app;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.text.InputType;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.AdapterView;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.TextView;
import android.widget.Toast;

import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Compact phone-first dashboard:
 * - Single hero launch button (starts tiny draggable floating orb over all apps)
 * - 2x2 permission readiness grid (tap any tile to grant)
 * - Collapsible setup/keys card (collapsed automatically once configured)
 * - Compact live activity log strip
 */
public class MainActivity extends Activity {
    private static final int REQ_MIC = 101;
    private static final int REQ_NOTIF = 102;

    private Prefs prefs;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final ExecutorService bg = Executors.newSingleThreadExecutor();

    private TextView statusDot;
    private TextView heroSub;
    private Button launchBtn;

    private TextView tileOverlay;
    private TextView tileAccess;
    private TextView tileMic;
    private TextView tileNotif;

    private LinearLayout setupBody;
    private TextView setupToggle;
    private Spinner provSpinner;
    private EditText urlEdit;
    private EditText modelEdit;
    private EditText keyEdit;
    private EditText sarvamKeyEdit;
    private Spinner langSpinner;
    private CheckBox speakChk;
    private CheckBox liveChk;
    private CheckBox alwaysListenChk;
    private TextView testResult;
    private TextView logView;
    private boolean setupExpanded = true;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        prefs = new Prefs(this);
        setupExpanded = !prefs.configured();

        setContentView(buildUI());
        VaakOverlayService.setLogListener(line -> main.post(this::refreshLogs));
        refreshStatus();
        refreshLogs();
    }

    @Override
    protected void onResume() {
        super.onResume();
        refreshStatus();
        refreshLogs();
    }

    @Override
    protected void onDestroy() {
        VaakOverlayService.setLogListener(null);
        bg.shutdownNow();
        super.onDestroy();
    }

    private int dp(int v) {
        return (int) TypedValue.applyDimension(
                TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics()
        );
    }

    private GradientDrawable cardBg(String fill, int radDp, String stroke) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(Color.parseColor(fill));
        g.setCornerRadius(dp(radDp));
        if (stroke != null) g.setStroke(dp(1), Color.parseColor(stroke));
        return g;
    }

    private View buildUI() {
        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(Color.parseColor("#0A0D14"));

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(14), dp(14), dp(14), dp(22));
        scroll.addView(root);

        // Header
        LinearLayout hdr = new LinearLayout(this);
        hdr.setOrientation(LinearLayout.HORIZONTAL);
        hdr.setGravity(Gravity.CENTER_VERTICAL);
        hdr.setPadding(dp(2), 0, dp(2), dp(12));

        TextView orbMark = new TextView(this);
        orbMark.setText("V");
        orbMark.setTextColor(Color.WHITE);
        orbMark.setTextSize(16);
        orbMark.getPaint().setFakeBoldText(true);
        orbMark.setGravity(Gravity.CENTER);
        orbMark.setBackground(cardBg("#FF6B2C", 18, "#FFD4BE"));
        LinearLayout.LayoutParams markLp = new LinearLayout.LayoutParams(dp(34), dp(34));
        markLp.setMarginEnd(dp(10));
        hdr.addView(orbMark, markLp);

        LinearLayout titleCol = new LinearLayout(this);
        titleCol.setOrientation(LinearLayout.VERTICAL);
        TextView title = new TextView(this);
        title.setText("VaakPilot");
        title.setTextColor(Color.parseColor("#F8FAFC"));
        title.setTextSize(18);
        title.getPaint().setFakeBoldText(true);
        TextView tag = new TextView(this);
        tag.setText("Talk, it clicks · Phone Agent");
        tag.setTextColor(Color.parseColor("#8A9AB5"));
        tag.setTextSize(11);
        titleCol.addView(title);
        titleCol.addView(tag);
        hdr.addView(titleCol, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        statusDot = new TextView(this);
        statusDot.setTextSize(11);
        statusDot.setPadding(dp(10), dp(4), dp(10), dp(4));
        hdr.addView(statusDot);
        root.addView(hdr);

        // Hero launch card
        LinearLayout hero = new LinearLayout(this);
        hero.setOrientation(LinearLayout.VERTICAL);
        hero.setPadding(dp(14), dp(14), dp(14), dp(14));
        hero.setBackground(cardBg("#121827", 18, "#283552"));

        heroSub = new TextView(this);
        heroSub.setTextColor(Color.parseColor("#A7B6CF"));
        heroSub.setTextSize(12);
        hero.addView(heroSub);

        launchBtn = new Button(this);
        launchBtn.setAllCaps(false);
        launchBtn.setTextSize(15);
        launchBtn.getPaint().setFakeBoldText(true);
        launchBtn.setTextColor(Color.WHITE);
        launchBtn.setOnClickListener(v -> toggleOverlay());
        LinearLayout.LayoutParams btnLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(48)
        );
        btnLp.topMargin = dp(10);
        hero.addView(launchBtn, btnLp);
        root.addView(hero, gapBottom(12));

        // Compact 2x2 Permission Grid
        TextView permHdr = sectionTitle("Permissions (tap to enable)");
        root.addView(permHdr);

        LinearLayout row1 = new LinearLayout(this);
        row1.setOrientation(LinearLayout.HORIZONTAL);
        tileOverlay = makePermTile("Floating Orb", v -> requestOverlayPerm());
        tileAccess = makePermTile("Screen Control", v -> startActivity(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)));
        row1.addView(tileOverlay, gridLp(0));
        row1.addView(tileAccess, gridLp(8));
        root.addView(row1, gapBottom(8));

        LinearLayout row2 = new LinearLayout(this);
        row2.setOrientation(LinearLayout.HORIZONTAL);
        tileMic = makePermTile("Microphone", v -> requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, REQ_MIC));
        tileNotif = makePermTile("Notifications", v -> {
            if (Build.VERSION.SDK_INT >= 33) {
                requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, REQ_NOTIF);
            }
        });
        row2.addView(tileMic, gridLp(0));
        row2.addView(tileNotif, gridLp(8));
        root.addView(row2, gapBottom(12));

        // Collapsible Setup & Keys Card
        LinearLayout setupCard = new LinearLayout(this);
        setupCard.setOrientation(LinearLayout.VERTICAL);
        setupCard.setPadding(dp(12), dp(10), dp(12), dp(10));
        setupCard.setBackground(cardBg("#121827", 16, "#26324B"));

        setupToggle = new TextView(this);
        setupToggle.setTextColor(Color.parseColor("#FF9C63"));
        setupToggle.setTextSize(13);
        setupToggle.getPaint().setFakeBoldText(true);
        setupToggle.setPadding(dp(2), dp(2), dp(2), dp(4));
        setupToggle.setOnClickListener(v -> {
            setupExpanded = !setupExpanded;
            setupBody.setVisibility(setupExpanded ? View.VISIBLE : View.GONE);
            updateSetupHeader();
        });
        setupCard.addView(setupToggle);

        setupBody = new LinearLayout(this);
        setupBody.setOrientation(LinearLayout.VERTICAL);
        setupBody.setVisibility(setupExpanded ? View.VISIBLE : View.GONE);

        provSpinner = new Spinner(this);
        provSpinner.setAdapter(new ArrayAdapter<>(this, android.R.layout.simple_spinner_dropdown_item, Prefs.PROVIDERS));
        int curIdx = prefs.providerIdx();
        provSpinner.setSelection(curIdx);

        urlEdit = makeInput(prefs.baseUrl(), "Endpoint URL", false);
        modelEdit = makeInput(prefs.model(), "Model ID", false);
        keyEdit = makeInput(prefs.apiKey(), "Provider API key (kept on device)", true);
        sarvamKeyEdit = makeInput(prefs.sarvamKey(), "Optional Sarvam key (mic + clef + TTS)", true);

        langSpinner = new Spinner(this);
        langSpinner.setAdapter(new ArrayAdapter<>(this, android.R.layout.simple_spinner_dropdown_item, Prefs.LANGS));
        String curLang = prefs.lang();
        for (int i = 0; i < Prefs.LANGS.length; i++) {
            if (Prefs.LANGS[i].equals(curLang)) langSpinner.setSelection(i);
        }

        speakChk = new CheckBox(this);
        speakChk.setText("Speak replies (bulbul:v4-flash / TTS)");
        speakChk.setTextColor(Color.parseColor("#E2E8F0"));
        speakChk.setTextSize(12);
        speakChk.setChecked(prefs.speak());

        liveChk = new CheckBox(this);
        liveChk.setText("LIVE control (off = DRY reticle preview)");
        liveChk.setTextColor(Color.parseColor("#E2E8F0"));
        liveChk.setTextSize(12);
        liveChk.setChecked(prefs.liveMode());

        alwaysListenChk = new CheckBox(this);
        alwaysListenChk.setText("Always listen (hands-free mic loop)");
        alwaysListenChk.setTextColor(Color.parseColor("#E2E8F0"));
        alwaysListenChk.setTextSize(12);
        alwaysListenChk.setChecked(prefs.alwaysListen());

        final boolean[] firstSelect = {true};
        provSpinner.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
            @Override
            public void onItemSelected(AdapterView<?> parent, View view, int pos, long id) {
                if (firstSelect[0]) {
                    firstSelect[0] = false;
                    return;
                }
                urlEdit.setText(Prefs.DEFAULT_URLS[pos]);
                modelEdit.setText(Prefs.DEFAULT_MODELS[pos]);
            }

            @Override
            public void onNothingSelected(AdapterView<?> parent) {}
        });

        setupBody.addView(fieldLabel("Provider"));
        setupBody.addView(provSpinner);
        setupBody.addView(fieldLabel("Endpoint URL"));
        setupBody.addView(urlEdit);
        setupBody.addView(fieldLabel("Model"));
        setupBody.addView(modelEdit);
        setupBody.addView(fieldLabel("API Key"));
        setupBody.addView(keyEdit);
        setupBody.addView(fieldLabel("Sarvam Key for saaras:v4 / clef / bulbul (optional)"));
        setupBody.addView(sarvamKeyEdit);
        setupBody.addView(fieldLabel("Language"));
        setupBody.addView(langSpinner);
        setupBody.addView(speakChk);
        setupBody.addView(liveChk);
        setupBody.addView(alwaysListenChk);

        LinearLayout actionRow = new LinearLayout(this);
        actionRow.setOrientation(LinearLayout.HORIZONTAL);
        actionRow.setPadding(0, dp(8), 0, 0);

        Button testBtn = new Button(this);
        testBtn.setText("Test");
        testBtn.setAllCaps(false);
        testBtn.setTextSize(13);
        testBtn.setTextColor(Color.parseColor("#EEF2F8"));
        testBtn.setBackground(cardBg("#1E2940", 14, "#35466B"));
        testBtn.setOnClickListener(v -> {
            saveForm(false);
            testResult.setText("Testing connection...");
            bg.execute(() -> {
                String msg;
                try {
                    msg = "✓ " + AiClient.testConnection(prefs);
                } catch (Exception e) {
                    msg = "✗ " + e.getMessage();
                }
                final String out = msg;
                main.post(() -> testResult.setText(out));
            });
        });

        Button saveBtn = new Button(this);
        saveBtn.setText("Save");
        saveBtn.setAllCaps(false);
        saveBtn.setTextSize(13);
        saveBtn.getPaint().setFakeBoldText(true);
        saveBtn.setTextColor(Color.WHITE);
        saveBtn.setBackground(cardBg("#FF6B2C", 14, null));
        saveBtn.setOnClickListener(v -> {
            saveForm(true);
            setupExpanded = false;
            setupBody.setVisibility(View.GONE);
            updateSetupHeader();
            refreshStatus();
        });

        actionRow.addView(testBtn, new LinearLayout.LayoutParams(0, dp(40), 1f));
        LinearLayout.LayoutParams saveLp = new LinearLayout.LayoutParams(0, dp(40), 1.4f);
        saveLp.setMarginStart(dp(8));
        actionRow.addView(saveBtn, saveLp);
        setupBody.addView(actionRow);

        testResult = new TextView(this);
        testResult.setTextColor(Color.parseColor("#94A3B8"));
        testResult.setTextSize(11);
        testResult.setPadding(dp(2), dp(6), dp(2), 0);
        setupBody.addView(testResult);

        setupCard.addView(setupBody);
        root.addView(setupCard, gapBottom(12));
        updateSetupHeader();

        // Compact activity log strip
        LinearLayout logHdr = new LinearLayout(this);
        logHdr.setOrientation(LinearLayout.HORIZONTAL);
        logHdr.setGravity(Gravity.CENTER_VERTICAL);
        TextView logTitle = sectionTitle("Activity Log");
        logHdr.addView(logTitle, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        TextView clearBtn = new TextView(this);
        clearBtn.setText("Clear");
        clearBtn.setTextColor(Color.parseColor("#8A9AB5"));
        clearBtn.setTextSize(11);
        clearBtn.setPadding(dp(8), dp(2), dp(2), dp(4));
        clearBtn.setOnClickListener(v -> {
            VaakOverlayService.clearLogs();
            refreshLogs();
        });
        logHdr.addView(clearBtn);
        root.addView(logHdr);

        logView = new TextView(this);
        logView.setTextColor(Color.parseColor("#B6C3DA"));
        logView.setTextSize(11);
        logView.setPadding(dp(12), dp(10), dp(12), dp(10));
        logView.setBackground(cardBg("#0F1522", 14, "#232F48"));
        logView.setMinLines(4);
        root.addView(logView);

        return scroll;
    }

    private void updateSetupHeader() {
        setupToggle.setText((setupExpanded ? "▾ " : "▸ ") + "AI & Voice Setup (" + prefs.providerName() + ")");
    }

    private TextView sectionTitle(String text) {
        TextView tv = new TextView(this);
        tv.setText(text);
        tv.setTextColor(Color.parseColor("#94A3B8"));
        tv.setTextSize(11);
        tv.setPadding(dp(2), 0, dp(2), dp(6));
        return tv;
    }

    private TextView fieldLabel(String text) {
        TextView tv = new TextView(this);
        tv.setText(text);
        tv.setTextColor(Color.parseColor("#A7B6CF"));
        tv.setTextSize(11);
        tv.setPadding(dp(2), dp(8), 0, dp(2));
        return tv;
    }

    private EditText makeInput(String value, String hint, boolean secret) {
        EditText et = new EditText(this);
        et.setText(value);
        et.setHint(hint);
        et.setHintTextColor(Color.parseColor("#64748B"));
        et.setTextColor(Color.parseColor("#F8FAFC"));
        et.setTextSize(12);
        et.setSingleLine(true);
        et.setPadding(dp(10), dp(8), dp(10), dp(8));
        et.setBackground(cardBg("#0B101B", 10, "#2B3854"));
        if (secret) {
            et.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        }
        return et;
    }

    private TextView makePermTile(String label, View.OnClickListener onClick) {
        TextView tv = new TextView(this);
        tv.setTag(label);
        tv.setTextSize(12);
        tv.setPadding(dp(10), dp(10), dp(10), dp(10));
        tv.setGravity(Gravity.CENTER_VERTICAL);
        tv.setOnClickListener(onClick);
        return tv;
    }

    private LinearLayout.LayoutParams gridLp(int startDp) {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, dp(52), 1f);
        if (startDp > 0) lp.setMarginStart(dp(startDp));
        return lp;
    }

    private LinearLayout.LayoutParams gapBottom(int dpVal) {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        );
        lp.bottomMargin = dp(dpVal);
        return lp;
    }

    private void saveForm(boolean showToast) {
        prefs.saveSetup(
                provSpinner.getSelectedItemPosition(),
                urlEdit.getText().toString(),
                modelEdit.getText().toString(),
                keyEdit.getText().toString(),
                sarvamKeyEdit.getText().toString(),
                Prefs.LANGS[langSpinner.getSelectedItemPosition()],
                speakChk.isChecked(),
                liveChk.isChecked(),
                alwaysListenChk.isChecked()
        );
        if (showToast) Toast.makeText(this, "Saved!", Toast.LENGTH_SHORT).show();
    }

    private void requestOverlayPerm() {
        Intent i = new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                Uri.parse("package:" + getPackageName()));
        startActivity(i);
    }

    private boolean hasNotifPerm() {
        return Build.VERSION.SDK_INT < 33
                || checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED;
    }

    private void styleTile(TextView tile, boolean ok) {
        String label = String.valueOf(tile.getTag());
        tile.setText((ok ? "✓ " : "! ") + label + (ok ? "\nReady" : "\nTap to allow"));
        tile.setTextColor(Color.parseColor(ok ? "#86EFAC" : "#FCD34D"));
        tile.setBackground(cardBg(ok ? "#11241B" : "#251E10", 14, ok ? "#22C55E" : "#D97706"));
    }

    private void refreshStatus() {
        boolean hasOverlay = Settings.canDrawOverlays(this);
        boolean hasAccess = VaakAccessibilityService.isConnected();
        boolean hasMic = checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED;
        boolean hasNotif = hasNotifPerm();
        boolean svcOn = VaakOverlayService.isRunning();

        styleTile(tileOverlay, hasOverlay);
        styleTile(tileAccess, hasAccess);
        styleTile(tileMic, hasMic);
        styleTile(tileNotif, hasNotif);

        boolean ready = hasOverlay && hasAccess;
        statusDot.setText(ready ? "● Ready" : "● Setup");
        statusDot.setTextColor(Color.parseColor(ready ? "#86EFAC" : "#FCD34D"));
        statusDot.setBackground(cardBg(ready ? "#11241B" : "#251E10", 12, null));

        heroSub.setText(prefs.providerName() + " · " + prefs.model() + " · " + prefs.lang()
                + " · " + (prefs.liveMode() ? "LIVE" : "DRY")
                + (svcOn ? " · Orb active" : ""));

        if (svcOn) {
            launchBtn.setText("Stop Floating Orb");
            launchBtn.setBackground(cardBg("#B91C1C", 14, null));
        } else {
            launchBtn.setText("Launch Floating Orb");
            launchBtn.setBackground(cardBg(ready ? "#FF6B2C" : "#334155", 14, null));
        }
    }

    private void toggleOverlay() {
        if (VaakOverlayService.isRunning()) {
            stopService(new Intent(this, VaakOverlayService.class));
            main.postDelayed(this::refreshStatus, 250);
            return;
        }
        if (!Settings.canDrawOverlays(this)) {
            Toast.makeText(this, "Allow Floating Orb (display over apps) first.", Toast.LENGTH_SHORT).show();
            requestOverlayPerm();
            return;
        }
        if (!VaakAccessibilityService.isConnected()) {
            Toast.makeText(this, "Enable VaakPilot Screen Control in Accessibility.", Toast.LENGTH_LONG).show();
            startActivity(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS));
            return;
        }
        Intent svc = new Intent(this, VaakOverlayService.class);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) startForegroundService(svc);
        else startService(svc);
        main.postDelayed(() -> {
            refreshStatus();
            moveTaskToBack(true);
        }, 300);
    }

    private void refreshLogs() {
        List<String> lines = VaakOverlayService.getLogs();
        if (lines.isEmpty()) {
            logView.setText("No actions yet. Launch the floating orb, open any app, and tap the orb to speak.");
            return;
        }
        StringBuilder sb = new StringBuilder();
        int start = Math.max(0, lines.size() - 18);
        for (int i = start; i < lines.size(); i++) {
            if (i > start) sb.append('\n');
            sb.append(lines.get(i));
        }
        logView.setText(sb.toString());
    }
}
