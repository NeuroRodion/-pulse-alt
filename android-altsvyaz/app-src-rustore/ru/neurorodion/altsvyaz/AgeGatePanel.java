package ru.neurorodion.altsvyaz;

import android.content.Context;
import android.graphics.Typeface;
import android.view.View;
import android.view.ViewGroup;
import android.widget.CheckBox;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

/**
 * Экран при первом запуске: подтверждение возраста 16+ и согласие с
 * Правилами и Политикой конфиденциальности. Требование модерации RuStore.
 */
public class AgeGatePanel extends BasePanel {

    public interface DoneListener { void onDone(); }

    private final DoneListener doneListener;

    public AgeGatePanel(Context context, DoneListener listener) {
        super(context);
        this.doneListener = listener;
        build();
    }

    private void build() {
        root.setPadding(dp(20), dp(48), dp(20), dp(20));
        root.setGravity(android.view.Gravity.TOP);

        TextView top = new TextView(ctx);
        top.setTextSize(16);
        top.setTextColor(0xFFFBBF24);
        top.setTypeface(Typeface.DEFAULT_BOLD);
        top.setPadding(dp(20), dp(8), dp(20), dp(8));
        top.setText("AlтСвязь · 16+");
        root.addView(top);

        TextView logo = text("Подтверждение возраста", 26, 0xFFFFFFFF, true);
        root.addView(logo);

        TextView sub = text("Для использования АльтСвязь вам должно быть не менее 16 лет.",
                15, 0xFF94A3B8, false);
        root.addView(sub);

        final CheckBox ageBox = new CheckBox(ctx);
        ageBox.setText("Мне исполнилось 16 лет");
        ageBox.setTextColor(0xFFFFFFFF);
        ageBox.setTextSize(15);
        root.addView(ageBox);

        final CheckBox agreeBox = new CheckBox(ctx);
        agreeBox.setText("Я согласен(на) с Правилами и Политикой конфиденциальности");
        agreeBox.setTextColor(0xFFFFFFFF);
        agreeBox.setTextSize(15);
        root.addView(agreeBox);

        TextView note = text("Доступ для лиц младше 16 лет запрещён. Сообщество модерируется, жалобы обрабатываются создателем.",
                12, 0xFF64748B, false);
        root.addView(note);

        TextView go = button("✅ Подтвердить и продолжить", () -> submit(ageBox, agreeBox));
        root.addView(go);

        TextView cancel = button("✕ Выйти", () -> {
            if (ctx instanceof android.app.Activity) {
                ((android.app.Activity) ctx).finish();
            }
        });
        cancel.setBackgroundColor(0xFF16233D);
        cancel.setTextColor(0xFF94A3B8);
        root.addView(cancel);
    }

    private void submit(CheckBox ageBox, CheckBox agreeBox) {
        if (!ageBox.isChecked()) {
            Toast.makeText(ctx, "Подтвердите, что вам есть 16 лет", Toast.LENGTH_SHORT).show();
            return;
        }
        if (!agreeBox.isChecked()) {
            Toast.makeText(ctx, "Нужно согласие с Правилами и Политикой конфиденциальности", Toast.LENGTH_SHORT).show();
            return;
        }
        Prefs.setAgeOk(ctx, true);
        if (doneListener != null) doneListener.onDone();
    }
}