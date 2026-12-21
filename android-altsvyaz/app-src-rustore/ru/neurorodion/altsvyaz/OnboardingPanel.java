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
 * Экран первого запуска (после подтверждения 16+): карточный экран аккаунта
 * «Создать аккаунт» (Имя, @username, Email, Пароль) / «Войти по логину»
 * (Email или @username + Пароль) + кнопка «Подтвердить через MAX-бота».
 *
 * После успешной регистрации/входа сохраняет session_token и user_key в
 * SharedPreferences и вызывает doneListener.
 */
public class OnboardingPanel extends BasePanel {

    public interface DoneListener { void onDone(); }

    private final DoneListener doneListener;
    private final Activity activity;

    private LinearLayout formArea;
    private boolean loginMode;

    // Поля регистрации
    private EditText inName, inUsername, inEmailReg, inPassReg;
    // Поля входа
    private EditText inLogin, inPassLog;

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

        LinearLayout logoRow = Ui.row(ctx);
        TextView logoMark = new TextView(ctx);
        logoMark.setText("✦");
        logoMark.setTextSize(34);
        logoMark.setTextColor(Ui.GOLD);
        logoRow.addView(logoMark);
        logoMark.setPadding(0, 0, Ui.dp(ctx,8), 0);
        TextView brand = new TextView(ctx);
        brand.setText("АльтСвязь");
        brand.setTextSize(30);
        brand.setTextColor(Ui.TEXT1);
        brand.setTypeface(Typeface.DEFAULT_BOLD);
        logoRow.addView(brand);
        inner.addView(logoRow);

        TextView sub = new TextView(ctx);
        sub.setText("Мессенджер с ИИ. Создайте аккаунт или войдите.");
        sub.setTextSize(15);
        sub.setTextColor(Ui.TEXT2);
        sub.setPadding(Ui.dp(ctx,2), Ui.dp(ctx,10), Ui.dp(ctx,2), Ui.dp(ctx,14));
        inner.addView(sub);

        formArea = Ui.col(ctx);
        inner.addView(formArea);

        // Переключатель режима
        LinearLayout modeRow = Ui.row(ctx);
        LinearLayout.LayoutParams modeLp = new LinearLayout.LayoutParams(W, ViewGroup.LayoutParams.WRAP_CONTENT);
        modeLp.setMargins(0, Ui.dp(ctx,6), 0, Ui.dp(ctx,4));
        modeRow.setLayoutParams(modeLp);

        TextView toLogin = Ui.pill(ctx, "Уже есть аккаунт · Войти", Ui.SURF2, Ui.TEXT1, 999, 13, true);
        toLogin.setClickable(true);
        LinearLayout.LayoutParams t2l = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        t2l.setMargins(0, 0, Ui.dp(ctx,6), 0);
        toLogin.setLayoutParams(t2l);
        modeRow.addView(toLogin);
        TextView toReg = Ui.pill(ctx, "Создать аккаунт", Ui.SURF2, Ui.TEXT1, 999, 13, true);
        toReg.setClickable(true);
        LinearLayout.LayoutParams t2r = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        t2r.setMargins(Ui.dp(ctx,6), 0, 0, 0);
        toReg.setLayoutParams(t2r);
        modeRow.addView(toReg);
        inner.addView(modeRow);

        // Независимые кнопки-переключатели
        TextView switchTab = new TextView(ctx);
        switchTab.setTextSize(13);
        switchTab.setTypeface(Typeface.DEFAULT_BOLD);
        switchTab.setTextColor(Ui.GOLD);
        switchTab.setGravity(Gravity.CENTER);
        switchTab.setPadding(0, Ui.dp(ctx,4), 0, Ui.dp(ctx,8));
        switchTab.setClickable(true);
        inner.addView(switchTab);

