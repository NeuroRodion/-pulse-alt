package ru.neurorodion.altsvyaz;

import android.app.AlertDialog;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.PorterDuff;
import android.graphics.PorterDuffXfermode;
import android.graphics.Rect;
import android.graphics.Typeface;
import android.net.Uri;
import android.provider.MediaStore;
import android.util.Base64;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ArrayAdapter;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;

/**
 * Вкладка «Настройки» (строгий карточный стиль уровня Truba):
 * сверху — круглый аватар (фото из галереи или инициалы), имя, сине-голубая
 * капсула @username и кнопка копирования ссылки-приглашения.
 * Ниже — сгруппированные скруглённые блоки-карточки меню с однотонными
 * векторными контурными иконками и стрелочками ›:
 *   Лимиты и статус профиля · Подтвердить вход через MAX
 *   Сообщить о проблеме (Поддержка) · О приложении (16+ · правила и политика)
 *   Панель создателя · Выйти из аккаунта
 */
public class SettingsPanel extends BasePanel {

    private final Context appCtx;
    private final String userKey;
    private final String deviceFp;
    private LinearLayout infoArea;
    private LinearLayout limitArea;
    private TextView usernameCapsule;
    private TextView displayNameTv;
    private ImageView avatar;   // круглый аватар: фото или градиент с инициалами
    private static final int GRAY_TEXT = 0xFF4B5563;   // #4B5563
    private static final int RED_TEXT  = 0xFFEF4444;   // #EF4444
    private static final int ACCENT    = 0xFF2563EB;   // #2563EB
    private static final int AVATAR_PICK_REQ = 2001;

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

        // Крупный круглый градиентный аватар (84dp): фото или инициалы.
        avatar = new ImageView(ctx);
        avatar.setAdjustViewBounds(true);
        avatar.setScaleType(ImageView.ScaleType.CENTER_CROP);
        int avSz = Ui.dp(ctx, 84);
        LinearLayout.LayoutParams avlp = new LinearLayout.LayoutParams(avSz, avSz);
        avatar.setLayoutParams(avlp);
        avatar.setClickable(true);
        avatar.setFocusable(false);
        avatar.setOnClickListener(v -> pickAvatar());
        header.addView(avatar);

        // Кнопка «Изменить фото»
        TextView changePhoto = Ui.pill(ctx, "Изменить фото", Ui.SURF2, GRAY_TEXT, 999, 12, false);
        changePhoto.setOnClickListener(v -> pickAvatar());
        LinearLayout.LayoutParams cplp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        cplp.setMargins(0, Ui.dp(ctx,8), 0, 0);
        header.addView(changePhoto, cplp);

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
        TextView copyBtn = Ui.pill(ctx, "Копировать ссылку-приглашение",
                Ui.SURF2, Ui.TEXT1, 999, 13, true);
        copyBtn.setOnClickListener(v -> copyInvite());
        LinearLayout.LayoutParams copyLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        copyLp.setMargins(0, 0, 0, Ui.dp(ctx,6));
        header.addView(copyBtn, copyLp);
        inner.addView(header);

        // ---- Карточка: Лимиты и статус профиля ----
        LinearLayout card1 = card();
        card1.addView(iconCardTitle(IconView.SHIELD, "Лимиты и статус профиля"));
        limitArea = new LinearLayout(ctx);
        limitArea.setOrientation(LinearLayout.VERTICAL);
        card1.addView(limitArea);
        inner.addView(card1);

        card1 = card();
        card1.addView(iconCardRow(IconView.CAMERA, "Подтвердить вход через MAX",
                "защита аккаунта / Альт ID", this::startMaxAuth));
        inner.addView(card1);

        // ---- Карточка: Безопасность диалога (Security Fingerprint) ----
        LinearLayout secCard = card();
        secCard.addView(iconCardRow(IconView.SHIELD, "Код безопасности диалога",
                "8-значный отпечаток против подмены собеседника", this::showSecurityFingerprint));
        inner.addView(secCard);

        // ---- Карточка: Поддержка + О приложении ----
        LinearLayout card2 = card();
        card2.addView(iconCardRow(IconView.HELP, "Сообщить о проблеме",
                "Поддержка и помощь", this::openSupport));
        inner.addView(card2);

        card2 = card();
        card2.addView(iconCardRow(IconView.INFO, "О приложении АльтСвязь",
                "16+ · Правила и политика", this::openAbout));
        inner.addView(card2);

        // ---- Карточка: Панель создателя ----
        // ---- Карточка: Показывать заряд батареи собеседникам ----
        card2 = card();
        card2.addView(iconCardRow(IconView.SHIELD, "Показывать заряд батареи собеседникам",
                "Собеседники видят ваш оставшийся заряд в шапке диалога", new Runnable() {
                    @Override public void run() { toggleBattery(); }
                }));
        inner.addView(card2);

        LinearLayout card3 = card();
        card3.addView(iconCardRow(IconView.SETTINGS, "Панель создателя",
                "вход по мастер-ключу", this::showOwnerPrompt));
        inner.addView(card3);

