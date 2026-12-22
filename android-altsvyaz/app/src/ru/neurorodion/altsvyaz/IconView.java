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
    public static final int INFO    = 5;
    public static final int HELP    = 6;
    public static final int SHIELD  = 7;
    public static final int LOGOUT  = 8;
    public static final int CAMERA  = 9;
    public static final int PENCIL  = 10;
    public static final int NEWSCAPE= 11;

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
            case INFO: {
                // круг с буквой i
                float r = s * 0.75f;
                c.drawCircle(cx, cy, r, stroke);
                c.drawCircle(cx, cy - r * 0.35f, s * 0.09f, stroke);
                c.drawLine(cx, cy - r * 0.15f, cx, cy + r * 0.5f, stroke);
                break;
            }
            case HELP: {
                // знак вопроса
                float r = s * 0.72f;
                c.drawCircle(cx, cy, r, stroke);
                c.drawLine(cx - r * 0.4f, cy - r * 0.2f, cx - r * 0.15f, cy - r * 0.5f, stroke);
                c.drawArc(cx - r * 0.35f, cy - r * 0.85f, cx + r * 0.5f, cy + r * 0.05f, 0, 300, false, stroke);
                c.drawLine(cx, cy + r * 0.3f, cx, cy + r * 0.5f, stroke);
                break;
            }
            case SHIELD: {
                // щит с галочкой
                float r = s * 0.8f;
                Path sh = new Path();
                sh.moveTo(cx - r * 0.7f, cy - r * 0.7f);
                sh.lineTo(cx - r * 0.35f, cy - r * 0.7f);
                sh.lineTo(cx, cy - r);
                sh.lineTo(cx + r * 0.35f, cy - r * 0.7f);
                sh.lineTo(cx + r * 0.7f, cy - r * 0.7f);
                sh.lineTo(cx + r * 0.7f, cy + r * 0.1f);
                sh.lineTo(cx, cy + r * 0.8f);
                sh.lineTo(cx - r * 0.7f, cy + r * 0.1f);
                sh.close();
                c.drawPath(sh, stroke);
                c.drawLine(cx - r * 0.32f, cy - r * 0.1f, cx - r * 0.05f, cy + r * 0.18f, stroke);
                c.drawLine(cx - r * 0.05f, cy + r * 0.18f, cx + r * 0.38f, cy - r * 0.22f, stroke);
                break;
            }
            case LOGOUT: {
                // дверь со стрелкой наружу
                float r = s * 0.8f;
                c.drawRoundRect(cx - r * 0.7f, cy - r * 0.8f, cx + r * 0.5f, cy + r * 0.8f,
                        s * 0.12f, s * 0.12f, stroke);
                c.drawCircle(cx - r * 0.18f, cy, s * 0.1f, stroke);
                float ax = cx + r * 0.15f;
                c.drawLine(ax, cy - r * 0.45f, cx + r * 0.7f, cy, stroke);
                c.drawLine(ax, cy + r * 0.45f, cx + r * 0.7f, cy, stroke);
                c.drawLine(cx + r * 0.7f, cy, cx + r * 1.05f, cy, stroke);
                break;
            }
            case NEWSCAPE: {
                // газета/канал: прямоугольник с полосой и строками
                float w2 = s * 0.85f, h2 = s * 0.72f;
                c.drawRoundRect(cx - w2, cy - h2 * 0.78f, cx + w2, cy + h2 * 0.78f,
                        s * 0.1f, s * 0.1f, stroke);
                c.drawLine(cx - w2 * 0.55f, cy - h2 * 0.35f, cx + w2 * 0.55f, cy - h2 * 0.35f, stroke);
                c.drawLine(cx - w2 * 0.55f, cy + h2 * 0.02f, cx + w2 * 0.55f, cy + h2 * 0.02f, stroke);
                c.drawLine(cx - w2 * 0.55f, cy + h2 * 0.38f, cx + w2 * 0.05f, cy + h2 * 0.38f, stroke);
                break;
            }
            case PENCIL: {
                // карандаш в квадрате (создание)
                float r = s * 0.82f;
                c.drawRoundRect(cx - r * 0.92f, cy - r * 0.92f, cx + r * 0.92f, cy + r * 0.92f,
                        s * 0.18f, s * 0.18f, stroke);
                // карандаш (диагональный)
                Path pencil = new Path();
                float px = cx - r * 0.28f, py = cy + r * 0.28f;
                float ex = cx + r * 0.34f, ey = cy - r * 0.34f;
                pencil.moveTo(px - r * 0.18f, py + r * 0.18f);
                pencil.lineTo(ex - r * 0.06f, ey + r * 0.06f);
                pencil.lineTo(ex + r * 0.06f, ey - r * 0.06f);
                pencil.lineTo(px + r * 0.18f, py - r * 0.18f);
                pencil.close();
                c.drawPath(pencil, stroke);
                c.drawLine(ex - r * 0.28f, ey + r * 0.28f, ex + r * 0.02f, ey - r * 0.02f, stroke);
                break;
            }
            case CAMERA: {
                // фотоаппарат
                float r = s * 0.72f;
                c.drawRoundRect(cx - r, cy - r * 0.62f, cx + r, cy + r * 0.62f,
                        s * 0.1f, s * 0.1f, stroke);
                c.drawRect(cx - r * 0.32f, cy - r * 0.95f, cx + r * 0.32f, cy - r * 0.5f, stroke);
                c.drawCircle(cx, cy + r * 0.1f, r * 0.34f, stroke);
                break;
            }
        }
    }
}