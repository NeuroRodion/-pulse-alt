package ru.neurorodion.altsvyaz;

import android.content.Context;
import android.content.Intent;
import android.graphics.Typeface;
import android.net.Uri;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONObject;

/**
 * Вкладка «👑 PRO»: статус (Базовый / PRO), преимущества и оформление.
 *
 * В сборке RUSTORE_BUILD=true любые кнопки и ссылки оплаты полностью скрыты
 * (чистая бесплатная версия для модерации RuStore).
 */
public class ProPanel extends BasePanel {

    private final Context appCtx;
    private final String userKey;
    private final String deviceFp;
    private LinearLayout statusArea;

    public ProPanel(Context context, String userKey, String deviceFp) {
        super(context);
        this.appCtx = context;
        this.userKey = userKey;
        this.deviceFp = deviceFp;
        build();
    }

    private void build() {
        TextView title = text("👑 PRO", 22, 0xFFFBBF24, true);
        root.addView(title);

        statusArea = new LinearLayout(ctx);
        statusArea.setOrientation(LinearLayout.VERTICAL);
        root.addView(statusArea);

        // Преимущества
        root.addView(benefit("📍 Золотой бейдж у @username в чатах"));
        root.addView(benefit("🙈 Режим «Невидимка»"));
        root.addView(benefit("🚀 Доступ к DeepSeek / Gemini"));

        // Кнопки оплаты только если НЕ RuStore
        if (!Config.RUSTORE_BUILD) {
            root.addView(payButton("👑 Подключить PRO · 30 дней — 199 ₽", () -> PayLauncher.launchPro(appCtx, "pro30")));
            root.addView(payButton("🚀 ИИ-Максимум — 490 ₽", () -> PayLauncher.launchPro(appCtx, "promax")));
            root.addView(note("Оплата через ЮKassa. После оплаты PRO активируется на вашем @username."));
        } else {
            root.addView(benefit("💎 PRO бонус уже активен в тестовом режиме"));
        }
    }

    private TextView benefit(String s) {
        TextView tv = text("• " + s, 15, 0xE6F1FF, false);
        return tv;
    }

    private TextView payButton(String label, Runnable onTap) {
        TextView b = new TextView(ctx);
        b.setText(label);
        b.setTextSize(15);
        b.setTypeface(Typeface.DEFAULT_BOLD);
        b.setTextColor(0xFF0B1220);
        b.setBackgroundColor(0xFFFBBF24);
        b.setPadding(dp(16), dp(14), dp(16), dp(14));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(W, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.setMargins(dp(20), dp(10), dp(20), dp(4));
        b.setLayoutParams(lp);
        b.setOnClickListener(v -> onTap.run());
        return b;
    }

    private TextView note(String s) {
        TextView tv = text(s, 12, 0xFF64748B, false);
        return tv;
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
            int color = isPro ? 0xFFFBBF24 : 0xFF94A3B8;
            TextView st = text(badge, 18, color, true);
            statusArea.addView(st);
            String uname = Prefs.username(appCtx);
            TextView u = text("@" + (uname.isEmpty() ? "?" : uname), 14, 0xFF64748B, false);
            statusArea.addView(u);
        });
    }

    public void onResume() {
        refreshStatus();
    }
}