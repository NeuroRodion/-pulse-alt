package ru.neurorodion.altsvyaz;

import android.content.Context;
import android.graphics.Typeface;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONObject;

/**
 * Вкладка «PRO» (карточный стиль) — доступна только в версии с сайта
 * (RUSTORE_BUILD=false). Показывает статус (Базовый / PRO), преимущества
 * и кнопки оплаты через ЮKassa.
 *
 * В сборке RUSTORE_BUILD=true эта вкладка НЕ создаётся вовсе (см. MainActivity),
 * поэтому никаких упоминаний платных подписок в версии для RuStore нет.
 */
public class ProPanel extends BasePanel {

    private final Context appCtx;
    private LinearLayout statusArea;

    public ProPanel(Context context, String userKey, String deviceFp) {
        super(context);
        this.appCtx = context;
        build();
    }

    private void build() {
        root.setBackgroundColor(Ui.BG);
        root.addView(Ui.h1(ctx, "PRO"));

        // Статус-карточка
        LinearLayout statusCard = card();
        statusArea = new LinearLayout(ctx);
        statusArea.setOrientation(LinearLayout.VERTICAL);
        statusCard.addView(statusArea);
        root.addView(statusCard);

        // Преимущества — карточка-список
        LinearLayout perks = card();
        perks.addView(cardTitle("Преимущества PRO"));
        perks.addView(benefitRow("📍", "Золотой бейдж у @username в чатах"));
        perks.addView(benefitRow("🙈", "Режим «Невидимка»"));
        perks.addView(benefitRow("🚀", "Доступ к DeepSeek / Gemini"));
        root.addView(perks);

        // Кнопки оплаты только если НЕ RuStore
        if (!Config.RUSTORE_BUILD) {
            LinearLayout pay = card();
            pay.addView(cardTitle("Оформить PRO"));
            pay.addView(payButton("👑 Подключить PRO · 30 дней — 199 ₽",
                    () -> PayLauncher.launchPro(appCtx, "pro30")));
            pay.addView(payButton("🚀 ИИ-Максимум — 490 ₽",
                    () -> PayLauncher.launchPro(appCtx, "promax")));
            TextView note = new TextView(ctx);
            note.setText("Оплата через ЮKassa. После оплаты PRO активируется на вашем @username.");
            note.setTextSize(12);
            note.setTextColor(Ui.TEXT3);
            note.setGravity(Gravity.CENTER);
            note.setPadding(Ui.dp(ctx,14), Ui.dp(ctx,10), Ui.dp(ctx,14), Ui.dp(ctx,12));
            pay.addView(note);
            root.addView(pay);
        }

        refreshStatus();
    }

    private LinearLayout card() {
        LinearLayout card = new LinearLayout(ctx);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setBackground(Ui.round(ctx, Ui.SURF, 18));
        card.setElevation(Ui.dp(ctx,2));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(W, android.widget.LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.setMargins(Ui.dp(ctx,14), 0, Ui.dp(ctx,14), Ui.dp(ctx,14));
        card.setLayoutParams(lp);
        return card;
    }

    private TextView cardTitle(String s) {
        TextView t = new TextView(ctx);
        t.setText(s);
        t.setTextSize(15);
        t.setTextColor(Ui.TEXT1);
        t.setTypeface(Typeface.DEFAULT_BOLD);
        t.setPadding(Ui.dp(ctx,16), Ui.dp(ctx,12), Ui.dp(ctx,16), Ui.dp(ctx,2));
        return t;
    }

    private LinearLayout benefitRow(String emoji, String s) {
        LinearLayout row = Ui.row(ctx);
        row.setPadding(Ui.dp(ctx,16), Ui.dp(ctx,8), Ui.dp(ctx,16), Ui.dp(ctx,8));
        TextView em = new TextView(ctx);
        em.setText(emoji);
        em.setTextSize(17);
        row.addView(em);
        em.setPadding(0, 0, Ui.dp(ctx,10), 0);
        TextView t = new TextView(ctx);
        t.setText(s);
        t.setTextSize(14.5f);
        t.setTextColor(Ui.TEXT1);
        row.addView(t);
        return row;
    }

    private TextView payButton(String label, Runnable onTap) {
        TextView b = Ui.pill(ctx, label, Ui.GOLD, Ui.INK, 16, 14.5f, true);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.setMargins(Ui.dp(ctx,14), Ui.dp(ctx,8), Ui.dp(ctx,14), Ui.dp(ctx,4));
        b.setLayoutParams(lp);
        b.setOnClickListener(v -> onTap.run());
        return b;
    }

    @Override
    public View getView() { return root; }

    private void refreshStatus() {
        Net.get(appCtx, "/api/pro/status", (o, ok) -> {
            if (!ok) return;
            boolean isPro = false;
            JSONObject pro = o.optJSONObject("pro");
            if (pro != null) isPro = Json.bool(pro, "is_pro");
            statusArea.removeAllViews();
            String badge = isPro ? "👑 PRO активен" : "Базовый аккаунт";
            int color = isPro ? Ui.GOLD : Ui.TEXT2;
            TextView st = new TextView(ctx);
            st.setText(badge);
            st.setTextSize(18);
            st.setTextColor(color);
            st.setTypeface(Typeface.DEFAULT_BOLD);
            st.setPadding(Ui.dp(ctx,16), Ui.dp(ctx,14), Ui.dp(ctx,16), Ui.dp(ctx,2));
            statusArea.addView(st);
            String uname = Prefs.username(appCtx);
            TextView u = new TextView(ctx);
            u.setText("@" + (uname.isEmpty() ? "?" : uname));
            u.setTextSize(14);
            u.setTextColor(Ui.TEXT3);
            u.setPadding(Ui.dp(ctx,16), Ui.dp(ctx,0), Ui.dp(ctx,16), Ui.dp(ctx,14));
            statusArea.addView(u);
        });
    }

    public void onResume() {
        refreshStatus();
    }
}