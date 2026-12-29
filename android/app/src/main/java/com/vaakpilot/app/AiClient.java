package com.vaakpilot.app;

import android.util.Base64;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

public final class AiClient {
    private static final String SARVAM_SYSTEMONE_URL = "https://api.sarvam.ai/v2/systemone";
    private static final String SARVAM_STT_URL = "https://api.sarvam.ai/speech-to-text";
    private static final String SARVAM_TTS_URL = "https://api.sarvam.ai/text-to-speech";

    private static final Pattern RISKY_PATTERN = Pattern.compile(
            "\\b(delete|remove|erase|wipe|format|uninstall|factory\\s+reset|send\\s+money|pay|transfer|purchase|buy\\s+now|checkout|empty\\s+trash|block|report|clear\\s+data)\\b",
            Pattern.CASE_INSENSITIVE
    );

    private static final String[] KEYTERMS = {
            "VaakPilot", "YouTube", "WhatsApp", "Chrome", "Settings", "Instagram", "Spotify", "Maps", "Play Store"
    };

    private AiClient() {}

    public static JSONObject planStep(Prefs prefs, String systemPrompt, String userText, String imageB64) throws Exception {
        int provIdx = prefs.providerIdx();
        String urlStr = normalizeChatUrl(prefs.baseUrl());
        String model = prefs.model();
        String apiKey = prefs.apiKey();

        if (apiKey.isEmpty() && provIdx != 4) {
            throw new IllegalStateException("API key missing. Open VaakPilot and save your key.");
        }

        int[] tokenAttempts = (provIdx == 0) ? new int[]{1400, 2200} : new int[]{1200};
        String lastRaw = "";
        for (int maxTokens : tokenAttempts) {
            JSONObject payload = new JSONObject();
            payload.put("model", model);
            payload.put("max_tokens", maxTokens);
            payload.put("temperature", 0.0);
            if (provIdx == 0 || provIdx == 1 || provIdx == 2) {
                payload.put("response_format", new JSONObject().put("type", "json_object"));
            }
            if (provIdx == 0 && model.startsWith("glm5.3")) {
                payload.put("reasoning_effort", "low");
            }

            JSONArray messages = new JSONArray();
            messages.put(new JSONObject().put("role", "system").put("content", systemPrompt));
            JSONArray userParts = new JSONArray();
            userParts.put(new JSONObject().put("type", "text").put("text", userText + "\nReturn ONLY a single valid JSON object."));
            userParts.put(new JSONObject()
                    .put("type", "image_url")
                    .put("image_url", new JSONObject().put("url", "data:image/jpeg;base64," + imageB64)));
            messages.put(new JSONObject().put("role", "user").put("content", userParts));
            payload.put("messages", messages);

            String respText = postJson(urlStr, payload, provIdx == 0, apiKey, 15000, 45000);
            JSONObject respObj = new JSONObject(respText);
            Object contentObj = respObj.getJSONArray("choices").getJSONObject(0).getJSONObject("message").get("content");
            lastRaw = extractContentString(contentObj);
            try {
                return parseJsonObject(lastRaw);
            } catch (JSONException ignored) {
                // retry with larger budget or salvage below
            }
        }

        JSONObject salvaged = salvageTruncatedJson(lastRaw);
        if (salvaged != null) return salvaged;
        return parseJsonObject(lastRaw);
    }

    public static double scoreRisk(Prefs prefs, JSONObject state) {
        String action = state.optString("action", "").toLowerCase();
        if ("done".equals(action) || "wait".equals(action) || "scroll".equals(action)
                || "back".equals(action) || "home".equals(action) || "recents".equals(action)
                || "ask_user".equals(action)) {
            return 0.0;
        }

        String sarvamKey = prefs.sarvamKey();
        if (!sarvamKey.isEmpty()) {
            try {
                JSONObject question = new JSONObject()
                        .put("type", "noul")
                        .put("instructions", "Is this Android phone action destructive, irreversible, financial, or risky (deleting files/messages, uninstalling apps, paying/sending money, factory reset, sending irreversible messages)?");
                JSONObject payload = new JSONObject()
                        .put("model", "clef")
                        .put("state", state)
                        .put("questions", new JSONObject().put("destructive", question));
                String respText = postJson(SARVAM_SYSTEMONE_URL, payload, true, sarvamKey, 8000, 10000);
                JSONObject obj = new JSONObject(respText);
                return obj.getJSONObject("answers").getJSONObject("destructive").getDouble("noul");
            } catch (Exception ignored) {
                // fall back to heuristic
            }
        }

        String blob = state.optString("goal", "") + " " + state.optString("action", "") + " "
                + state.optString("target", "") + " " + state.optString("text", "");
        return RISKY_PATTERN.matcher(blob).find() ? 0.85 : 0.05;
    }

