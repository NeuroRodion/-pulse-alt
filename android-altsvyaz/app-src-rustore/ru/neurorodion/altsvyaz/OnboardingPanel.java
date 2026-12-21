package ru.neurorodion.altsvyaz;

import android.app.Activity;
import android.app.ProgressDialog;
import android.graphics.Typeface;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONObject;

/**
 * Экран входа после подтверждения 16+: чистая светлая карточка в стиле
 * Telegram / Truba / MAX. Единый вход и автоматическая регистрация в 1 форму:
 * Никнейм + Ваше имя (необязательно) + Пароль. Без Email и кодов MAX.
 *
 * При нажатии отправляет POST /api/auth/quick. При ok:true сохраняет session_token,
 * user_key, username и display_name в SharedPreferences и переключает на «Чаты».
 * При ошибке разблокирует кнопку и показывает точный текст красным под кнопкой.
 */
public class OnboardingPanel extends BasePanel {

    public interface DoneListener { void onDone(); }

    private final DoneListener doneListener;
    private final Activity activity;

    private EditText inNick, inName, inPass;
    private TextView go;
    private TextView errLabel;

    public OnboardingPanel(android.content.Context context, DoneListener listener) {
        super(context);
        this.doneListener = listener;
        this.activity = (context instanceof Activity) ? (Activity) context : null;
        build();
    }

    private void build() {
        root.setBackgroundColor(Ui.BG);

        ScrollView scroll = new ScrollView(ctx);
        scroll.setFillViewport(false);
        LinearLayout inner = Ui.col(ctx);
        inner.setPadding(Ui.dp(ctx,20), Ui.dp(ctx,40), Ui.dp(ctx,20), Ui.dp(ctx,24));

        // Логотип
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
        brand.setTypeface(Typeface.DEFAULT_BOLD);
        logoRow.addView(brand);
        inner.addView(logoRow);

        // Заголовок и подзаголовок
        TextView title = new TextView(ctx);
        title.setText("Вход в АльтСвязь");
        title.setTextSize(22);
        title.setTextColor(Ui.TEXT1);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        title.setPadding(Ui.dp(ctx,2), Ui.dp(ctx,20), Ui.dp(ctx,2), Ui.dp(ctx,2));
        inner.addView(title);

        TextView sub = new TextView(ctx);
        sub.setText("Введите никнейм и пароль — новый аккаунт создастся автоматически");
        sub.setTextSize(14);
        sub.setTextColor(Ui.TEXT2);
        sub.setPadding(Ui.dp(ctx,2), Ui.dp(ctx,6), Ui.dp(ctx,2), Ui.dp(ctx,18));
        inner.addView(sub);

        // Поле 1: Никнейм
        inner.addView(fieldLabel("Никнейм"));
        inNick = input("например, rodion_dev");
        inner.addView(inNick);

        // Поле 2: Ваше имя (необязательно)
        inner.addView(fieldLabel("Ваше имя (необязательно)"));
        inName = input("как вас показывать в чате");
        inner.addView(inName);

        // Поле 3: Пароль
        inner.addView(fieldLabel("Пароль"));
        inPass = passwordInput("минимум 4 символа");
        inner.addView(inPass);

        // Большая синяя кнопка
        go = Ui.pill(ctx, "Войти / Создать аккаунт", Ui.GOLD, Ui.INK, 999, 16, true);
        LinearLayout.LayoutParams glp = new LinearLayout.LayoutParams(W, H);
        glp.setMargins(0, Ui.dp(ctx,20), 0, Ui.dp(ctx,6));
        go.setLayoutParams(glp);
        go.setPadding(0, Ui.dp(ctx,15), 0, Ui.dp(ctx,15));
        go.setOnClickListener(v -> submit());
        inner.addView(go);

        // Текст ошибки под кнопкой (красный), скрыт по умолчанию
        errLabel = new TextView(ctx);
        errLabel.setTextSize(13);
        errLabel.setTextColor(0xFFDC2626);
        errLabel.setGravity(Gravity.CENTER);
        errLabel.setPadding(Ui.dp(ctx,4), Ui.dp(ctx,8), Ui.dp(ctx,4), Ui.dp(ctx,4));
        errLabel.setVisibility(View.GONE);
        inner.addView(errLabel);

        // Подсказка
        TextView hint = new TextView(ctx);
        hint.setText("Вход и регистрация — одна форма. Email не нужен, коды подтверждения не требуются.");
        hint.setTextSize(12);
        hint.setTextColor(Ui.TEXT3);
        hint.setGravity(Gravity.CENTER);
        hint.setPadding(Ui.dp(ctx,8), Ui.dp(ctx,14), Ui.dp(ctx,8), 0);
        inner.addView(hint);

        scroll.addView(inner);
        root.addView(scroll, params(1f));
    }

