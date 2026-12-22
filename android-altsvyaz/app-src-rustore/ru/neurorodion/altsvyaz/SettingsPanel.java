package ru.neurorodion.altsvyaz;

import android.app.AlertDialog;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.graphics.Typeface;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ArrayAdapter;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONObject;

/**
 * Вкладка «Настройки» (карточный стиль, как в Truba):
 * сверху — крупный градиентный аватар с инициалами, имя, сине-голубая капсула
 * @username и кнопка копирования ссылки-приглашения.
 * Ниже — сгруппированные скруглённые блоки-карточки меню со стрелочками ›:
 *   ⚡ Лимиты и статус профиля · 📲 Подтвердить вход через MAX
 *   🛟 Сообщить о проблеме (Поддержка) · ℹ️ О приложении (16+ · правила и политика)
 *   👑 Панель создателя
 */
public class SettingsPanel extends BasePanel {

    private final Context appCtx;
    private final String userKey;
    private final String deviceFp;
    private LinearLayout infoArea;
    private LinearLayout limitArea;
    private TextView usernameCapsule;
    private TextView displayNameTv;
    private TextView avatar;   // круглый градиентный аватар с инициалами

    public SettingsPanel(Context context, String userKey, String deviceFp) {
        super(context);
        this.appCtx = context;
        this.userKey = userKey;
        this.deviceFp = deviceFp;
        build();
    }

    @Override
    public View getView() { return root; }

    private void build() {
        root.removeAllViews();
        ScrollView scroll = new ScrollView(ctx);
        scroll.setFillViewport(true);
        LinearLayout inner = new LinearLayout(ctx);
        inner.setOrientation(LinearLayout.VERTICAL);
        inner.setPadding(Ui.dp(ctx,16), Ui.dp(ctx,14), Ui.dp(ctx,16), Ui.dp(ctx,24));

        // ---- Шапка профиля ----
        LinearLayout header = Ui.col(ctx);
        header.setGravity(Gravity.CENTER_HORIZONTAL);
        header.setPadding(0, 0, 0, Ui.dp(ctx,18));

        // Крупный круглый градиентный аватар (84dp) с инициалами
        avatar = new TextView(ctx);
        avatar.setTextSize(32);
        avatar.setTextColor(Ui.WHITE);
        avatar.setTypeface(Typeface.DEFAULT_BOLD);
        avatar.setGravity(Gravity.CENTER);
        int avSz = Ui.dp(ctx, 84);
        avatar.setLayoutParams(new LinearLayout.LayoutParams(avSz, avSz));
        header.addView(avatar);

        // имя
        displayNameTv = new TextView(ctx);
        displayNameTv.setTextSize(21);
        displayNameTv.setTextColor(Ui.TEXT1);
        displayNameTv.setTypeface(Typeface.DEFAULT_BOLD);
        displayNameTv.setGravity(Gravity.CENTER);
        displayNameTv.setPadding(0, Ui.dp(ctx,10), 0, 0);
        header.addView(displayNameTv);

        // сине-голубая капсула @username
        usernameCapsule = new TextView(ctx);
        usernameCapsule.setTextSize(13);
        usernameCapsule.setTypeface(Typeface.DEFAULT_BOLD);
        usernameCapsule.setTextColor(Ui.WHITE);
        usernameCapsule.setGravity(Gravity.CENTER);
        usernameCapsule.setBackground(Ui.roundGradient(ctx, Ui.SAPPHIRE, Ui.CYAN, 999));
        usernameCapsule.setPadding(Ui.dp(ctx,18), Ui.dp(ctx,8), Ui.dp(ctx,18), Ui.dp(ctx,8));
        LinearLayout.LayoutParams capLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        capLp.setMargins(0, Ui.dp(ctx,10), 0, Ui.dp(ctx,12));
        header.addView(usernameCapsule, capLp);

        // кнопка копирования ссылки-приглашения
        TextView copyBtn = Ui.pill(ctx, "🔗 Копировать ссылку-приглашение",
                Ui.SURF2, Ui.TEXT1, 999, 13, true);
        copyBtn.setOnClickListener(v -> copyInvite());
        LinearLayout.LayoutParams copyLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        copyLp.setMargins(0, 0, 0, Ui.dp(ctx,6));
        header.addView(copyBtn, copyLp);
        inner.addView(header);

        // ---- Карточка 1: Лимиты + Подтверждение MAX ----
        LinearLayout card1 = card();
        card1.addView(cardTitle("⚡ Лимиты и статус профиля"));
        limitArea = new LinearLayout(ctx);
        limitArea.setOrientation(LinearLayout.VERTICAL);
        card1.addView(limitArea);
        inner.addView(card1);

        card1 = card();
        card1.addView(cardRow("📲 Подтвердить вход через MAX",
                "защита аккаунта / Альт ID", this::startMaxAuth));
        inner.addView(card1);

        // ---- Карточка: Безопасность диалога (Security Fingerprint) ----
        LinearLayout secCard = card();
        secCard.addView(cardRow("🔒 Код безопасности диалога",
                "8-значный отпечаток против подмены собеседника", this::showSecurityFingerprint));
        inner.addView(secCard);

        // ---- Карточка 2: Поддержка + О приложении ----
        LinearLayout card2 = card();
        card2.addView(cardRow("🛟 Сообщить о проблеме",
                "Поддержка и помощь", this::openSupport));
        inner.addView(card2);

        card2 = card();
        card2.addView(cardRow("ℹ️ О приложении АльтСвязь",
                "16+ · Правила и политика", this::openAbout));
        inner.addView(card2);

        // ---- Карточка 3: Панель создателя ----
        // ---- Карточка: Показывать заряд батареи собеседникам ----
        card2 = card();
        card2.addView(cardRow("🔋 Показывать заряд батареи собеседникам",
                "Собеседники видят ваш оставшийся заряд в шапке диалога", new Runnable() {
                    @Override public void run() { toggleBattery(); }
                }));
        inner.addView(card2);

        LinearLayout card3 = card();
        card3.addView(cardRow("👑 Панель создателя",
                "вход по мастер-ключу", this::showOwnerPrompt));
        inner.addView(card3);

        // ---- Выход из аккаунта ----
        LinearLayout logoutCard = card();
        TextView logoutBtn = new TextView(ctx);
        logoutBtn.setText("Выйти из аккаунта");
        logoutBtn.setTextSize(15);
        logoutBtn.setTypeface(Typeface.DEFAULT_BOLD);
        logoutBtn.setTextColor(0xFFDC2626);
        logoutBtn.setGravity(Gravity.CENTER);
        logoutBtn.setPadding(Ui.dp(ctx,16), Ui.dp(ctx,15), Ui.dp(ctx,16), Ui.dp(ctx,15));
        logoutBtn.setClickable(true);
        logoutBtn.setOnClickListener(v -> confirmLogout());
        logoutCard.addView(logoutBtn);
        inner.addView(logoutCard);

        scroll.addView(inner, new LinearLayout.LayoutParams(W, LinearLayout.LayoutParams.WRAP_CONTENT));
        root.addView(scroll, params(1f));

        refresh();
    }

