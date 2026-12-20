package ru.neurorodion.altsvyaz;

import android.app.AlertDialog;
import android.content.Context;
import android.graphics.Typeface;
import android.view.View;
import android.widget.ArrayAdapter;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONObject;

/**
 * Вкладка «👤 Профиль»: @username, ссылка-приглашение, реферальные бонусы
 * и скрытая кнопка «👑 Панель создателя» (вход по OWNER_KEY).
 */
public class ProfilePanel extends BasePanel {

    private final Context appCtx;
    private final String userKey;
    private final String deviceFp;
    private LinearLayout infoArea;

    public ProfilePanel(Context context, String userKey, String deviceFp) {
        super(context);
        this.appCtx = context;
        this.userKey = userKey;
        this.deviceFp = deviceFp;
        build();
    }

    private void build() {
        ScrollView scroll = new ScrollView(ctx);
        LinearLayout inner = new LinearLayout(ctx);
        inner.setOrientation(LinearLayout.VERTICAL);

        TextView title = text("👤 Профиль", 22, 0xFFFFFFFF, true);
        inner.addView(title);

        infoArea = new LinearLayout(ctx);
        infoArea.setOrientation(LinearLayout.VERTICAL);
        inner.addView(infoArea);

        // Ссылка-приглашение
        TextView refTitle = text("🔗 Ссылка-приглашение", 15, 0xFFFFFFFF, true);
        inner.addView(refTitle);
        TextView ref = text(Prefs.username(appCtx).isEmpty() ? "Создайте @username" :
                "https://neurorodion.github.io/altsvyaz/?ref=" + Prefs.username(appCtx), 13, 0xFF64748B, false);
        inner.addView(ref);

        TextView refBonus = text("🎁 +25 ИИ-запросов вам за каждого приглашённого друга", 13, 0xFF94A3B8, false);
        inner.addView(refBonus);

        // 🛟 Поддержка и помощь
        TextView supportBtn = button("🛟 Поддержка и помощь", () -> openSupport());
        inner.addView(supportBtn);

        // 🔐 Подтверждение входа через MAX-бота (Альт ID, бесплатно вместо СМС)
        TextView authBtn = button("📲 Подтвердить вход через MAX", this::startMaxAuth);
        inner.addView(authBtn);

        // Панель создателя (скрытая, маленькая ссылка внизу)
        TextView owner = text("👑 Панель создателя", 13, 0xFF475569, false);
        owner.setTypeface(Typeface.DEFAULT_BOLD);
        owner.setPadding(dp(20), dp(30), dp(20), dp(10));
        owner.setOnClickListener(v -> showOwnerPrompt());
        inner.addView(owner);

        scroll.addView(inner, new LinearLayout.LayoutParams(W, LinearLayout.LayoutParams.WRAP_CONTENT));
        root.addView(scroll, params(1f));

        refresh();
    }

    private void refresh() {
        Net.get(appCtx, "/api/pro/status", (o, ok) -> {
            infoArea.removeAllViews();
            String uname = Prefs.username(appCtx);
            String display = Prefs.displayName(appCtx);
            boolean isPro = false;
            JSONObject pro = o.optJSONObject("pro");
            if (pro != null) isPro = Json.bool(pro, "is_pro");

            TextView unameTv = text("@" + (uname.isEmpty() ? "..." : uname) + (isPro ? "  👑" : ""),
                    20, isPro ? 0xFFFBBF24 : 0xFFFFFFFF, true);
            infoArea.addView(unameTv);

            TextView nameTv = text(display.isEmpty() ? "" : display, 15, 0xFF94A3B8, false);
            infoArea.addView(nameTv);

            // Лимиты
            Net.get(appCtx, "/api/limits", (o2, ok2) -> {
                if (ok2) {
                    JSONObject usage = o2.optJSONObject("usage");
                    if (usage != null) {
                        TextView lim = text(
                                "Свободные запросы: " + usage.optInt("bonus_requests", 0) +
                                " · Сегодня: " + usage.optInt("daily_requests", 0) +
                                " · Платн.: " + usage.optInt("paid_credits", 0),
                                14, 0xFF94A3B8, false);
                        infoArea.addView(lim);
                    }
                }
            });
        });
    }

