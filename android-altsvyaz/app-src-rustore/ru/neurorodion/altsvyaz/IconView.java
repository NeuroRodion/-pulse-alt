package ru.neurorodion.altsvyaz;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.Typeface;
import android.graphics.drawable.Drawable;
import android.view.View;

/**
 * Векторная иконка (Canvas/Paint) для нижней навигации «АльтСвязь».
 * Чистые линии вместо эмодзи: чат, ИИ, звёздочка PRO, настройки.
 */
public class IconView extends View {

    public static final int CHAT    = 0;
    public static final int AI      = 1;
    public static final int CROWN   = 2;
    public static final int SETTINGS= 3;
    public static final int SEARCH  = 4;

    private final Paint stroke = new Paint(Paint.ANTI_ALIAS_FLAG);
    private int type;

    public IconView(Context c, int type, int sizeDp) {
        super(c);
        this.type = type;
        int s = Ui.dp(c, sizeDp);
        setLayoutParams(new android.view.ViewGroup.LayoutParams(s, s));
        stroke.setStyle(Paint.Style.STROKE);
        stroke.setStrokeCap(Paint.Cap.ROUND);
        stroke.setStrokeJoin(Paint.Join.ROUND);
        stroke.setStrokeWidth(Ui.dp(c, (int) 2.2f));
        stroke.setColor(Ui.TEXT2);
    }

    public void setColor(int color) {
        stroke.setColor(color);
        invalidate();
    }

    public void setType(int t) {
        type = t;
        invalidate();
    }

    @Override
    protected void onDraw(Canvas c) {
        super.onDraw(c);
        float w = getWidth(), h = getHeight();
        float cx = w / 2f, cy = h / 2f, s = w / 2f;
        Path p = new Path();
        switch (type) {
            case CHAT: {
                float r = s * 0.72f;
                // пузырь сообщения
                p.moveTo(cx - r, cy - r * 0.55f);
                p.lineTo(cx - r, cy + r * 0.55f);
                p.lineTo(cx - r * 0.45f, cy + r * 0.55f);
                p.lineTo(cx - r * 0.15f, cy + r + 0f);
                p.lineTo(cx + r * 0.05f, cy + r * 0.55f);
                p.lineTo(cx + r, cy + r * 0.55f);
                p.lineTo(cx + r, cy - r * 0.55f);
                p.lineTo(cx - r, cy - r * 0.55f);
                p.close();
                c.drawPath(p, stroke);
                // точки
                float dot = s * 0.09f;
                for (int i = -1; i <= 1; i++) {
                    c.drawCircle(cx + i * s * 0.28f, cy, dot, stroke);
                }
                break;
            }
            case AI: {
                // звезда (искры) — 4-лучевая
                float big = s * 0.9f, small = s * 0.3f;
                p.moveTo(cx, cy - big);
                p.lineTo(cx + small, cy - small);
                p.lineTo(cx + big, cy);
                p.lineTo(cx + small, cy + small);
                p.lineTo(cx, cy + big);
                p.lineTo(cx - small, cy + small);
                p.lineTo(cx - big, cy);
                p.lineTo(cx - small, cy - small);
                p.close();
                c.drawPath(p, stroke);
                break;
            }
            case CROWN: {
                float w2 = s * 1.0f, mid = cy - s * 0.25f;
                p.moveTo(cx - w2, cy + s * 0.42f);
                p.lineTo(cx - w2, cy + s * 0.42f);
                // корона: три пика
                p.moveTo(cx - w2, cy + s * 0.4f);
                p.lineTo(cx - w2, mid);
                p.lineTo(cx - w2 * 0.4f, cy + s * 0.08f);
                p.lineTo(cx, cy - s * 0.28f);
                p.lineTo(cx + w2 * 0.4f, cy + s * 0.08f);
                p.lineTo(cx + w2, mid);
                p.lineTo(cx + w2, cy + s * 0.4f);
                p.lineTo(cx + w2, cy + s * 0.4f);
                c.drawPath(p, stroke);
                // нижняя линия
                c.drawLine(cx - w2, cy + s * 0.4f, cx + w2, cy + s * 0.4f, stroke);
                break;
            }
            case SETTINGS: {
                // шестерёнка: колесо + спицы
                float r = s * 0.72f;
                c.drawCircle(cx, cy, r * 0.55f, stroke);
                int spikes = 8;
                for (int i = 0; i < spikes; i++) {
                    double a = Math.toRadians(i * 360.0 / spikes);
                    float x1 = cx + (float) Math.cos(a) * r * 0.8f;
                    float y1 = cy + (float) Math.sin(a) * r * 0.8f;
                    float x2 = cx + (float) Math.cos(a) * r;
                    float y2 = cy + (float) Math.sin(a) * r;
                    c.drawLine(x1, y1, x2, y2, stroke);
                }
                c.drawCircle(cx, cy, r * 0.28f, stroke);
                break;
            }
            case SEARCH: {
                // лупа: окружность + ручка
                float r = s * 0.6f;
                c.drawCircle(cx - r * 0.28f, cy - r * 0.28f, r, stroke);
                float hx = cx - r * 0.28f + r * 0.7071f;
                float hy = cy - r * 0.28f + r * 0.7071f;
                c.drawLine(hx, hy, cx + r * 0.95f, cy + r * 0.95f, stroke);
                break;
            }
        }
    }
}