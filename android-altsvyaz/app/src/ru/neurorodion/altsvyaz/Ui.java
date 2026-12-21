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

    // Палитра — строгий светлый мессенджерный стиль (Telegram / Truba / MAX)
    public static final int BG        = 0xFFF3F4F6;   // светлый системный фон списков/настроек
    public static final int BG_DEEP   = 0xFFF3F4F6;   // фон сплэша/статус-бара
    public static final int SURF      = 0xFFFFFFFF;   // карточка / нижняя панель — белые
    public static final int SURF2     = 0xFFFFFFFF;   // карточка светлее / поле ввода — белые
    public static final int SURF3     = 0xFFF3F4F6;   // ховер / активный слой — светло-серый
    public static final int SAPPHIRE  = 0xFF2563EB;   // основной мессенджерный синий
    public static final int SAPPHIRE_L= 0xFF3B82F6;   // синий светлее
    public static final int CYAN      = 0xFF1D4ED8;   // синий для глубоких градиентов
    public static final int GOLD      = 0xFF2563EB;   // акцент (кнопки, активные вкладки) — синий
    public static final int GOLD_D    = 0xFF1D4ED8;   // акцент тёмный
    public static final int WHITE     = 0xFFFFFFFF;
    public static final int TEXT1     = 0xFF111827;   // основной текст — тёмный читаемый
    public static final int TEXT2     = 0xFF6B7280;   // вторичный / неактивная вкладка
    public static final int TEXT3     = 0xFF9CA3AF;   // третичный / hint
    public static final int INK       = 0xFFFFFFFF;   // текст на синих кнопках — белый
    // Облегчённые синие пузыри исходящих
    public static final int BUBBLE_OUT= 0xFF2563EB;   // исходящее сообщение — синий
    public static final int BUBBLE_IN  = 0xFFFFFFFF;  // входящее сообщение — белая карточка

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