    private void showOwnerPrompt() {
        final EditText input = new EditText(ctx);
        input.setHint("Мастер-ключ создателя");
        input.setInputType(android.text.InputType.TYPE_CLASS_TEXT | android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD);
        new AlertDialog.Builder(ctx)
                .setTitle("👑 Панель создателя")
                .setView(input)
                .setPositiveButton("Войти", (d, w) -> checkOwner(input.getText().toString().trim()))
                .setNegativeButton("Отмена", null)
                .show();
    }

    private String ownerKey = "";

    private void checkOwner(final String key) {
        Net.post(appCtx, "/api/set_owner_key", Json.makeBody("key", key), (o, ok) -> {
            if (ok) { ownerKey = key; openOwnerPanel(); }
            else Toast.makeText(appCtx, Json.safeGet(o, "error"), Toast.LENGTH_LONG).show();
        });
    }

    private void openOwnerPanel() {
        new AlertDialog.Builder(ctx)
                .setTitle("👑 Панель создателя")
                .setMessage("Вход выполнен. Доступна живая лента, модерация жалоб и обращения в поддержку.")
                .setPositiveButton("📩 Обращения в поддержку", (d, w) -> loadOwnerSupport())
                .setNeutralButton("📜 Активность / Модерация", (d, w) -> fetchActivity())
                .setNegativeButton("Закрыть", null)
                .show();
    }

    private void loadOwnerSupport() {
        StringBuilder sb = new StringBuilder();
        Net.getOwner(appCtx, "/api/admin/support/list", ownerKey, (o, ok) -> {
            if (!ok) { Toast.makeText(ctx, Json.safeGet(o, "error"), Toast.LENGTH_LONG).show(); return; }
            org.json.JSONArray arr = o.optJSONArray("tickets");
            if (arr == null || arr.length() == 0) {
                Toast.makeText(ctx, "Обращений пока нет", Toast.LENGTH_SHORT).show();
                return;
            }
            for (int i = 0; i < arr.length(); i++) {
                org.json.JSONObject t = arr.optJSONObject(i);
                sb.append("#").append(t.optLong("id", 0))
                  .append(" · ").append(Json.safeGet(t, "topic"))
                  .append(Json.bool(t, "answered") ? " ✅" : " ⏳").append("\n")
                  .append("@" ).append(Json.safeGet(t, "username"))
                  .append(": ").append(Json.safeGet(t, "display_name")).append("\n")
                  .append(Json.safeGet(t, "text")).append("\n");
                if (Json.bool(t, "answered")) {
                    sb.append("Ответ: ").append(Json.safeGet(t, "answer")).append("\n");
                }
                sb.append("—\n");
            }
            new AlertDialog.Builder(ctx)
                    .setTitle("📩 Обращения в поддержку")
                    .setMessage(sb.toString())
                    .setPositiveButton("Ответить в 1 клик", (d, w) -> replyOwnerTicket(arr))
                    .setNeutralButton("Закрыть", null)
                    .show();
        });
    }

    private void replyOwnerTicket(org.json.JSONArray arr) {
        // Найдём первое неотвеченное обращение для ответа.
        org.json.JSONObject target = null;
        for (int i = 0; i < arr.length(); i++) {
            org.json.JSONObject t = arr.optJSONObject(i);
            if (!Json.bool(t, "answered")) { target = t; break; }
        }
        if (target == null) {
            Toast.makeText(ctx, "Все обращения уже отвечены", Toast.LENGTH_SHORT).show();
            return;
        }
        final String ticketId = String.valueOf(target.optLong("id", 0));
        final EditText input = new EditText(ctx);
        input.setHint("Ответ создателя…");
        input.setHintTextColor(0xFF64748B);
        input.setTextColor(0xFFFFFFFF);
        input.setGravity(android.view.Gravity.TOP);
        input.setMaxLines(6);
        input.setBackgroundColor(0xFF16233D);
        input.setPadding(dp(12), dp(10), dp(12), dp(10));
        new AlertDialog.Builder(ctx)
                .setTitle("📩 Ответ на обращение #" + ticketId)
                .setMessage("@" + Json.safeGet(target, "username") + ": " + Json.safeGet(target, "text"))
                .setView(input)
                .setPositiveButton("Отправить", (d, w) -> {
                    String a = input.getText().toString().trim();
                    if (a.isEmpty()) { Toast.makeText(ctx, "Введите ответ", Toast.LENGTH_SHORT).show(); return; }
                    Net.postOwner(appCtx, "/api/admin/support/answer",
                            Json.makeBody2("ticket_id", ticketId, "answer", a), ownerKey, (o2, ok2) -> {
                                if (ok2) Toast.makeText(ctx, Json.safeGet(o2, "note"), Toast.LENGTH_LONG).show();
                                else Toast.makeText(ctx, Json.safeGet(o2, "error"), Toast.LENGTH_LONG).show();
                            });
                })
                .setNegativeButton("Отмена", null)
                .show();
    }

