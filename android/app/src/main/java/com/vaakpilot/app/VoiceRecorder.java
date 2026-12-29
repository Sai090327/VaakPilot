package com.vaakpilot.app;

import android.media.AudioFormat;
import android.media.AudioRecord;
import android.media.MediaRecorder;

import java.io.ByteArrayOutputStream;
import java.util.concurrent.atomic.AtomicBoolean;

public final class VoiceRecorder {
    public static final int SAMPLE_RATE = 16000;
    private final AtomicBoolean cancelled = new AtomicBoolean(false);
    private final AtomicBoolean forceStop = new AtomicBoolean(false);

    public void stopAndSubmit() {
        forceStop.set(true);
    }

    public void cancel() {
        cancelled.set(true);
        forceStop.set(true);
    }

    public interface StatusCallback {
        void onStatus(String msg);
    }

    /**
     * Records 16kHz mono PCM16 with auto-stop VAD (same calibrated threshold strategy as desktop agent.py).
     * Returns WAV bytes, or null if cancelled or no speech detected.
     */
    public byte[] recordWav(StatusCallback cb) throws SecurityException {
        cancelled.set(false);
        forceStop.set(false);

        int minBuf = AudioRecord.getMinBufferSize(
                SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT
        );
        int bufBytes = Math.max(minBuf, SAMPLE_RATE / 5 * 2); // ~100ms+

        AudioRecord rec = new AudioRecord(
                MediaRecorder.AudioSource.MIC,
                SAMPLE_RATE,
                AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT,
                bufBytes
        );
        if (rec.getState() != AudioRecord.STATE_INITIALIZED) {
            rec.release();
            return null;
        }

        ByteArrayOutputStream pcm = new ByteArrayOutputStream();
        byte[] chunk = new byte[1600 * 2]; // 100ms frames
        boolean heardSpeech = false;
        double noiseFloor = 180.0;
        long startMs = System.currentTimeMillis();
        long lastLoudMs = startMs;
        int frames = 0;

        try {
            rec.startRecording();
            if (cb != null) cb.onStatus("Listening... speak now");

            while (!cancelled.get()) {
                int n = rec.read(chunk, 0, chunk.length);
                if (n <= 0) continue;
                pcm.write(chunk, 0, n);
                double rms = computeRms(chunk, n);
                frames++;

                if (frames <= 4) {
                    noiseFloor = (noiseFloor * 0.5) + (rms * 0.5);
                }
                double thresh = Math.min(2200.0, Math.max(420.0, noiseFloor * 1.45 + 200.0));
                long now = System.currentTimeMillis();

                if (rms > thresh) {
                    if (!heardSpeech && cb != null) cb.onStatus("Hearing you...");
                    heardSpeech = true;
                    lastLoudMs = now;
                }

                if (forceStop.get()) break;
                if (heardSpeech && (now - lastLoudMs) > 1300) break;
                if (!heardSpeech && (now - startMs) > 7000) break;
                if ((now - startMs) > 16000) break;
            }
        } finally {
            try { rec.stop(); } catch (Exception ignored) {}
            rec.release();
        }

        if (cancelled.get() || !heardSpeech || pcm.size() < SAMPLE_RATE / 4) {
            return null;
        }
        return wrapWav(pcm.toByteArray(), SAMPLE_RATE);
    }

    private static double computeRms(byte[] buf, int len) {
        int samples = len / 2;
        if (samples == 0) return 0;
        double sum = 0;
        for (int i = 0; i + 1 < len; i += 2) {
            short s = (short) ((buf[i] & 0xFF) | (buf[i + 1] << 8));
            sum += (double) s * s;
        }
        return Math.sqrt(sum / samples);
    }

    private static byte[] wrapWav(byte[] pcm, int rate) {
        int dataLen = pcm.length;
        int totalLen = dataLen + 36;
        byte[] header = new byte[44];
        header[0] = 'R'; header[1] = 'I'; header[2] = 'F'; header[3] = 'F';
        writeIntLE(header, 4, totalLen);
        header[8] = 'W'; header[9] = 'A'; header[10] = 'V'; header[11] = 'E';
        header[12] = 'f'; header[13] = 'm'; header[14] = 't'; header[15] = ' ';
        writeIntLE(header, 16, 16);
        writeShortLE(header, 20, (short) 1); // PCM
        writeShortLE(header, 22, (short) 1); // mono
        writeIntLE(header, 24, rate);
        writeIntLE(header, 28, rate * 2);
        writeShortLE(header, 32, (short) 2);
        writeShortLE(header, 34, (short) 16);
        header[36] = 'd'; header[37] = 'a'; header[38] = 't'; header[39] = 'a';
        writeIntLE(header, 40, dataLen);

        byte[] wav = new byte[44 + dataLen];
        System.arraycopy(header, 0, wav, 0, 44);
        System.arraycopy(pcm, 0, wav, 44, dataLen);
        return wav;
    }

    private static void writeIntLE(byte[] out, int off, int v) {
        out[off] = (byte) (v & 0xFF);
        out[off + 1] = (byte) ((v >> 8) & 0xFF);
        out[off + 2] = (byte) ((v >> 16) & 0xFF);
        out[off + 3] = (byte) ((v >> 24) & 0xFF);
    }

    private static void writeShortLE(byte[] out, int off, short v) {
        out[off] = (byte) (v & 0xFF);
        out[off + 1] = (byte) ((v >> 8) & 0xFF);
    }
}