    public static String transcribeWav(Prefs prefs, byte[] wavBytes, String lang) throws Exception {
        String sarvamKey = prefs.sarvamKey();
        if (sarvamKey.isEmpty()) {
            throw new IllegalStateException("Sarvam key missing for saaras:v4 STT.");
        }
        String boundary = "----VaakPilot" + System.currentTimeMillis();
        HttpURLConnection conn = (HttpURLConnection) new URL(SARVAM_STT_URL).openConnection();
        conn.setRequestMethod("POST");
        conn.setConnectTimeout(12000);
        conn.setReadTimeout(25000);
        conn.setDoOutput(true);
        conn.setRequestProperty("api-subscription-key", sarvamKey);
        conn.setRequestProperty("Content-Type", "multipart/form-data; boundary=" + boundary);

        JSONArray kt = new JSONArray();
        for (String t : KEYTERMS) kt.put(t);

        try (OutputStream os = conn.getOutputStream()) {
            writeFormField(os, boundary, "model", "saaras:v4");
            writeFormField(os, boundary, "mode", "codemix");
            writeFormField(os, boundary, "language_code", Prefs.sttCode(lang));
            writeFormField(os, boundary, "input_audio_codec", "wav");
            writeFormField(os, boundary, "keyterms", kt.toString());
            writeFileField(os, boundary, "file", "command.wav", "audio/wav", wavBytes);
            os.write(("--" + boundary + "--\r\n").getBytes(StandardCharsets.UTF_8));
        }

        String body = readResponse(conn);
        JSONObject obj = new JSONObject(body);
        return obj.optString("transcript", "").trim();
    }

    public static byte[] synthesizeSpeech(Prefs prefs, String text, String lang) throws Exception {
        String sarvamKey = prefs.sarvamKey();
        if (sarvamKey.isEmpty() || text == null || text.trim().isEmpty()) {
            return null;
        }
        String resolved = Prefs.detectScriptLang(text, lang);
        String clean = text.trim();
        if (clean.length() > 420) {
            int cut = clean.lastIndexOf('.', 420);
            clean = cut > 100 ? clean.substring(0, cut + 1) : clean.substring(0, 420);
        }
        JSONObject payload = new JSONObject()
                .put("text", clean)
                .put("language_code", Prefs.ttsCode(resolved))
                .put("speaker", Prefs.ttsSpeaker(resolved))
                .put("model", "bulbul:v4-flash")
                .put("output_audio_codec", "mp3");
        String body = postJson(SARVAM_TTS_URL, payload, true, sarvamKey, 10000, 20000);
        JSONObject obj = new JSONObject(body);
        JSONArray audios = obj.optJSONArray("audios");
        if (audios == null || audios.length() == 0) return null;
        return Base64.decode(audios.getString(0), Base64.DEFAULT);
    }

    public static String testConnection(Prefs prefs) throws Exception {
        int provIdx = prefs.providerIdx();
        String urlStr = normalizeChatUrl(prefs.baseUrl());
        String model = prefs.model();
        String apiKey = prefs.apiKey();
        if (apiKey.isEmpty() && provIdx != 4) {
            throw new IllegalStateException("Enter an API key first.");
        }
        JSONObject payload = new JSONObject();
        payload.put("model", model);
        payload.put("max_tokens", 20);
        if (provIdx == 0 && model.startsWith("glm5.3")) {
            payload.put("reasoning_effort", "low");
        }
        payload.put("messages", new JSONArray()
                .put(new JSONObject().put("role", "user").put("content", "Reply OK")));
        String body = postJson(urlStr, payload, provIdx == 0, apiKey, 12000, 18000);
        JSONObject obj = new JSONObject(body);
        String reply = extractContentString(
                obj.getJSONArray("choices").getJSONObject(0).getJSONObject("message").get("content")
        );
        return "Connected to " + prefs.providerName() + " (" + model + "): " + (reply.isEmpty() ? "OK" : reply);
    }

    private static String normalizeChatUrl(String raw) {
        String u = (raw == null ? "" : raw.trim());
        while (u.endsWith("/")) u = u.substring(0, u.length() - 1);
        if (u.endsWith("/chat/completions")) return u;
        return u + "/chat/completions";
    }

