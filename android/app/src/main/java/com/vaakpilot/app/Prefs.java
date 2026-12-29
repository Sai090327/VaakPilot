package com.vaakpilot.app;

import android.content.Context;
import android.content.SharedPreferences;

public final class Prefs {
    public static final String PREFS_NAME = "vaakpilot_prefs";

    public static final String[] PROVIDERS = {
            "Sarvam AI",
            "ChatGPT (OpenAI)",
            "Google Gemini",
            "OpenRouter",
            "Custom OpenAI-compatible"
    };

    public static final String[] DEFAULT_URLS = {
            "https://api.sarvam.ai/v2/chat/completions",
            "https://api.openai.com/v1/chat/completions",
            "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
            "https://openrouter.ai/api/v1/chat/completions",
            "http://127.0.0.1:11434/v1/chat/completions"
    };

    public static final String[] DEFAULT_MODELS = {
            "glm5.3-flash",
            "gpt-4o-mini",
            "gemini-2.5-flash",
            "nvidia/nemotron-3.5-super-vl:free",
            "gemma3:4b"
    };

    public static final String[] LANGS = {"Auto", "TE", "HI", "TA", "EN"};

    private final SharedPreferences sp;

    public Prefs(Context ctx) {
        this.sp = ctx.getApplicationContext().getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
    }

    public int providerIdx() {
        int idx = sp.getInt("provider_idx", 0);
        return (idx >= 0 && idx < PROVIDERS.length) ? idx : 0;
    }

    public String providerName() {
        return PROVIDERS[providerIdx()];
    }

    public String baseUrl() {
        return sp.getString("base_url", DEFAULT_URLS[providerIdx()]).trim();
    }

    public String model() {
        String m = sp.getString("model", DEFAULT_MODELS[providerIdx()]).trim();
        return m.isEmpty() ? DEFAULT_MODELS[providerIdx()] : m;
    }

    public String apiKey() {
        return sp.getString("api_key", "").trim();
    }

    public String sarvamKey() {
        String k = sp.getString("sarvam_key", "").trim();
        if (!k.isEmpty()) return k;
        return providerIdx() == 0 ? apiKey() : "";
    }

    public String lang() {
        return sp.getString("lang", "Auto");
    }

    public boolean speak() {
        return sp.getBoolean("speak", true);
    }

    public boolean liveMode() {
        return sp.getBoolean("live_mode", true);
    }

    public boolean alwaysListen() {
        return sp.getBoolean("always_listen", true);
    }

    public int silenceMs() {
        int ms = sp.getInt("silence_ms", 2600);
        return Math.max(1500, Math.min(6000, ms));
    }

    public boolean configured() {
        return sp.getBoolean("configured", false);
    }

    public void setLang(String lang) {
        sp.edit().putString("lang", lang).apply();
    }

    public void setLiveMode(boolean live) {
        sp.edit().putBoolean("live_mode", live).apply();
    }

    public void setAlwaysListen(boolean on) {
        sp.edit().putBoolean("always_listen", on).apply();
    }

    public void saveSetup(int provIdx, String url, String model, String apiKey, String sarvamKey, String lang, boolean speak, boolean live, boolean alwaysListen) {
        sp.edit()
                .putBoolean("configured", true)
                .putInt("provider_idx", provIdx)
                .putString("base_url", url.trim())
                .putString("model", model.trim())
                .putString("api_key", apiKey.trim())
                .putString("sarvam_key", sarvamKey.trim())
                .putString("lang", lang)
                .putBoolean("speak", speak)
                .putBoolean("live_mode", live)
                .putBoolean("always_listen", alwaysListen)
                .apply();
    }

    public String cycleLang() {
        String cur = lang();
        for (int i = 0; i < LANGS.length; i++) {
            if (LANGS[i].equals(cur)) {
                String next = LANGS[(i + 1) % LANGS.length];
                setLang(next);
                return next;
            }
        }
        setLang("Auto");
        return "Auto";
    }

    public static String sttCode(String lang) {
        switch (lang) {
            case "TE": return "te-IN";
            case "HI": return "hi-IN";
            case "TA": return "ta-IN";
            case "EN": return "en-IN";
            default: return "unknown";
        }
    }

    public static String ttsCode(String lang) {
        switch (lang) {
            case "TE": return "te-IN";
            case "HI": return "hi-IN";
            case "TA": return "ta-IN";
            default: return "en-IN";
        }
    }

    public static String ttsSpeaker(String lang) {
        switch (lang) {
            case "TE": return "kavitha_te_conversation";
            case "HI": return "sanchita_hi_assistant";
            case "TA": return "vijay_ta_narration";
            default: return "roopa_en_conversational";
        }
    }

    public static String langHint(String lang) {
        switch (lang) {
            case "TE": return "Write reason in natural Tenglish (Telugu in English letters).";
            case "HI": return "Write reason in natural Hinglish (Hindi in English letters).";
            case "TA": return "Write reason in natural Tanglish (Tamil in English letters).";
            case "EN": return "Write reason in concise friendly English.";
            default: return "Match the user's language style naturally (Tenglish/Hinglish/Tanglish/English).";
        }
    }

    public static String detectScriptLang(String text, String fallback) {
        if (text == null || text.isEmpty()) return fallback;
        int te = 0, hi = 0, ta = 0;
        for (int i = 0; i < text.length(); i++) {
            char c = text.charAt(i);
            if (c >= 0x0C00 && c <= 0x0C7F) te++;
            else if (c >= 0x0900 && c <= 0x097F) hi++;
            else if (c >= 0x0B80 && c <= 0x0BFF) ta++;
        }
        if (te >= 2 && te >= hi && te >= ta) return "TE";
        if (hi >= 2 && hi >= te && hi >= ta) return "HI";
        if (ta >= 2 && ta >= te && ta >= hi) return "TA";
        return fallback;
    }
}