    private void fetchActivity() {
        Net.getOwner(appCtx, "/api/admin/activity?limit=20", ownerKey, (o, ok) -> {
            if (!ok) { Toast.makeText(appCtx, "Нет доступа", Toast.LENGTH_LONG).show(); return; }
            StringBuilder sb = new StringBuilder();
            org.json.JSONArray arr = o.optJSONArray("activity");
            if (arr != null) for (int i = 0; i < arr.length() && i < 20; i++) {
                JSONObject a = arr.optJSONObject(i);
                sb.append("· ").append(Json.safeGet(a, "event_type"))
                  .append("  @").append(Json.safeGet(a, "username"))
                  .append("  ").append(Json.safeGet(a, "detail")).append("\n");
            }
            new AlertDialog.Builder(ctx)
                    .setTitle("Живая активность")
                    .setMessage(sb.length() == 0 ? "Записей пока нет" : sb.toString())
                    .setPositiveButton("OK", null)
                    .show();
        });
    }

    @Override
    public View getView() { return root; }

    public void onResume() { refresh(); }

    // ---------- 🛟 Поддержка и помощь ----------
    private void openSupport() {
        new AlertDialog.Builder(ctx)
                .setTitle("🛟 Поддержка и помощь")
                .setMessage("Создатель отвечает в рабочее время. Хотите создать обращение или посмотреть ответы?")
                .setPositiveButton("Новое обращение", (d, w) -> openSupportForm())
                .setNeutralButton("История ответов", (d, w) -> loadSupportHistory())
                .setNegativeButton("Закрыть", null)
                .show();
    }

    private void openSupportForm() {
        LinearLayout box = new LinearLayout(ctx);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(dp(8), dp(4), dp(8), dp(4));

        TextView tTopic = text("Тема", 13, 0xFFFFFFFF, true);
        box.addView(tTopic);
        final Spinner topic = new Spinner(ctx);
        ArrayAdapter<String> adapter = new ArrayAdapter<>(ctx,
                android.R.layout.simple_spinner_item,
                new String[]{"Вопрос по приложению", "Проблема с подпиской PRO",
                        "Жалоба на пользователя", "Идея и предложение", "Другое"});
        adapter.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        topic.setAdapter(adapter);
        box.addView(topic);

        TextView tText = text("Текст обращения", 13, 0xFFFFFFFF, true);
        box.addView(tText);
        final EditText msg = new EditText(ctx);
        msg.setHint("Опишите, чем можем помочь…");
        msg.setHintTextColor(0xFF64748B);
        msg.setTextColor(0xFFFFFFFF);
        msg.setGravity(android.view.Gravity.TOP);
        msg.setMaxLines(7);
        msg.setBackgroundColor(0xFF16233D);
        msg.setPadding(dp(12), dp(10), dp(12), dp(10));
        box.addView(msg);

        new AlertDialog.Builder(ctx)
                .setTitle("🛟 Новое обращение")
                .setView(box)
                .setPositiveButton("Отправить", (d, w) -> {
                    String th = topic.getSelectedItem() == null ? "Другое" : topic.getSelectedItem().toString();
                    sendSupport(th, msg.getText().toString().trim());
                })
                .setNegativeButton("Отмена", null)
                .show();
    }

    private void sendSupport(final String topic, final String text) {
        if (text.isEmpty()) {
            Toast.makeText(ctx, "Введите текст обращения", Toast.LENGTH_SHORT).show();
            return;
        }
        Net.post(appCtx, "/api/support/send", Json.makeBody2("topic", topic, "text", text), (o, ok) -> {
            if (ok) {
                Toast.makeText(ctx, Json.safeGet(o, "note"), Toast.LENGTH_LONG).show();
                loadSupportHistory();
            } else {
                Toast.makeText(ctx, Json.safeGet(o, "error"), Toast.LENGTH_LONG).show();
            }
        });
    }