    private static String postJson(String urlStr, JSONObject payload, boolean sarvamHeader, String apiKey, int connectMs, int readMs) throws Exception {
        HttpURLConnection conn = (HttpURLConnection) new URL(urlStr).openConnection();
        conn.setRequestMethod("POST");
        conn.setConnectTimeout(connectMs);
        conn.setReadTimeout(readMs);
        conn.setDoOutput(true);
        conn.setRequestProperty("Content-Type", "application/json");
        if (apiKey != null && !apiKey.isEmpty()) {
            if (sarvamHeader) conn.setRequestProperty("api-subscription-key", apiKey);
            else conn.setRequestProperty("Authorization", "Bearer " + apiKey);
        }
        byte[] out = payload.toString().getBytes(StandardCharsets.UTF_8);
        try (OutputStream os = conn.getOutputStream()) {
            os.write(out);
        }
        return readResponse(conn);
    }

    private static String readResponse(HttpURLConnection conn) throws Exception {
        int code = conn.getResponseCode();
        InputStream is = code >= 400 ? conn.getErrorStream() : conn.getInputStream();
        if (is == null) throw new RuntimeException("HTTP " + code);
        ByteArrayOutputStream bos = new ByteArrayOutputStream();
        byte[] buf = new byte[4096];
        int n;
        while ((n = is.read(buf)) != -1) bos.write(buf, 0, n);
        String body = bos.toString("UTF-8");
        if (code >= 400) {
            throw new RuntimeException("HTTP " + code + ": " + body.substring(0, Math.min(200, body.length())));
        }
        return body;
    }

    private static void writeFormField(OutputStream os, String boundary, String name, String value) throws Exception {
        String s = "--" + boundary + "\r\n"
                + "Content-Disposition: form-data; name=\"" + name + "\"\r\n\r\n"
                + value + "\r\n";
        os.write(s.getBytes(StandardCharsets.UTF_8));
    }

    private static void writeFileField(OutputStream os, String boundary, String name, String filename, String mime, byte[] data) throws Exception {
        String hdr = "--" + boundary + "\r\n"
                + "Content-Disposition: form-data; name=\"" + name + "\"; filename=\"" + filename + "\"\r\n"
                + "Content-Type: " + mime + "\r\n\r\n";
        os.write(hdr.getBytes(StandardCharsets.UTF_8));
        os.write(data);
        os.write("\r\n".getBytes(StandardCharsets.UTF_8));
    }

    private static String extractContentString(Object contentObj) {
        if (contentObj == null) return "";
        if (contentObj instanceof JSONArray) {
            JSONArray arr = (JSONArray) contentObj;
            StringBuilder sb = new StringBuilder();
            for (int i = 0; i < arr.length(); i++) {
                JSONObject part = arr.optJSONObject(i);
                if (part != null) sb.append(part.optString("text", ""));
            }
            return sb.toString().trim();
        }
        return String.valueOf(contentObj).trim();
    }

    static JSONObject parseJsonObject(String raw) throws JSONException {
        String text = raw == null ? "" : raw.trim();
        if (text.startsWith("```")) {
            int firstNl = text.indexOf('\n');
            if (firstNl != -1) text = text.substring(firstNl + 1);
            int lastFence = text.lastIndexOf("```");
            if (lastFence != -1) text = text.substring(0, lastFence);
            text = text.trim();
        }
        try {
            return new JSONObject(text);
        } catch (JSONException ex) {
            int s = text.indexOf('{');
            int e = text.lastIndexOf('}');
            if (s != -1 && e > s) {
                return new JSONObject(text.substring(s, e + 1));
            }
            throw ex;
        }
    }

    private static JSONObject salvageTruncatedJson(String text) {
        if (text == null) return null;
        String act = matchStr(text, "\"action\"\\s*:\\s*\"([^\"]+)\"");
        if (act == null) return null;
        try {
            JSONObject obj = new JSONObject();
            obj.put("action", act);
            String tgt = matchStr(text, "\"target\"\\s*:\\s*\"([^\"]*)");
            String rsn = matchStr(text, "\"reason\"\\s*:\\s*\"([^\"]*)");
            String txt = matchStr(text, "\"text\"\\s*:\\s*\"([^\"]*)");
            String xs = matchStr(text, "\"x\"\\s*:\\s*(\\d+)");
            String ys = matchStr(text, "\"y\"\\s*:\\s*(\\d+)");
            if (tgt != null) obj.put("target", tgt);
            if (rsn != null) obj.put("reason", rsn);
            if (txt != null) obj.put("text", txt);
            if (xs != null) obj.put("x", Integer.parseInt(xs));
            if (ys != null) obj.put("y", Integer.parseInt(ys));
            if ("done".equals(act) || "wait".equals(act) || "back".equals(act) || "home".equals(act)
                    || (xs != null && ys != null) || txt != null) {
                return obj;
            }
        } catch (Exception ignored) {}
        return null;
    }

    private static String matchStr(String text, String regex) {
        Matcher m = Pattern.compile(regex).matcher(text);
        return m.find() ? m.group(1) : null;
    }
}
