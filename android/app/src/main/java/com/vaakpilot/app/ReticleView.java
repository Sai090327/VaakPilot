package com.vaakpilot.app;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Path;
import android.view.View;

public class ReticleView extends View {
    private final Paint ringPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint corePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint linePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint chipBg = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint textPaint = new Paint(Paint.ANTI_ALIAS_FLAG);

    private boolean active = false;
    private boolean isDrag = false;
    private float x1, y1, x2, y2;
    private String label = "";

    public ReticleView(Context ctx) {
        super(ctx);
        float d = ctx.getResources().getDisplayMetrics().density;

        ringPaint.setStyle(Paint.Style.STROKE);
        ringPaint.setStrokeWidth(2.5f * d);
        ringPaint.setColor(Color.parseColor("#FF6B2C"));

        corePaint.setStyle(Paint.Style.FILL);
        corePaint.setColor(Color.parseColor("#E6FF6B2C"));

        linePaint.setStyle(Paint.Style.STROKE);
        linePaint.setStrokeWidth(3f * d);
        linePaint.setColor(Color.parseColor("#CCFF9C63"));
        linePaint.setStrokeCap(Paint.Cap.ROUND);

        chipBg.setStyle(Paint.Style.FILL);
        chipBg.setColor(Color.parseColor("#CC0A0D14"));

        textPaint.setColor(Color.WHITE);
        textPaint.setTextSize(12f * d);
        textPaint.setFakeBoldText(true);
    }

    public void showTarget(float sx1, float sy1, float sx2, float sy2, boolean drag, String lbl) {
        this.x1 = sx1;
        this.y1 = sy1;
        this.x2 = sx2;
        this.y2 = sy2;
        this.isDrag = drag;
        this.label = lbl == null ? "" : lbl;
        this.active = true;
        setVisibility(VISIBLE);
        invalidate();
    }

    public void hideTarget() {
        this.active = false;
        setVisibility(GONE);
        invalidate();
    }

    @Override
    protected void onDraw(Canvas c) {
        super.onDraw(c);
        if (!active) return;
        float d = getResources().getDisplayMetrics().density;
        float rOuter = 24f * d;
        float rInner = 6f * d;

        if (isDrag) {
            c.drawLine(x1, y1, x2, y2, linePaint);
            // Arrow head
            double ang = Math.atan2(y2 - y1, x2 - x1);
            float al = 14f * d;
            Path arrow = new Path();
            arrow.moveTo(x2, y2);
            arrow.lineTo((float) (x2 - al * Math.cos(ang - 0.5)), (float) (y2 - al * Math.sin(ang - 0.5)));
            arrow.moveTo(x2, y2);
            arrow.lineTo((float) (x2 - al * Math.cos(ang + 0.5)), (float) (y2 - al * Math.sin(ang + 0.5)));
            c.drawPath(arrow, linePaint);
            c.drawCircle(x2, y2, 16f * d, ringPaint);
        }

        // Crosshair
        c.drawCircle(x1, y1, rOuter, ringPaint);
        c.drawCircle(x1, y1, rInner, corePaint);
        float gap = 10f * d;
        float arm = 30f * d;
        c.drawLine(x1 - arm, y1, x1 - gap, y1, ringPaint);
        c.drawLine(x1 + gap, y1, x1 + arm, y1, ringPaint);
        c.drawLine(x1, y1 - arm, x1, y1 - gap, ringPaint);
        c.drawLine(x1, y1 + gap, x1, y1 + arm, ringPaint);

        if (!label.isEmpty()) {
            String txt = label.length() > 26 ? label.substring(0, 26) + "…" : label;
            float tw = textPaint.measureText(txt);
            float px = 10f * d;
            float py = 6f * d;
            float tx = Math.max(12f * d, Math.min(getWidth() - tw - px * 2 - 12f * d, x1 - tw / 2f));
            float ty = y1 - rOuter - 16f * d;
            if (ty < 36f * d) ty = y1 + rOuter + 30f * d;
            c.drawRoundRect(tx - px, ty - 14f * d - py / 2f, tx + tw + px, ty + py, 10f * d, 10f * d, chipBg);
            c.drawText(txt, tx, ty, textPaint);
        }
    }
}
