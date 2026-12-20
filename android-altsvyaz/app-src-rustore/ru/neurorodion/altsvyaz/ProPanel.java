package ru.neurorodion.altsvyaz;

import android.content.Context;
import android.graphics.Typeface;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONObject;

/**
 * Вкладка «👑 PRO» (версия для RuStore): БЕЗ кнопок и ссылок оплаты.
 * Только статус и преимущества — для чистого прохождения модерации RuStore.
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
        TextView title = text("👑 PRO", 22, 0xFFFBBF24, true);
        root.addView(title);

        statusArea = new LinearLayout(ctx);
        statusArea.setOrientation(LinearLayout.VERTICAL);
        root.addView(statusArea);

        root.addView(benefit("📍 Золотой бейдж у @username в чатах"));
        root.addView(benefit("🙈 Режим «Невидимка»"));
        root.addView(benefit("🚀 Доступ к DeepSeek / Gemini"));
        root.addView(note("Статус PRO улучшает возможности приложения."));
    }

    private TextView benefit(String s) {
        return text("• " + s, 15, 0xE6F1FF, false);
    }

    private TextView note(String s) {
        return text(s, 12, 0xFF64748B, false);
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
            TextView st = text(isPro ? "👑 PRO активен" : "Базовый аккаунт",
                    18, isPro ? 0xFFFBBF24 : 0xFF94A3B8, true);
            statusArea.addView(st);
        });
    }

    public void onResume() {
        refreshStatus();
    }
}