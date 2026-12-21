package ru.neurorodion.altsvyaz;

import android.content.Context;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

/**
 * Дизайн-система «АльтСвязь»: палитра, карточки, градиентные аватарки,
 * скруглённые поля и пилюли. Весь UI собирается нативно (100% Java).
 */
public final class Ui {

    // Палитра
    public static final int BG        = 0xFF0B1220;   // фоновый сапфир
    public static final int BG_DEEP   = 0xFF090D1A;   // более тёмный
    public static final int SURF      = 0xFF101A2E;   // карточка
    public static final int SURF2     = 0xFF16233D;   // карточка светлее / поле
    public static final int SURF3     = 0xFF1E2D4F;   // ховер / активный слой
    public static final int SAPPHIRE  = 0xFF1E40AF;   // сапфировый
    public static final int SAPPHIRE_L= 0xFF3B82F6;   // сапфировый светлый
    public static final int CYAN      = 0xFF06B6D4;   // акцент 2
    public static final int GOLD      = 0xFFFBBF24;   // золото
    public static final int GOLD_D    = 0xFFF59E0B;   // золото тёмное
    public static final int WHITE     = 0xFFFFFFFF;
    public static final int TEXT1     = 0xFFE6F1FF;   // основной текст
    public static final int TEXT2     = 0xFF94A3B8;   // вторичный
    public static final int TEXT3     = 0xFF64748B;   // третичный
    public static final int INK       = 0xFF0B1220;   // текст на золотом

    private Ui() {}

    public static int dp(Context c, int v) {
        return Math.round(v * c.getResources().getDisplayMetrics().density);
    }

    /** Скруглённый прямоугольник (карточка/поле). */
    public static GradientDrawable round(Context c, int fill, int radiusDp) {
        GradientDrawable g = new GradientDrawable();
        if (fill != 0) g.setColor(fill);
        g.setCornerRadius(dp(c, radiusDp));
        return g;
    }

    /** Линейный градиент со скруглением. */
    public static GradientDrawable roundGradient(Context c, int colorA, int colorB, int radiusDp) {
        GradientDrawable g = new GradientDrawable(
                GradientDrawable.Orientation.TL_BR,
                new int[]{colorA, colorB});
        g.setCornerRadius(dp(c, radiusDp));
        return g;
    }

    /** Круглый градиент (аватар). */
    public static GradientDrawable circleGradient(int colorA, int colorB) {
        GradientDrawable g = new GradientDrawable(
                GradientDrawable.Orientation.TL_BR,
                new int[]{colorA, colorB});
        g.setShape(GradientDrawable.OVAL);
        return g;
    }

    /** Случайный, но стабильный цвет по строке (для аватаров @username). */
    public static int colorFor(String seed) {
        if (seed == null || seed.isEmpty()) seed = "alt";
        int[] pairs = {Ui.SAPPHIRE_L, Ui.CYAN, 0xFF8B5CF6, 0xFF06A7A0,
                0xFF0EA5E9, 0xFFF59E0B, 0xFFEC4899, 0xFF10B981, 0xFFF97316, 0xFF6366F1};
        int hash = seed.hashCode();
        if (hash == Integer.MIN_VALUE) hash = 0;
        int idx = Math.abs(hash % pairs.length);
        return pairs[idx];
    }

    /** Второй цвет градиента аватара (затемняем базовый). */
    public static int darken(int color) {
        return Color.rgb(
                (int) (Color.red(color) * 0.72f),
                (int) (Color.green(color) * 0.72f),
                (int) (Color.blue(color) * 0.82f));
    }

    /** Инициалы из имени/@username (макс 2 символа). */
    public static String initials(String name) {
        if (name == null || name.isEmpty()) return "?";
        String s = name.trim();
        if (s.startsWith("@")) s = s.substring(1);
        String[] parts = s.split("[\\s._-]+");
        if (parts.length >= 2 && !parts[0].isEmpty() && !parts[1].isEmpty()) {
            return (parts[0].charAt(0) + "" + parts[1].charAt(0)).toUpperCase();
        }
        if (!s.isEmpty()) {
            int len = Math.min(2, s.length());
            return s.substring(0, len).toUpperCase();
        }
        return "?";
    }

    // ---- Компоновщик ----

    /** Крупный заголовок раздела. */
    public static TextView h1(Context c, String text) {
        TextView tv = new TextView(c);
        tv.setText(text);
        tv.setTextSize(26);
        tv.setTextColor(Ui.TEXT1);
        tv.setTypeface(Typeface.DEFAULT_BOLD);
        tv.setIncludeFontPadding(false);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.setMargins(dp(c,18), dp(c,14), dp(c,18), dp(c,4));
        tv.setLayoutParams(lp);
        return tv;
    }

    /** Вертикальный контейнер. */
    public static LinearLayout col(Context c) {
        LinearLayout l = new LinearLayout(c);
        l.setOrientation(LinearLayout.VERTICAL);
        return l;
    }

    /** Горизонтальная строка. */
    public static LinearLayout row(Context c) {
        LinearLayout l = new LinearLayout(c);
        l.setOrientation(LinearLayout.HORIZONTAL);
        l.setGravity(Gravity.CENTER_VERTICAL);
        return l;
    }

    /** TextView-пилюля со скруглением. */
    public static TextView pill(Context c, String text, int bg, int fg, int radiusDp,
                                float sp, boolean bold) {
        TextView tv = new TextView(c);
        tv.setText(text);
        tv.setTextSize(sp);
        tv.setTextColor(fg);
        if (bold) tv.setTypeface(Typeface.DEFAULT_BOLD);
        tv.setGravity(Gravity.CENTER);
        tv.setBackground(round(c, bg, radiusDp));
        tv.setPadding(dp(c,16), dp(c,10), dp(c,16), dp(c,10));
        return tv;
    }

    /** Поле ввода овальной формы. */
    public static EditText edit(Context c, String hint, int radiusDp) {
        EditText et = new EditText(c);
        et.setHint(hint);
        et.setHintTextColor(Ui.TEXT3);
        et.setTextColor(Ui.TEXT1);
        et.setSingleLine(true);
        et.setBackground(round(c, Ui.SURF2, radiusDp));
        et.setPadding(dp(c,16), dp(c,12), dp(c,16), dp(c,12));
        return et;
    }

    /** Мягкая тень. */
    public static void shadow(View v, float dpElev) {
        v.setElevation(dpElev);
    }
}