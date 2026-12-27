package com.vaakpilot.app;

import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.speech.RecognizerIntent;
import android.speech.tts.TextToSpeech;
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

import androidx.appcompat.app.AppCompatActivity;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class MainActivity extends AppCompatActivity {
    private static final int REQ_VOICE = 1001;
    private static final String PREFS = "vaakpilot_prefs";

    private static final String[] PROVIDERS = {
            "Sarvam AI",
            "ChatGPT (OpenAI)",
            "Google Gemini",
            "Custom OpenAI-compatible"
    };
    private static final String[] DEFAULT_URLS = {
            "https://api.sarvam.ai/v2/chat/completions",
            "https://api.openai.com/v1/chat/completions",
            "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
            "http://127.0.0.1:11434/v1/chat/completions"
    };
    private static final String[] DEFAULT_MODELS = {
            "glm5.3-flash",
            "gpt-4o-mini",
            "gemini-2.5-flash",
            "gemma3:4b"
    };
    private static final String[] LANGS = {"Auto", "TE", "HI", "TA", "EN"};

    private SharedPreferences prefs;
    private final ExecutorService executor = Executors.newSingleThreadExecutor();
    private final Handler mainHandler = new Handler(Looper.getMainLooper());
    private TextToSpeech tts;

    private LinearLayout chatContainer;
    private ScrollView chatScroll;
    private EditText inputBox;
    private TextView providerBadge;
    private Button sendBtn;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        prefs = getSharedPreferences(PREFS, MODE_PRIVATE);

        tts = new TextToSpeech(this, status -> {
            if (status == TextToSpeech.SUCCESS) {
                tts.setLanguage(new Locale("en", "IN"));
            }
        });

        setContentView(buildMainUI());
        addBubble("VaakPilot", "Ready! Tap Mic to speak in English, Telugu, Hindi, or Tamil — or tap Settings to pick Sarvam AI, ChatGPT, or Gemini.", false);

        if (prefs.getString("api_key", "").isEmpty() && !prefs.getBoolean("configured", false)) {
            mainHandler.post(this::showSetupDialog);
        }
    }

    private int dp(int v) {
        return (int) TypedValue.applyDimension(
                TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics()
        );
    }

    private GradientDrawable pill(String fillHex, int radiusDp, String strokeHex) {
        GradientDrawable gd = new GradientDrawable();
        gd.setColor(Color.parseColor(fillHex));
        gd.setCornerRadius(dp(radiusDp));
        if (strokeHex != null) {
            gd.setStroke(dp(1), Color.parseColor(strokeHex));
        }
        return gd;
    }

    private View buildMainUI() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.parseColor("#0A0D14"));

        // Header
        LinearLayout hdr = new LinearLayout(this);
        hdr.setOrientation(LinearLayout.HORIZONTAL);
        hdr.setGravity(Gravity.CENTER_VERTICAL);
        hdr.setPadding(dp(16), dp(14), dp(14), dp(12));
        hdr.setBackgroundColor(Color.parseColor("#101521"));

        LinearLayout titleCol = new LinearLayout(this);
        titleCol.setOrientation(LinearLayout.VERTICAL);
        TextView title = new TextView(this);
        title.setText("VaakPilot");
        title.setTextColor(Color.parseColor("#FF6B2C"));
        title.setTextSize(20);
        title.getPaint().setFakeBoldText(true);
        providerBadge = new TextView(this);
        providerBadge.setTextColor(Color.parseColor("#9AA8C0"));
        providerBadge.setTextSize(12);
        updateBadge();
        titleCol.addView(title);
        titleCol.addView(providerBadge);
        hdr.addView(titleCol, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        Button settingsBtn = new Button(this);
        settingsBtn.setText("Settings");
        settingsBtn.setTextColor(Color.parseColor("#EEF2F8"));
        settingsBtn.setTextSize(12);
        settingsBtn.setAllCaps(false);
        settingsBtn.setBackground(pill("#1C2436", 18, "#31405E"));
        settingsBtn.setPadding(dp(14), dp(6), dp(14), dp(6));
        settingsBtn.setOnClickListener(v -> showSetupDialog());
        hdr.addView(settingsBtn);
        root.addView(hdr);

        // Chat log
        chatScroll = new ScrollView(this);
        chatContainer = new LinearLayout(this);
        chatContainer.setOrientation(LinearLayout.VERTICAL);
        chatContainer.setPadding(dp(14), dp(12), dp(14), dp(12));
        chatScroll.addView(chatContainer);
        root.addView(chatScroll, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f));

        // Bottom capsule bar
        LinearLayout bar = new LinearLayout(this);
        bar.setOrientation(LinearLayout.HORIZONTAL);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.setPadding(dp(10), dp(10), dp(10), dp(14));
        bar.setBackgroundColor(Color.parseColor("#101521"));

        Button micBtn = new Button(this);
        micBtn.setText("Mic");
        micBtn.setTextColor(Color.WHITE);
        micBtn.setAllCaps(false);
        micBtn.setTextSize(13);
        micBtn.setBackground(pill("#FF6B2C", 24, null));
        LinearLayout.LayoutParams micLp = new LinearLayout.LayoutParams(dp(56), dp(44));
        micLp.setMarginEnd(dp(8));
        micBtn.setOnClickListener(v -> startVoiceInput());
        bar.addView(micBtn, micLp);

        inputBox = new EditText(this);
        inputBox.setHint("Ask in English, Telugu, Hindi, Tamil...");
        inputBox.setHintTextColor(Color.parseColor("#7D8CA8"));
        inputBox.setTextColor(Color.parseColor("#F4F7FC"));
        inputBox.setTextSize(14);
        inputBox.setBackground(pill("#171E2E", 22, "#2D3952"));
        inputBox.setPadding(dp(14), dp(10), dp(14), dp(10));
        inputBox.setMaxLines(3);
        bar.addView(inputBox, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        sendBtn = new Button(this);
        sendBtn.setText("Go");
        sendBtn.setTextColor(Color.parseColor("#0A0D14"));
        sendBtn.setAllCaps(false);
        sendBtn.setTextSize(13);
        sendBtn.getPaint().setFakeBoldText(true);
        sendBtn.setBackground(pill("#F4F7FC", 22, null));
        LinearLayout.LayoutParams goLp = new LinearLayout.LayoutParams(dp(54), dp(44));
        goLp.setMarginStart(dp(8));
        sendBtn.setOnClickListener(v -> {
            String msg = inputBox.getText().toString().trim();
            if (!msg.isEmpty()) {
                inputBox.setText("");
                sendMessage(msg);
            }
        });
        bar.addView(sendBtn, goLp);

        root.addView(bar);
        return root;
    }

    private void updateBadge() {
        int idx = prefs.getInt("provider_idx", 0);
        String model = prefs.getString("model", DEFAULT_MODELS[idx]);
        String lang = prefs.getString("lang", "Auto");
        providerBadge.setText(PROVIDERS[idx] + " · " + model + " · " + lang);
    }

    private void addBubble(String who, String text, boolean isUser) {
        TextView tv = new TextView(this);
        tv.setText(who + "\n" + text);
        tv.setTextColor(Color.parseColor(isUser ? "#FFFFFF" : "#E6ECF7"));
        tv.setTextSize(14);
        tv.setPadding(dp(14), dp(10), dp(14), dp(10));
        tv.setBackground(pill(isUser ? "#273A5C" : "#151C2B", 14, isUser ? "#3C5B91" : "#28334A"));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        );
        lp.bottomMargin = dp(10);
        if (isUser) lp.setMarginStart(dp(42));
        else lp.setMarginEnd(dp(24));
        chatContainer.addView(tv, lp);
        chatScroll.post(() -> chatScroll.fullScroll(View.FOCUS_DOWN));
    }

    private void startVoiceInput() {
        String lang = prefs.getString("lang", "Auto");
        Intent intent = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
        intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
        if ("TE".equals(lang)) intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE, "te-IN");
        else if ("HI".equals(lang)) intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE, "hi-IN");
        else if ("TA".equals(lang)) intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE, "ta-IN");
        else intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE, "en-IN");
        intent.putExtra(RecognizerIntent.EXTRA_PROMPT, "Speak to VaakPilot...");
        try {
            startActivityForResult(intent, REQ_VOICE);
        } catch (Exception e) {
            Toast.makeText(this, "Speech recognizer not available on this device.", Toast.LENGTH_SHORT).show();
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == REQ_VOICE && resultCode == RESULT_OK && data != null) {
            ArrayList<String> matches = data.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS);
            if (matches != null && !matches.isEmpty()) {
                sendMessage(matches.get(0));
            }
        }
    }

    private void showSetupDialog() {
        LinearLayout form = new LinearLayout(this);
        form.setOrientation(LinearLayout.VERTICAL);
        form.setPadding(dp(20), dp(14), dp(20), dp(8));
        form.setBackgroundColor(Color.parseColor("#111623"));

        TextView labelProv = makeLabel("Provider");
        Spinner provSpinner = new Spinner(this);
        ArrayAdapter<String> provAdapter = new ArrayAdapter<>(this, android.R.layout.simple_spinner_dropdown_item, PROVIDERS);
        provSpinner.setAdapter(provAdapter);
        int curIdx = prefs.getInt("provider_idx", 0);
        provSpinner.setSelection(curIdx);

        TextView labelUrl = makeLabel("Endpoint URL");
        EditText urlEdit = makeEdit(prefs.getString("base_url", DEFAULT_URLS[curIdx]), false);

        TextView labelModel = makeLabel("Model ID");
        EditText modelEdit = makeEdit(prefs.getString("model", DEFAULT_MODELS[curIdx]), false);

        TextView labelKey = makeLabel("API Key (saved privately on device)");
        EditText keyEdit = makeEdit(prefs.getString("api_key", ""), true);
        keyEdit.setHint("Paste your Sarvam / OpenAI / Gemini key");

        TextView labelLang = makeLabel("Reply Language");
        Spinner langSpinner = new Spinner(this);
        ArrayAdapter<String> langAdapter = new ArrayAdapter<>(this, android.R.layout.simple_spinner_dropdown_item, LANGS);
        langSpinner.setAdapter(langAdapter);
        String curLang = prefs.getString("lang", "Auto");
        for (int i = 0; i < LANGS.length; i++) {
            if (LANGS[i].equals(curLang)) langSpinner.setSelection(i);
        }

        CheckBox speakChk = new CheckBox(this);
        speakChk.setText("Speak replies aloud");
        speakChk.setTextColor(Color.parseColor("#EEF2F8"));
        speakChk.setChecked(prefs.getBoolean("speak", true));

        final boolean[] first = {true};
        provSpinner.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
            @Override
            public void onItemSelected(AdapterView<?> parent, View view, int pos, long id) {
                if (first[0]) {
                    first[0] = false;
                    return;
                }
                urlEdit.setText(DEFAULT_URLS[pos]);
                modelEdit.setText(DEFAULT_MODELS[pos]);
            }

            @Override
            public void onNothingSelected(AdapterView<?> parent) {}
        });

        form.addView(labelProv);
        form.addView(provSpinner);
        form.addView(labelUrl);
        form.addView(urlEdit);
        form.addView(labelModel);
        form.addView(modelEdit);
        form.addView(labelKey);
        form.addView(keyEdit);
        form.addView(labelLang);
        form.addView(langSpinner);
        form.addView(speakChk);

        ScrollView sv = new ScrollView(this);
        sv.addView(form);

        new AlertDialog.Builder(this)
                .setTitle("VaakPilot Setup")
                .setView(sv)
                .setPositiveButton("Save", (d, w) -> {
                    prefs.edit()
                            .putBoolean("configured", true)
                            .putInt("provider_idx", provSpinner.getSelectedItemPosition())
                            .putString("base_url", urlEdit.getText().toString().trim())
                            .putString("model", modelEdit.getText().toString().trim())
                            .putString("api_key", keyEdit.getText().toString().trim())
                            .putString("lang", LANGS[langSpinner.getSelectedItemPosition()])
                            .putBoolean("speak", speakChk.isChecked())
                            .apply();
                    updateBadge();
                    Toast.makeText(this, "Saved!", Toast.LENGTH_SHORT).show();
                })
                .setNegativeButton("Cancel", null)
                .show();
    }

    private TextView makeLabel(String text) {
        TextView tv = new TextView(this);
        tv.setText(text);
        tv.setTextColor(Color.parseColor("#FF9C63"));
        tv.setTextSize(12);
        tv.setPadding(0, dp(10), 0, dp(3));
        return tv;
    }

    private EditText makeEdit(String val, boolean secret) {
        EditText et = new EditText(this);
        et.setText(val);
        et.setTextColor(Color.parseColor("#F4F7FC"));
        et.setHintTextColor(Color.parseColor("#7D8CA8"));
        et.setTextSize(13);
        if (secret) {
            et.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        }
        return et;
    }

    private void sendMessage(String prompt) {
        int provIdx = prefs.getInt("provider_idx", 0);
        String urlStr = prefs.getString("base_url", DEFAULT_URLS[provIdx]);
        String model = prefs.getString("model", DEFAULT_MODELS[provIdx]);
        String apiKey = prefs.getString("api_key", "");
        String lang = prefs.getString("lang", "Auto");
        boolean speak = prefs.getBoolean("speak", true);

        addBubble("You", prompt, true);
        if (apiKey.isEmpty() && provIdx != 3) {
            addBubble("VaakPilot", "Please tap Settings and enter your API key first.", false);
            return;
        }
        sendBtn.setEnabled(false);

        executor.execute(() -> {
            String reply;
            try {
                String sys = "You are VaakPilot, a concise helpful mobile voice assistant supporting English, Telugu, Hindi, and Tamil. Reply style: " + lang;
                JSONObject payload = new JSONObject();
                payload.put("model", model);
                payload.put("max_tokens", 700);
                JSONArray msgs = new JSONArray();
                msgs.put(new JSONObject().put("role", "system").put("content", sys));
                msgs.put(new JSONObject().put("role", "user").put("content", prompt));
                payload.put("messages", msgs);

                HttpURLConnection conn = (HttpURLConnection) new URL(urlStr).openConnection();
                conn.setRequestMethod("POST");
                conn.setConnectTimeout(15000);
                conn.setReadTimeout(45000);
                conn.setDoOutput(true);
                conn.setRequestProperty("Content-Type", "application/json");
                if (!apiKey.isEmpty()) {
                    if (provIdx == 0) {
                        conn.setRequestProperty("api-subscription-key", apiKey);
                    } else {
                        conn.setRequestProperty("Authorization", "Bearer " + apiKey);
                    }
                }

                byte[] body = payload.toString().getBytes(StandardCharsets.UTF_8);
                try (OutputStream os = conn.getOutputStream()) {
                    os.write(body);
                }

                int code = conn.getResponseCode();
                InputStream is = code >= 400 ? conn.getErrorStream() : conn.getInputStream();
                BufferedReader br = new BufferedReader(new InputStreamReader(is, StandardCharsets.UTF_8));
                StringBuilder sb = new StringBuilder();
                String line;
                while ((line = br.readLine()) != null) sb.append(line);

                if (code >= 400) {
                    reply = "API error (" + code + "): " + sb.toString().substring(0, Math.min(200, sb.length()));
                } else {
                    JSONObject obj = new JSONObject(sb.toString());
                    reply = obj.getJSONArray("choices").getJSONObject(0).getJSONObject("message").getString("content").trim();
                }
            } catch (Exception e) {
                reply = "Error: " + e.getMessage();
            }

            final String finalReply = reply;
            mainHandler.post(() -> {
                addBubble("VaakPilot", finalReply, false);
                sendBtn.setEnabled(true);
                if (speak && tts != null && !finalReply.startsWith("Error:") && !finalReply.startsWith("API error")) {
                    tts.speak(finalReply.length() > 350 ? finalReply.substring(0, 350) : finalReply,
                            TextToSpeech.QUEUE_FLUSH, null, "vp_reply");
                }
            });
        });
    }

    @Override
    protected void onDestroy() {
        if (tts != null) {
            tts.stop();
            tts.shutdown();
        }
        executor.shutdownNow();
        super.onDestroy();
    }
}
