package ru.neurorodion.altsvyaz;

import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.widget.Toast;

import org.json.JSONObject;

/**
 * Оформление PRO через ЮKassa: POST /api/pro/pay, получаем confirmation_url
 * и открываем его во внешнем браузере. При RUSTORE_BUILD=true — не выполняется.
 */
public final class PayLauncher {
    private PayLauncher() {}

    public static void launchPro(final Context context, final String plan) {
        if (Config.RUSTORE_BUILD) {
            Toast.makeText(context, "Версия для RuStore не содержит оплат", Toast.LENGTH_SHORT).show();
            return;
        }
        final String username = Prefs.username(context);
        if (username.isEmpty()) {
            Toast.makeText(context, "Сначала создайте @username", Toast.LENGTH_SHORT).show();
            return;
        }
        Net.post(context, "/api/pro/pay",
                Json.makeBody2("username", username, "plan", plan),
                (o, ok) -> {
            if (!ok) {
                Toast.makeText(context, Json.safeGet(o, "error"), Toast.LENGTH_LONG).show();
                return;
            }
            String url = Json.safeGet(o, "url");
            if (url.isEmpty()) {
                Toast.makeText(context, "Не получена ссылка оплаты", Toast.LENGTH_SHORT).show();
                return;
            }
            try {
                context.startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
            } catch (Exception e) {
                Toast.makeText(context, "Не удалось открыть оплату", Toast.LENGTH_SHORT).show();
            }
        });
    }
}