    private TextView fieldLabel(String s) {
        TextView t = new TextView(ctx);
        t.setText(s);
        t.setTextSize(15);
        t.setTextColor(Ui.TEXT1);
        t.setTypeface(Typeface.DEFAULT_BOLD);
        t.setPadding(Ui.dp(ctx,0), Ui.dp(ctx,16), Ui.dp(ctx,0), Ui.dp(ctx,4));
        return t;
    }

    private EditText input(String hint) {
        EditText et = new EditText(ctx);
        et.setHint(hint);
        et.setHintTextColor(Ui.TEXT3);
        et.setTextColor(Ui.TEXT1);
        et.setInputType(InputType.TYPE_CLASS_TEXT);
        et.setSingleLine(true);
        et.setPadding(Ui.dp(ctx,16), Ui.dp(ctx,13), Ui.dp(ctx,16), Ui.dp(ctx,13));
        et.setBackground(Ui.round(ctx, Ui.SURF2, 16));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(W, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.setMargins(0, Ui.dp(ctx,4), 0, Ui.dp(ctx,4));
        et.setLayoutParams(lp);
        return et;
    }

    private EditText passwordInput(String hint) {
        EditText et = new EditText(ctx);
        et.setHint(hint);
        et.setHintTextColor(Ui.TEXT3);
        et.setTextColor(Ui.TEXT1);
        et.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        et.setSingleLine(true);
        et.setPadding(Ui.dp(ctx,16), Ui.dp(ctx,13), Ui.dp(ctx,16), Ui.dp(ctx,13));
        et.setBackground(Ui.round(ctx, Ui.SURF2, 16));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(W, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.setMargins(0, Ui.dp(ctx,4), 0, Ui.dp(ctx,4));
        et.setLayoutParams(lp);
        return et;
    }

    private void showError(String text) {
        if (errLabel != null) {
            errLabel.setText(text == null ? "" : text);
            errLabel.setVisibility(View.VISIBLE);
        }
    }

    private void setBusy(boolean busy) {
        if (go == null) return;
        go.setEnabled(!busy);
        if (busy) {
            go.setText("Входим...");
        } else {
            go.setText("Войти / Создать аккаунт");
        }
    }

    private void submit() {
        final String nick = inNick.getText().toString().trim().toLowerCase();
        final String name = inName.getText().toString().trim();
        final String pass = inPass.getText().toString();

        if (nick.isEmpty()) { showError("Введите никнейм"); return; }
        if (!nick.matches("^[a-z0-9_.]{3,24}$")) {
            showError("Никнейм: 3–24 символа, латиница a-z, цифры 0-9, _ или .");
            return;
        }
        if (pass.length() < 4) { showError("Пароль минимум 4 символа"); return; }

        showError("");
        setBusy(true);

        String body = Json.makeBody3("username", nick, "password", pass, "display_name", name);
        Net.post(ctx, "/api/auth/quick", body, (o, ok) -> {
            if (activity != null && (activity.isFinishing() || activity.isDestroyed())) return;
            if (ok) {
                saveSession(o);
                return;
            }
            setBusy(false);
            showError(Json.safeGet(o, "error"));
        });
    }

    private void saveSession(JSONObject o) {
        try {
            String uname = o.optString("username", "");
            String display = o.optString("display_name", uname);
            String session = o.optString("session_token", "");
            String uk = o.optString("user_key", "");
            boolean isPro = o.optBoolean("is_pro", false);

            if (uname.isEmpty()) uname = Prefs.username(ctx);
            if (uk.isEmpty()) uk = Prefs.userKey(ctx);

            Prefs.setUsername(ctx, uname);
            Prefs.setDisplayName(ctx, display.isEmpty() ? uname : display);
            Prefs.setEmail(ctx, o.optString("email", Prefs.email(ctx)));
            if (!session.isEmpty()) Prefs.setSessionToken(ctx, session);
            Prefs.setProfileIsPro(ctx, isPro);
            Prefs.setOnboarded(ctx, true);

            Toast.makeText(ctx, "Добро пожаловать, @" + uname + "!", Toast.LENGTH_SHORT).show();
            if (doneListener != null) doneListener.onDone();
        } catch (Throwable t) {
            // даже при ошибке разбора не роняем приложение — завершаем онбординг
            setBusy(false);
            Prefs.setOnboarded(ctx, true);
            if (doneListener != null) doneListener.onDone();
        }
    }
}