        // Кнопка подписи
        TextView go = Ui.pill(ctx, "✨ Создать аккаунт", Ui.GOLD, Ui.INK, 999, 15, true);
        LinearLayout.LayoutParams glp = new LinearLayout.LayoutParams(W, H);
        glp.setMargins(0, Ui.dp(ctx,14), 0, Ui.dp(ctx,6));
        go.setLayoutParams(glp);
        go.setOnClickListener(v -> submit());
        inner.addView(go);

        // MAX
        TextView maxBtn = Ui.pill(ctx, "🎛 Подтвердить через MAX-бота",
                Ui.SURF2, Ui.TEXT1, 999, 14, true);
        LinearLayout.LayoutParams mlp = new LinearLayout.LayoutParams(W, H);
        mlp.setMargins(0, Ui.dp(ctx,4), 0, Ui.dp(ctx,8));
        maxBtn.setLayoutParams(mlp);
        maxBtn.setOnClickListener(v -> startMaxAuth());
        inner.addView(maxBtn);

        scroll.addView(inner);
        root.addView(scroll, params(1f));

        toLogin.setOnClickListener(v -> setMode(true));
        toReg.setOnClickListener(v -> setMode(false));
        switchTab.setOnClickListener(v -> setMode(!loginMode));

        setMode(false);
    }

    private void setMode(boolean login) {
        loginMode = login;
        formArea.removeAllViews();
        if (login) {
            formArea.addView(fieldLabel("Email или @username"));
            inLogin = input("email@example.com / @username");
            formArea.addView(inLogin);
            formArea.addView(fieldLabel("Пароль"));
            inPassLog = passwordInput("••••••••");
            formArea.addView(inPassLog);
        } else {
            formArea.addView(fieldLabel("Имя"));
            inName = input("Ваше имя");
            formArea.addView(inName);
            formArea.addView(fieldLabel("@username"));
            inUsername = input("например, rodion_2026");
            formArea.addView(inUsername);
            formArea.addView(fieldLabel("Email"));
            inEmailReg = input("ваш@email.ru");
            formArea.addView(inEmailReg);
            formArea.addView(fieldLabel("Пароль"));
            inPassReg = passwordInput("минимум 6 символов");
            formArea.addView(inPassReg);
        }
    }

    private TextView fieldLabel(String s) {
        TextView t = new TextView(ctx);
        t.setText(s);
        t.setTextSize(15);
        t.setTextColor(Ui.TEXT1);
        t.setTypeface(Typeface.DEFAULT_BOLD);
        t.setPadding(Ui.dp(ctx,0), Ui.dp(ctx,18), Ui.dp(ctx,0), Ui.dp(ctx,4));
        return t;
    }

    private EditText input(String hint) {
        EditText et = new EditText(ctx);
        et.setHint(hint);
        et.setHintTextColor(Ui.TEXT3);
        et.setTextColor(Ui.TEXT1);
        et.setInputType(InputType.TYPE_CLASS_TEXT);
        et.setSingleLine(true);
        et.setPadding(Ui.dp(ctx,16), Ui.dp(ctx,12), Ui.dp(ctx,16), Ui.dp(ctx,12));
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
        et.setPadding(Ui.dp(ctx,16), Ui.dp(ctx,12), Ui.dp(ctx,16), Ui.dp(ctx,12));
        et.setBackground(Ui.round(ctx, Ui.SURF2, 16));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(W, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.setMargins(0, Ui.dp(ctx,4), 0, Ui.dp(ctx,4));
        et.setLayoutParams(lp);
        return et;
    }

    private void submit() {
        if (loginMode) {
            doLogin();
        } else {
            doRegister();
        }
    }

    private void doRegister() {
        final String name = inName.getText().toString().trim();
        final String uname = inUsername.getText().toString().trim().toLowerCase();
        final String email = inEmailReg.getText().toString().trim().toLowerCase();
        final String pass = inPassReg.getText().toString();

        if (name.isEmpty()) { Toast.makeText(ctx, "Введите имя", Toast.LENGTH_SHORT).show(); return; }
        if (!uname.matches("^[a-z0-9_]{4,20}$")) {
            Toast.makeText(ctx, "Некорректный @username (4–20, a-z0-9_)", Toast.LENGTH_SHORT).show(); return;
        }
        if (!email.matches("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$")) {
            Toast.makeText(ctx, "Некорректный email", Toast.LENGTH_SHORT).show(); return;
        }
        if (pass.length() < 6) { Toast.makeText(ctx, "Пароль минимум 6 символов", Toast.LENGTH_SHORT).show(); return; }

        final ProgressDialog pd = ProgressDialog.show(ctx, "", "Создание аккаунта…", true);
        Net.post(ctx, "/api/auth/register",
                Json.makeBody4("name", name, "username", uname, "email", email, "password", pass),
                (o, ok) -> {
                    pd.dismiss();
                    if (ok) {
                        saveSession(o);
                    } else {
                        Toast.makeText(ctx, Json.safeGet(o, "error"), Toast.LENGTH_LONG).show();
                    }
                });
    }

    private void doLogin() {
        final String login = inLogin.getText().toString().trim();
        final String pass = inPassLog.getText().toString();
        if (login.isEmpty() || pass.isEmpty()) {
            Toast.makeText(ctx, "Введите логин и пароль", Toast.LENGTH_SHORT).show(); return;
        }
        final ProgressDialog pd = ProgressDialog.show(ctx, "", "Вход…", true);
        Net.post(ctx, "/api/auth/login",
                Json.makeBody2("login", login, "password", pass),
                (o, ok) -> {
                    pd.dismiss();
                    if (ok) {
                        saveSession(o);
                    } else {
                        Toast.makeText(ctx, Json.safeGet(o, "error"), Toast.LENGTH_LONG).show();
                    }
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
            Prefs.setOnboarded(ctx, true);
            if (doneListener != null) doneListener.onDone();
        }
    }

    private void startMaxAuth() {
        Net.post(ctx, "/api/auth/request", "{}", (o, ok) -> {
            if (!ok) { Toast.makeText(ctx, Json.safeGet(o, "error"), Toast.LENGTH_LONG).show(); return; }
            final String code = Json.safeGet(o, "code");
            final String maxLink = Json.safeGet(o, "max_link");
            new android.app.AlertDialog.Builder(ctx)
                    .setTitle("🎛 Подтверждение через MAX")
                    .setMessage("1. Нажмите «Открыть MAX-бота».\n2. Введите 4-значный код.\n\nКод: "
                            + code + "\n(действует несколько минут)")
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
        input.setHintTextColor(Ui.TEXT3);
        input.setTextColor(Ui.TEXT1);
        input.setInputType(InputType.TYPE_CLASS_NUMBER);
        input.setBackground(Ui.round(ctx, Ui.SURF2, 14));
        input.setPadding(Ui.dp(ctx,12), Ui.dp(ctx,10), Ui.dp(ctx,12), Ui.dp(ctx,10));
        new android.app.AlertDialog.Builder(ctx)
                .setTitle("🔐 Ввести код подтверждения")
                .setView(input)
                .setPositiveButton("Подтвердить", (d, w) -> confirmAuthCode(input.getText().toString().trim()))
                .setNegativeButton("Отмена", null)
                .show();
    }

    private void confirmAuthCode(final String code) {
        if (!code.matches("\\d{4}")) {
            Toast.makeText(ctx, "Код — ровно 4 цифры", Toast.LENGTH_SHORT).show(); return;
        }
        Net.post(ctx, "/api/auth/confirm", Json.makeBody("code", code), (o, ok) -> {
            if (ok) {
                Prefs.setAuthVerified(ctx, true);
                Toast.makeText(ctx, "Аккаунт подтверждён через MAX. Далее введите данные для регистрации или входа.",
                        Toast.LENGTH_LONG).show();
            } else {
                Toast.makeText(ctx, Json.safeGet(o, "error"), Toast.LENGTH_LONG).show();
            }
        });
    }
}