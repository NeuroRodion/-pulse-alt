package ru.neurorodion.altsvyaz;

import android.app.ProgressDialog;
import android.text.InputType;
import android.view.View;
import android.view.ViewGroup;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONObject;

/**
 * Экран первого запуска: выбор уникального @username и отображаемого имени.
 * Сохраняется в SharedPreferences.
 */
public class OnboardingPanel extends BasePanel {

    public interface DoneListener { void onDone(); }

    private final DoneListener doneListener;

    public OnboardingPanel(android.content.Context context, DoneListener listener) {
        super(context);
        this.doneListener = listener;
        build();
    }

    private void build() {
        root.setPadding(dp(20), dp(40), dp(20), dp(20));
        root.setGravity(android.view.Gravity.TOP);

        TextView logo = text("АльтСвязь", 30, 0xFFFBBF24, true);
        root.addView(logo);
        TextView sub = text("Настоящий мессенджер с ИИ. Начните с уникального @username.",
                15, 0xFF94A3B8, false);
        root.addView(sub);

        TextView tName = text("@username", 15, 0xFFFFFFFF, true);
        tName.setPadding(dp(0), dp(24), dp(0), dp(4));
        root.addView(tName);

        EditText username = input("например, rodion_2026");
        root.addView(username);

        TextView tDisplay = text("Отображаемое имя", 15, 0xFFFFFFFF, true);
        tDisplay.setPadding(dp(0), dp(14), dp(0), dp(4));
        root.addView(tDisplay);

        EditText display = input("Ваше имя");
        root.addView(display);

        TextView note = text("4–20 символов: латиница a-z, цифры, _ Уникален у всех.",
                12, 0xFF64748B, false);
        root.addView(note);

        TextView go = button("✨ Создать аккаунт", () -> submit(username, display));
        root.addView(go);
    }

    private EditText input(String hint) {
        EditText et = new EditText(ctx);
        et.setHint(hint);
        et.setHintTextColor(0xFF64748B);
        et.setTextColor(0xFFFFFFFF);
        et.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD
                & ~InputType.TYPE_TEXT_VARIATION_PASSWORD);
        et.setSingleLine(true);
        et.setPadding(dp(16), dp(12), dp(16), dp(12));
        et.setBackgroundColor(0xFF16233D);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(W, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.setMargins(0, dp(4), 0, dp(4));
        et.setLayoutParams(lp);
        return et;
    }

    private void submit(EditText u, EditText d) {
        final String uname = u.getText().toString().trim().toLowerCase();
        final String dname = d.getText().toString().trim();
        if (!uname.matches("^[a-z0-9_]{4,20}$")) {
            Toast.makeText(ctx, "Некорректный @username (4–20, a-z0-9_)", Toast.LENGTH_SHORT).show();
            return;
        }
        final ProgressDialog pd = ProgressDialog.show(ctx, "", "Создание профиля…", true);

        new Thread(() -> {
            String userKey = Prefs.userKey(ctx);
            String fp = Prefs.deviceFp(ctx);
            String body = Json.makeBody2("username", uname, "display_name", dname);
            String raw = ApiClient.request("POST", "/api/chat/profile/set_username", body, userKey, fp);
            final JSONObject o = Json.obj(raw);
            final boolean ok = Json.bool(o, "ok");
            ((android.app.Activity) ctx).runOnUiThread(() -> {
                pd.dismiss();
                if (ok) {
                    Prefs.setUsername(ctx, uname);
                    Prefs.setDisplayName(ctx, dname.isEmpty() ? uname : dname);
                    Toast.makeText(ctx, "Добро пожаловать, @" + uname + "!", Toast.LENGTH_SHORT).show();
                    if (doneListener != null) doneListener.onDone();
                } else {
                    Toast.makeText(ctx, Json.safeGet(o, "error"), Toast.LENGTH_LONG).show();
                }
            });
        }).start();
    }
}