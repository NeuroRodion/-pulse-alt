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
        root.setBackgroundColor(Ui.BG);
        root.setPadding(Ui.dp(ctx,20), Ui.dp(ctx,48), Ui.dp(ctx,20), Ui.dp(ctx,20));
        root.setGravity(android.view.Gravity.TOP);

        LinearLayout logoRow = Ui.row(ctx);
        TextView logoMark = new TextView(ctx);
        logoMark.setText("✦");
        logoMark.setTextSize(30);
        logoMark.setTextColor(Ui.GOLD);
        logoRow.addView(logoMark);
        logoMark.setPadding(0, 0, Ui.dp(ctx,8), 0);
        TextView brand = new TextView(ctx);
        brand.setText("АльтСвязь");
        brand.setTextSize(26);
        brand.setTextColor(Ui.TEXT1);
        brand.setTypeface(android.graphics.Typeface.DEFAULT_BOLD);
        logoRow.addView(brand);
        root.addView(logoRow);

        TextView sub = new TextView(ctx);
        sub.setText("Для использования АльтСвязь вам должно быть не менее 16 лет.");
        sub.setTextSize(15);
        sub.setTextColor(Ui.TEXT2);
        sub.setPadding(Ui.dp(ctx,2), Ui.dp(ctx,14), Ui.dp(ctx,2), Ui.dp(ctx,16));
        root.addView(sub);

        final android.widget.CheckBox ageBox = new android.widget.CheckBox(ctx);
        ageBox.setText("Мне исполнилось 16 лет");
        ageBox.setTextColor(Ui.TEXT1);
        ageBox.setTextSize(15);
        root.addView(ageBox);

        final android.widget.CheckBox agreeBox = new android.widget.CheckBox(ctx);
        agreeBox.setText("Я согласен(на) с Правилами и Политикой конфиденциальности");
        agreeBox.setTextColor(Ui.TEXT1);
        agreeBox.setTextSize(15);
        root.addView(agreeBox);

        TextView note = new TextView(ctx);
        note.setText("Рейтинг 16+ · Сообщество модерируется, жалобы обрабатываются создателем.");
        note.setTextSize(12);
        note.setTextColor(Ui.TEXT3);
        note.setPadding(Ui.dp(ctx,2), Ui.dp(ctx,10), Ui.dp(ctx,2), Ui.dp(ctx,8));
        root.addView(note);

        TextView go = Ui.pill(ctx, "✅ Подтвердить и продолжить", Ui.GOLD, Ui.INK, 999, 15, true);
        go.setClickable(true);
        LinearLayout.LayoutParams goLp = new LinearLayout.LayoutParams(W, H);
        goLp.setMargins(0, Ui.dp(ctx,10), 0, Ui.dp(ctx,10));
        go.setLayoutParams(goLp);
        go.setOnClickListener(v -> submit(ageBox, agreeBox));
        root.addView(go);

        TextView cancel = Ui.pill(ctx, "✕ Выйти", Ui.SURF2, Ui.TEXT2, 999, 15, true);
        LinearLayout.LayoutParams clp = new LinearLayout.LayoutParams(W, H);
        clp.setMargins(0, 0, 0, 0);
        cancel.setLayoutParams(clp);
        cancel.setOnClickListener(v -> {
            if (ctx instanceof android.app.Activity) {
                ((android.app.Activity) ctx).finish();
            }
        });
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