    private LinearLayout card() {
        LinearLayout card = new LinearLayout(ctx);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setBackground(Ui.round(ctx, Ui.SURF, 18));
        card.setElevation(Ui.dp(ctx,2));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(W, H);
        lp.setMargins(0, 0, 0, Ui.dp(ctx,14));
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

    private LinearLayout cardRow(String label, String sub, Runnable onTap) {
        LinearLayout row = Ui.row(ctx);
        row.setPadding(Ui.dp(ctx,16), Ui.dp(ctx,13), Ui.dp(ctx,14), Ui.dp(ctx,13));
        row.setClickable(true);
        row.setOnClickListener(v -> { if (onTap != null) onTap.run(); });

        LinearLayout txt = Ui.col(ctx);
        TextView l = new TextView(ctx);
        l.setText(label);
        l.setTextSize(15);
        l.setTextColor(Ui.TEXT1);
        txt.addView(l);
        if (sub != null && !sub.isEmpty()) {
            TextView s = new TextView(ctx);
            s.setText(sub);
            s.setTextSize(12);
            s.setTextColor(Ui.TEXT3);
            txt.addView(s);
        }
        row.addView(txt, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        TextView arrow = new TextView(ctx);
        arrow.setText("›");
        arrow.setTextSize(24);
        arrow.setTextColor(Ui.TEXT2);
        arrow.setGravity(Gravity.CENTER);
        row.addView(arrow, new LinearLayout.LayoutParams(
                Ui.dp(ctx,24), ViewGroup.LayoutParams.WRAP_CONTENT));
        return row;
    }

    private void toggleBattery() {
        boolean now = !Prefs.showBattery(appCtx);
        Prefs.setShowBattery(appCtx, now);
        Toast.makeText(appCtx, now ? "Заряд будет показываться собеседникам" : "Заряд скрыт", Toast.LENGTH_SHORT).show();
    }


    // ---------- refresh ----------
    private void refresh() {
        String uname = Prefs.username(appCtx);
        String display = Prefs.displayName(appCtx);

        // Аватар-инициалы
        String initStr = Ui.initials(uname.isEmpty() ? (display.isEmpty() ? "" : display) : uname);
        if (avatar != null) {
            int base = Ui.colorFor(uname);
            avatar.setBackground(Ui.circleGradient(base, Ui.darken(base)));
            avatar.setText(initStr);
        }
        displayNameTv.setText(display.isEmpty() ? ("@" + uname) : display);
        usernameCapsule.setText("@" + (uname.isEmpty() ? "..." : uname));

        // Лимиты и статус профиля
        if (Config.RUSTORE_BUILD) {
            // RuStore: нейтральный статус без упоминаний PRO и оплат —
            // «Стандарт» / «Расширенный» по полю is_pro с сервера, без кнопок и цен.
            limitArea.removeAllViews();
            Net.get(appCtx, "/api/pro/status", (o, ok) -> {
                boolean isPro = false;
                JSONObject pro = o.optJSONObject("pro");
                if (pro != null) isPro = Json.bool(pro, "is_pro");
                TextView st = new TextView(ctx);
                st.setText(isPro ? "Статус: Расширенный" : "Статус: Стандарт");
                st.setTextSize(14);
                st.setTextColor(isPro ? Ui.GOLD : Ui.TEXT2);
                st.setPadding(Ui.dp(ctx,16), Ui.dp(ctx,4), Ui.dp(ctx,16), Ui.dp(ctx,2));
                limitArea.addView(st);

                Net.get(appCtx, "/api/limits", (o2, ok2) -> {
                    if (ok2) {
                        JSONObject usage = o2.optJSONObject("usage");
                        if (usage != null) {
                            TextView lim = new TextView(ctx);
                            lim.setText(
                                    "Свободные запросы: " + usage.optInt("bonus_requests", 0) +
                                    "  ·  Сегодня: " + usage.optInt("daily_requests", 0));
                            lim.setTextSize(12.5f);
                            lim.setTextColor(Ui.TEXT3);
                            lim.setPadding(Ui.dp(ctx,16), Ui.dp(ctx,6), Ui.dp(ctx,16), Ui.dp(ctx,12));
                            limitArea.addView(lim);
                        }
                    }
                });
            });
            return;
        }

        // Сборка с сайта: полный статус профиля (включая PRO)
        Net.get(appCtx, "/api/pro/status", (o, ok) -> {
            boolean isPro = false;
            JSONObject pro = o.optJSONObject("pro");
            if (pro != null) isPro = Json.bool(pro, "is_pro");
            limitArea.removeAllViews();
            TextView st = new TextView(ctx);
            st.setText(isPro ? "👑 PRO активен" : "Базовый аккаунт");
            st.setTextSize(14);
            st.setTextColor(isPro ? Ui.GOLD : Ui.TEXT2);
            st.setPadding(Ui.dp(ctx,16), Ui.dp(ctx,4), Ui.dp(ctx,16), Ui.dp(ctx,2));
            limitArea.addView(st);

            Net.get(appCtx, "/api/limits", (o2, ok2) -> {
                if (ok2) {
                    JSONObject usage = o2.optJSONObject("usage");
                    if (usage != null) {
                        TextView lim = new TextView(ctx);
                        lim.setText(
                                "Свободные: " + usage.optInt("bonus_requests", 0) +
                                "  ·  Сегодня: " + usage.optInt("daily_requests", 0) +
                                "  ·  Платн.: " + usage.optInt("paid_credits", 0));
                        lim.setTextSize(12.5f);
                        lim.setTextColor(Ui.TEXT3);
                        lim.setPadding(Ui.dp(ctx,16), Ui.dp(ctx,0), Ui.dp(ctx,16), Ui.dp(ctx,12));
                        limitArea.addView(lim);
                    }
                }
            });
        });
    }

    private void copyInvite() {
        String uname = Prefs.username(appCtx);
        String link = "https://neurorodion.github.io/altsvyaz/?ref=" + uname;
        ClipboardManager cm = (ClipboardManager) ctx.getSystemService(Context.CLIPBOARD_SERVICE);
        if (cm != null) {
            cm.setPrimaryClip(ClipData.newPlainText("invite", link));
            Toast.makeText(ctx, "Ссылка-приглашение скопирована", Toast.LENGTH_SHORT).show();
        } else {
            Toast.makeText(ctx, link, Toast.LENGTH_SHORT).show();
        }
    }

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
        LinearLayout box = Ui.col(ctx);
        box.setPadding(Ui.dp(ctx,8), Ui.dp(ctx,4), Ui.dp(ctx,8), Ui.dp(ctx,4));

        TextView tTopic = new TextView(ctx);
        tTopic.setText("Тема");
        tTopic.setTextSize(13);
        tTopic.setTextColor(Ui.TEXT1);
        tTopic.setTypeface(Typeface.DEFAULT_BOLD);
        box.addView(tTopic);

        final Spinner topic = new Spinner(ctx);
        ArrayAdapter<String> adapter = new ArrayAdapter<>(ctx,
                android.R.layout.simple_spinner_item,
                new String[]{"Вопрос по приложению", "Проблема с работой", "Жалоба на пользователя",
                        "Идея и предложение", "Другое"});
        adapter.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        topic.setAdapter(adapter);
        box.addView(topic);

        TextView tText = new TextView(ctx);
        tText.setText("Текст обращения");
        tText.setTextSize(13);
        tText.setTextColor(Ui.TEXT1);
        tText.setTypeface(Typeface.DEFAULT_BOLD);
        tText.setPadding(0, Ui.dp(ctx,12), 0, 0);
        box.addView(tText);

        final EditText msg = new EditText(ctx);
        msg.setHint("Опишите, чем можем помочь…");
        msg.setHintTextColor(Ui.TEXT3);
        msg.setTextColor(Ui.TEXT1);
        msg.setGravity(Gravity.TOP);
        msg.setMaxLines(6);
        msg.setBackground(Ui.round(ctx, Ui.SURF2, 14));
        msg.setPadding(Ui.dp(ctx,12), Ui.dp(ctx,10), Ui.dp(ctx,12), Ui.dp(ctx,10));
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

    // ---------- 🔐 Подтверждение входа через MAX ----------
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
            ctx.startActivity(new Intent(Intent.ACTION_VIEW, android.net.Uri.parse(maxLink)));
        } catch (Exception e) {
            Toast.makeText(ctx, "Не удалось открыть MAX: " + maxLink, Toast.LENGTH_LONG).show();
        }
    }