    private void loadSupportHistory() {
        Net.get(appCtx, "/api/support/history", (o, ok) -> {
            if (!ok) { Toast.makeText(ctx, "Ошибка загрузки", Toast.LENGTH_SHORT).show(); return; }
            org.json.JSONArray arr = o.optJSONArray("tickets");
            StringBuilder sb = new StringBuilder();
            if (arr != null) {
                for (int i = 0; i < arr.length(); i++) {
                    org.json.JSONObject t = arr.optJSONObject(i);
                    sb.append("• ").append(Json.safeGet(t, "topic")).append("\n")
                      .append("Вы: ").append(Json.safeGet(t, "text")).append("\n");
                    if (Json.bool(t, "answered")) {
                        sb.append("✅ Создатель: ").append(Json.safeGet(t, "answer")).append("\n");
                    } else {
                        sb.append("⏳ Ожидает ответа…\n");
                    }
                    sb.append("\n");
                }
            }
            new AlertDialog.Builder(ctx)
                    .setTitle("🛟 История ответов")
                    .setMessage(sb.length() == 0 ? "Пока нет обращений." : sb.toString())
                    .setPositiveButton("Закрыть", null)
                    .show();
        });
    }

    // ---------- 🔐 Подтверждение входа через MAX (Альт ID, бесплатно) ----------
    private void startMaxAuth() {
        Net.post(appCtx, "/api/auth/request", "{}", (o, ok) -> {
            if (!ok) { Toast.makeText(ctx, Json.safeGet(o, "error"), Toast.LENGTH_LONG).show(); return; }
            final String code = Json.safeGet(o, "code");
            final String maxLink = Json.safeGet(o, "max_link");
            new AlertDialog.Builder(ctx)
                    .setTitle("📲 Подтверждение через MAX")
                    .setMessage("1. Нажмите «Открыть MAX-бота», чтобы получить 4-значный код.\n"
                            + "2. Введите код ниже.\n\nКод: " + code + "\n(действует несколько минут)")
                    .setPositiveButton("Открыть MAX-бота", (d, w) -> openMaxLink(maxLink))
                    .setNeutralButton("Ввести код", (d, w) -> promptAuthCode())
                    .setNegativeButton("Отмена", null)
                    .show();
        });
    }

    private void openMaxLink(String maxLink) {
        try {
            ctx.startActivity(new android.content.Intent(android.content.Intent.ACTION_VIEW,
                    android.net.Uri.parse(maxLink)));
        } catch (Exception e) {
            Toast.makeText(ctx, "Не удалось открыть MAX: " + maxLink, Toast.LENGTH_LONG).show();
        }
    }

    private void promptAuthCode() {
        final EditText input = new EditText(ctx);
        input.setHint("4-значный код из MAX");
        input.setHintTextColor(0xFF64748B);
        input.setTextColor(0xFFFFFFFF);
        input.setInputType(android.text.InputType.TYPE_CLASS_NUMBER);
        input.setBackgroundColor(0xFF16233D);
        input.setPadding(dp(12), dp(10), dp(12), dp(10));
        new AlertDialog.Builder(ctx)
                .setTitle("🔐 Ввести код подтверждения")
                .setView(input)
                .setPositiveButton("Подтвердить", (d, w) -> confirmAuthCode(input.getText().toString().trim()))
                .setNegativeButton("Отмена", null)
                .show();
    }

    private void confirmAuthCode(final String code) {
        if (!code.matches("\\d{4}")) {
            Toast.makeText(ctx, "Код — ровно 4 цифры", Toast.LENGTH_SHORT).show();
            return;
        }
        Net.post(appCtx, "/api/auth/confirm", Json.makeBody("code", code), (o, ok) -> {
            if (ok) {
                Prefs.setAuthVerified(ctx, true);
                Toast.makeText(ctx, Json.safeGet(o, "note"), Toast.LENGTH_LONG).show();
            } else {
                Toast.makeText(ctx, Json.safeGet(o, "error"), Toast.LENGTH_LONG).show();
            }
        });
    }
}