        // ---- Выход из аккаунта (белая строка с красным текстом) ----
        LinearLayout logoutCard = new LinearLayout(ctx);
        logoutCard.setOrientation(LinearLayout.HORIZONTAL);
        logoutCard.setGravity(Gravity.CENTER_VERTICAL);
        logoutCard.setBackground(Ui.round(ctx, Ui.SURF, 18));
        logoutCard.setElevation(Ui.dp(ctx,2));
        LinearLayout.LayoutParams lclp = new LinearLayout.LayoutParams(W, H);
        lclp.setMargins(0, 0, 0, Ui.dp(ctx,14));
        logoutCard.setLayoutParams(lclp);
        logoutCard.setPadding(Ui.dp(ctx,16), Ui.dp(ctx,14), Ui.dp(ctx,16), Ui.dp(ctx,14));

        IconView logoutIcon = new IconView(ctx, IconView.LOGOUT, 22);
        logoutIcon.setColor(RED_TEXT);
        logoutCard.addView(logoutIcon);

        TextView logoutBtn = new TextView(ctx);
        logoutBtn.setText("Выйти из аккаунта");
        logoutBtn.setTextSize(15);
        logoutBtn.setTypeface(Typeface.DEFAULT_BOLD);
        logoutBtn.setTextColor(RED_TEXT);
        logoutBtn.setGravity(Gravity.CENTER_VERTICAL);
        logoutBtn.setPadding(Ui.dp(ctx,12), 0, Ui.dp(ctx,16), 0);
        logoutBtn.setClickable(true);
        logoutBtn.setOnClickListener(v -> confirmLogout());
        logoutCard.addView(logoutBtn, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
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

    private LinearLayout iconCardTitle(int iconType, String s) {
        LinearLayout row = Ui.row(ctx);
        row.setPadding(Ui.dp(ctx,16), Ui.dp(ctx,12), Ui.dp(ctx,16), Ui.dp(ctx,2));

        IconView icon = new IconView(ctx, iconType, 22);
        icon.setColor(ACCENT);
        row.addView(icon);

        TextView t = new TextView(ctx);
        t.setText(s);
        t.setTextSize(15);
        t.setTextColor(Ui.TEXT1);
        t.setTypeface(Typeface.DEFAULT_BOLD);
        t.setPadding(Ui.dp(ctx,12), 0, 0, 0);
        row.addView(t, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        return row;
    }

    private LinearLayout iconCardRow(int iconType, String label, String sub, Runnable onTap) {
        LinearLayout row = Ui.row(ctx);
        row.setPadding(Ui.dp(ctx,16), Ui.dp(ctx,13), Ui.dp(ctx,14), Ui.dp(ctx,13));
        row.setClickable(true);
        row.setOnClickListener(v -> { if (onTap != null) onTap.run(); });

        IconView icon = new IconView(ctx, iconType, 22);
        icon.setColor(GRAY_TEXT);
        row.addView(icon);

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
        renderAvatar(uname, initStr);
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

    // ---------- Код безопасности диалога (Security Fingerprint) ----------
    private void showSecurityFingerprint() {
        final android.widget.ProgressBar pb = new android.widget.ProgressBar(ctx);
        new AlertDialog.Builder(ctx)
                .setTitle("🔒 Код безопасности диалога")
                .setMessage("Загружаем ваш код безопасности…")
                .setPositiveButton("OK", null)
                .show();
        Net.get(appCtx, "/api/security/fingerprint", (o, ok) -> {
            String fp = Json.safeGet(o, "fingerprint");
            String msg = ok && !fp.isEmpty()
                    ? "Ваш код безопасности диалога (Security Fingerprint):\n\n"
                      + "   " + fp + "  \n\n"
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

    // ---------- О приложении ----------
    private void openAbout() {
        new AlertDialog.Builder(ctx)
                .setTitle("О приложении АльтСвязь (16+)")
                .setMessage("АльтСвязь · v1.0\n\n"
                        + "Настоящий нативный Android-мессенджер с ИИ:\n"
                        + "• общение по уникальному @username\n"
                        + "• официальный канал новостей\n"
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
        renderAvatar(uname, Ui.initials(uname.isEmpty() ? (display.isEmpty() ? "" : display) : uname));
        displayNameTv.setText(display.isEmpty() ? ("@" + uname) : display);
        usernameCapsule.setText("@" + (uname.isEmpty() ? "..." : uname));
    }

    // ---------- Аватар (фото из галереи) ----------
    private Bitmap currentAvatarBitmap = null;

    /** Рисует аватар: фото в круге или крупную букву имени (если фото нет). */
    private void renderAvatar(String uname, String initStr) {
        if (avatar == null) return;
        int szPx = Ui.dp(ctx, 84);
        if (currentAvatarBitmap != null) {
            avatar.setImageBitmap(circleCrop(currentAvatarBitmap));
            avatar.setBackground(null);
        } else {
            avatar.setImageBitmap(null);
            int base = Ui.colorFor(uname);
            avatar.setBackground(Ui.circleGradient(base, Ui.darken(base)));
            // наложим крупную букву
            avatar.setImageBitmap(initialsBitmap(initStr, szPx, base, Ui.darken(base)));
        }
    }

    /** Круглая обрезка битмапа. */
    private Bitmap circleCrop(Bitmap src) {
        int sz = Math.min(src.getWidth(), src.getHeight());
        Bitmap out = Bitmap.createBitmap(sz, sz, Bitmap.Config.ARGB_8888);
        Canvas c = new Canvas(out);
        Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        c.drawCircle(sz / 2f, sz / 2f, sz / 2f, p);
        p.setXfermode(new PorterDuffXfermode(PorterDuff.Mode.SRC_IN));
        Rect srcRect = new Rect((src.getWidth() - sz) / 2, (src.getHeight() - sz) / 2,
                (src.getWidth() + sz) / 2, (src.getHeight() + sz) / 2);
        c.drawBitmap(src, srcRect, new Rect(0, 0, sz, sz), p);
        return out;
    }

    /** Битмап с крупной буквой имени на градиенте. */
    private Bitmap initialsBitmap(String text, int sizePx, int colorA, int colorB) {
        Bitmap bmp = Bitmap.createBitmap(sizePx, sizePx, Bitmap.Config.ARGB_8888);
        Canvas c = new Canvas(bmp);
        Paint bg = new Paint(Paint.ANTI_ALIAS_FLAG);
        android.graphics.Shader sh = new android.graphics.LinearGradient(0, 0, sizePx, sizePx,
                colorA, colorB, android.graphics.Shader.TileMode.CLAMP);
        bg.setShader(sh);
        c.drawCircle(sizePx / 2f, sizePx / 2f, sizePx / 2f, bg);
        Paint tp = new Paint(Paint.ANTI_ALIAS_FLAG);
        tp.setColor(Color.WHITE);
        tp.setTypeface(Typeface.DEFAULT_BOLD);
        String letter = (text == null || text.isEmpty()) ? "С" : text.substring(0, 1).toUpperCase();
        tp.setTextSize(30f * sizePx / 84f);
        tp.setTextAlign(Paint.Align.CENTER);
        Paint.FontMetrics fm = tp.getFontMetrics();
        float y = sizePx / 2f - (fm.ascent + fm.descent) / 2f;
        c.drawText(letter, sizePx / 2f, y, tp);
        return bmp;
    }

    /** Открывает галерею для выбора фото-аватарки. */
    private void pickAvatar() {
        try {
            Intent intent = new Intent(Intent.ACTION_PICK, MediaStore.Images.Media.EXTERNAL_CONTENT_URI);
            intent.setType("image/*");
            ((android.app.Activity) ctx).startActivityForResult(intent, AVATAR_PICK_REQ);
        } catch (Exception e) {
            Toast.makeText(ctx, "Не удалось открыть галерею", Toast.LENGTH_LONG).show();
        }
    }

    /** Вызывается из MainActivity.onActivityResult при возврате выбранного фото. */
    public void onAvatarResult(int resultCode, Intent data) {
        if (resultCode != android.app.Activity.RESULT_OK || data == null || data.getData() == null) return;
        try {
            Uri uri = data.getData();
            InputStream is = ctx.getContentResolver().openInputStream(uri);
            Bitmap original = BitmapFactory.decodeStream(is);
            if (is != null) { try { is.close(); } catch (Exception ignored) { } }
            if (original == null) { Toast.makeText(ctx, "Не удалось прочитать фото", Toast.LENGTH_SHORT).show(); return; }
            // Обрезка в круг: берём 256x256 центр.
            Bitmap cropped = centerSquare(original);
            if (cropped != original) { original.recycle(); }
            Bitmap scaled = Bitmap.createScaledBitmap(cropped, 256, 256, true);
            if (scaled != cropped) { cropped.recycle(); }
            currentAvatarBitmap = scaled;
            renderAvatar(Prefs.username(appCtx), "");
            uploadAvatar(scaled);
        } catch (Exception e) {
            Toast.makeText(ctx, "Ошибка обработки фото", Toast.LENGTH_LONG).show();
        }
    }

    private Bitmap centerSquare(Bitmap src) {
        int w = src.getWidth(), h = src.getHeight();
        int side = Math.min(w, h);
        int left = (w - side) / 2, top = (h - side) / 2;
        return Bitmap.createBitmap(src, left, top, side, side);
    }

    /** Сжимает в JPEG 82% и отправляет base64 на сервер. */
    private void uploadAvatar(Bitmap bmp) {
        ByteArrayOutputStream bos = new ByteArrayOutputStream();
        bmp.compress(Bitmap.CompressFormat.JPEG, 82, bos);
        byte[] bytes = bos.toByteArray();
        String b64 = Base64.encodeToString(bytes, Base64.NO_WRAP);
        Net.post(appCtx, "/api/chat/profile/avatar", Json.makeBody("avatar", b64), (o, ok) -> {
            if (ok) Toast.makeText(ctx, "Аватар обновлён", Toast.LENGTH_SHORT).show();
            else Toast.makeText(ctx, Json.safeGet(o, "error"), Toast.LENGTH_LONG).show();
        });
    }
}