    private void promptAuthCode() {
        final EditText input = new EditText(ctx);
        input.setHint("4-значный код из MAX");
        input.setHintTextColor(Ui.TEXT3);
        input.setTextColor(Ui.TEXT1);
        input.setInputType(android.text.InputType.TYPE_CLASS_NUMBER);
        input.setBackground(Ui.round(ctx, Ui.SURF2, 14));
        input.setPadding(Ui.dp(ctx,12), Ui.dp(ctx,10), Ui.dp(ctx,12), Ui.dp(ctx,10));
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

    // ---------- 🔒 Код безопасности диалога (Security Fingerprint) ----------
    private void showSecurityFingerprint() {
        Net.get(appCtx, "/api/security/fingerprint", (o, ok) -> {
            String fp = Json.safeGet(o, "fingerprint");
            String msg = ok && !fp.isEmpty()
                    ? "Ваш код безопасности диалога (Security Fingerprint):\n\n"
                      + "   " + fp + "\n\n"
                      + "Сверяйте этот код с собеседником, чтобы убедиться, что общаетесь "
                      + "с настоящим человеком, а не с подменой. Никому его не передавайте вместе "
                      + "с кодами подтверждения.\n\n"
                      + "Переписка защищена шифрованием AES-256-GCM + TLS."
                    : (Json.safeGet(o, "error") != null && !Json.safeGet(o, "error").isEmpty()
                        ? Json.safeGet(o, "error")
                        : "Код недоступен. Проверьте подключение и попробуйте снова.");
            new AlertDialog.Builder(ctx)
                    .setTitle("🔒 Код безопасности диалога")
                    .setMessage(msg)
                    .setPositiveButton("OK", null)
                    .show();
        });
    }

    // ---------- ℹ️ О приложении ----------
    private void openAbout() {
        new AlertDialog.Builder(ctx)
                .setTitle("ℹ️ О приложении АльтСвязь")
                .setMessage("АльтСвязь · v1.0\n\n"
                        + "Настоящий нативный Android-мессенджер с ИИ:\n"
                        + "• общение по уникальному @username\n"
                        + "• общий чат сообщества\n"
                        + "• ИИ-напарник с голосовым вводом\n"
                        + "• 100% нативный Java UI · 60 FPS\n\n"
                        + "🔒 Все личные и общие сообщения защищены шифрованием AES-256-GCM "
                        + "и передаются по TLS.\n\n"
                        + "Возрастной рейтинг: 16+\n"
                        + "Приложение предназначено для пользователей от 16 лет.")
                .setPositiveButton("OK", null)
                .setNeutralButton("Правила и политика", (d, w) -> openPolicy())
                .show();
    }

    private void openPolicy() {
        new AlertDialog.Builder(ctx)
                .setTitle("Правила и политика")
                .setMessage("Используя АльтСвязь, вы соглашаетесь:\n\n"
                        + "• приложению минимум 16 лет\n"
                        + "• не размещать противоправный, спам-контент\n"
                        + "• не нарушать законодательство РФ\n\n"
                        + "Сообщество модерируется. Жалобы на сообщения обрабатываются создателем.\n\n"
                        + "Персональные данные обрабатываются в соответствии с ФЗ-152: "
                        + "@username, отображаемое имя, идентификатор устройства и "
                        + "тексты сообщений хранятся на защищённых серверах и передаются по HTTPS.")
                .setPositiveButton("OK", null)
                .show();
    }

    // ---------- 👑 Панель создателя ----------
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
            else Toast.makeText(ctx, Json.safeGet(o, "error"), Toast.LENGTH_LONG).show();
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
                  .append("@").append(Json.safeGet(t, "username"))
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
                    .setNeutralButton("Закрыть", null)
                    .show();
        });
    }

    private void fetchActivity() {
        Net.getOwner(appCtx, "/api/admin/activity?limit=20", ownerKey, (o, ok) -> {
            if (!ok) { Toast.makeText(ctx, "Нет доступа", Toast.LENGTH_LONG).show(); return; }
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

    public void onResume() { refresh(); }

    // ---------- 🚪 Выход из аккаунта ----------
    private void confirmLogout() {
        new AlertDialog.Builder(ctx)
                .setTitle("Выйти из аккаунта?")
                .setMessage("Вы выйдете из аккаунта на этом устройстве. Данные не удаляются.")
                .setPositiveButton("Выйти", (d, w) -> doLogout())
                .setNegativeButton("Отмена", null)
                .show();
    }

    private void doLogout() {
        if (ctx instanceof MainActivity) {
            ((MainActivity) ctx).logoutAndShowLogin();
        } else {
            // Fallback: ручная очистка
            Prefs.setSessionToken(ctx, "");
            Prefs.setUsername(ctx, "");
            Prefs.setDisplayName(ctx, "");
            Prefs.setEmail(ctx, "");
            Prefs.setProfileIsPro(ctx, false);
            Prefs.setAuthVerified(ctx, false);
            Prefs.setOnboarded(ctx, false);
            Toast.makeText(ctx, "Вы вышли из аккаунта", Toast.LENGTH_SHORT).show();
        }
    }

    /** Принудительное обновление шапки профиля (имя, @username, инициалы) сразу после создания аккаунта. */
    public void refreshProfileUi() {
        String uname = Prefs.username(appCtx);
        String display = Prefs.displayName(appCtx);
        if (avatar != null) {
            int base = Ui.colorFor(uname);
            avatar.setBackground(Ui.circleGradient(base, Ui.darken(base)));
            avatar.setText(Ui.initials(uname.isEmpty() ? (display.isEmpty() ? "" : display) : uname));
        }
        displayNameTv.setText(display.isEmpty() ? ("@" + uname) : display);
        usernameCapsule.setText("@" + (uname.isEmpty() ? "..." : uname));
    }
}
